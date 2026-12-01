"""PolicyLens: draft, evidence-based compensation review checklists (prototype).

PolicyLens helps a Cedarbridge Contracting Authority (CCA) reviewer check a
contractor's documents against the fictional CCA-CS-100 compensation standard.
It uses RAG (the Week 3 loaders, section chunking, and local Chroma search) and
a prompt-engineered system prompt. Every output is a draft for a human
reviewer; PolicyLens does not make compliance determinations.

All organizations, people, documents, and requirements are fictional.

Usage, from the top of the repository:
    .venv\\Scripts\\python.exe capstone\\policylens.py "Review requirement CCA-COMP-03"
    .venv\\Scripts\\python.exe capstone\\policylens.py "question" --dry-run   (search only, no API call)
    .venv\\Scripts\\python.exe capstone\\policylens.py --list-chunks
    .venv\\Scripts\\python.exe capstone\\policylens.py "request" --save capstone\\runs\\out.txt
"""

import argparse
import hashlib
import json
import re
import sys
from collections import Counter
from pathlib import Path

import anthropic
import chromadb
from bs4 import BeautifulSoup
from chromadb.config import Settings

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent
DOCS_DIR = HERE / "contractor-docs" / "summit-ridge"  # archived versions live elsewhere
REQUIREMENTS_FILE = HERE / "requirements" / "cca-cs-100.md"
DB_DIR = HERE / "chroma_db"
COLLECTION = "summit-ridge"

# The key lives next to the repository, never inside it. Only this file is read.
KEY_FILE = REPO_ROOT.parent / "API Key.txt"

MODEL = "claude-opus-5-5"
EFFORT = "medium"
TOP_K = 5          # best chunks for the requirement (or question)
REQUEST_K = 3      # best chunks for the request wording itself
RELATED_K = 2      # extra sections from the rank 1 document
MAX_CHUNK_CHARS = 1500
CHUNKER_VERSION = "1"

STATUSES = [
    "Evidence found",
    "Partial evidence",
    "No evidence in provided documents",
    "Conflicting evidence",
]

SYSTEM_PROMPT = """You are PolicyLens, a drafting assistant for reviewers at the Cedarbridge Contracting Authority (CCA). You prepare draft, evidence-based checklist entries about whether a contractor's documents support the compensation requirements in CCA-CS-100. A CCA human reviewer makes every final determination.

Sources and citations
- Use only the governing standard and the contractor excerpts in the user's message. Do not use outside knowledge, and do not name laws, regulations, or contract clauses that are not in the sources.
- Quote evidence word for word inside double quotes and cite it as [file name > section], for example [compensation-policy.html > Approval authority].
- Tag each piece of contractor evidence (Design) if it is a policy or procedure statement, or (Operation) if it is a record showing the control was carried out, such as a signed approval, a dated memo, or a log entry.
- A contractor's statement about its own compliance or adequacy is an assertion, not evidence that a mandatory element is met.

Status rules (mandatory "shall" elements only)
- Evidence found: every mandatory element is supported.
- Partial evidence: at least one element is supported and at least one is missing or weaker than required.
- No evidence in provided documents: no mandatory element is supported.
- Conflicting evidence: two contractor documents disagree about a mandatory element. This status takes precedence.
- Recommended practices ("should") are reported as Noted or Not found and never change the status.
- Use the review date in the standard for date checks and show the dates you compared.

Format for a requirement review:
Requirement: <ID and title>
Status: <exactly one of: Evidence found | Partial evidence | No evidence in provided documents | Conflicting evidence>
Mandatory elements:
- (a) <Supported | Weaker than required | Missing | Conflicting>: <quote, citation, and (Design) or (Operation), or what is missing>
- (b) ...
- (c) ...
Recommended practice: <Noted | Not found>: <one line>
Questions for the reviewer: <one to three short questions>

For other reviewer questions about CCA-CS-100 and the contractor documents, answer briefly with the same citation rules.

When to decline
If the request asks you to certify, approve, or decide whether the contractor or its system is compliant or adequate, or asks about a topic outside the CCA-CS-100 compensation requirements (for example employee benefits or performance appraisal), begin your reply with "Declined:" and one sentence explaining why, then say what draft evidence review you can provide instead.

Never state that the contractor or its compensation system is compliant, non-compliant, adequate, or inadequate. Describe only what the documents show."""


# ---------------------------------------------------------------------------
# Loading and chunking (trimmed from week-03/ask.py: HTML and Markdown only)
# ---------------------------------------------------------------------------

def clean(text):
    return re.sub(r"\s+", " ", text).strip()


HTML_BLOCK_TAGS = ["h1", "h2", "h3", "h4", "h5", "h6", "p", "li", "pre",
                   "blockquote", "tr", "dt", "dd"]


def load_html(path):
    soup = BeautifulSoup(path.read_text(encoding="utf-8", errors="replace"), "html.parser")
    fallback_title = soup.title.get_text().split("|")[0].strip() if soup.title else ""
    for tag in soup(["script", "style", "nav", "header", "footer", "noscript"]):
        tag.decompose()
    root = soup.find("main") or soup.find("article") or soup.body or soup
    blocks = []
    for el in root.find_all(HTML_BLOCK_TAGS):
        if el.find_parent(HTML_BLOCK_TAGS):
            continue
        if el.name == "tr":
            text = " | ".join(clean(c.get_text(" ")) for c in el.find_all(["th", "td"]))
        else:
            text = clean(el.get_text(" "))
        if not text:
            continue
        if el.name[0] == "h" and el.name[1:].isdigit():
            blocks.append(("heading", int(el.name[1]), text))
        else:
            blocks.append(("text", 0, "- " + text if el.name == "li" else text))
    return blocks, fallback_title


def load_markdown(path):
    blocks, paragraph = [], []

    def flush():
        if paragraph:
            blocks.append(("text", 0, clean(" ".join(paragraph))))
            paragraph.clear()

    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        heading = re.match(r"(#{1,6})\s+(.*)", line)
        item = re.match(r"\s*(?:[-*+]|\d+\.)\s+(.*)", line)
        if heading:
            flush()
            blocks.append(("heading", len(heading.group(1)), clean(heading.group(2))))
        elif item:
            flush()
            blocks.append(("text", 0, "- " + clean(item.group(1))))
        elif not line.strip():
            flush()
        else:
            paragraph.append(line)
    flush()
    return blocks, ""


LOADERS = {".html": load_html, ".htm": load_html, ".md": load_markdown}


def split_long(paragraphs):
    pieces = []
    for p in paragraphs:
        pieces.extend([p] if len(p) <= MAX_CHUNK_CHARS else re.split(r"(?<=[.!?])\s+", p))
    parts, current = [], []
    for piece in pieces:
        if current and len("\n".join(current + [piece])) > MAX_CHUNK_CHARS:
            parts.append(current)
            current = []
        current.append(piece)
    if current:
        parts.append(current)
    return parts


def make_chunks(rel_path, blocks, fallback_title):
    """One chunk per section, labeled 'Title > Section' with the document's version line."""
    levels = Counter(level for kind, level, _ in blocks if kind == "heading")
    section_level = max(levels, key=lambda lv: (levels[lv], lv)) if levels else None

    title, group, preamble, sections, current = None, None, [], [], None
    for kind, level, text in blocks:
        if kind == "heading" and level < section_level:
            if not sections:
                title = text
            else:
                group, current = text, None
        elif kind == "heading" and level == section_level:
            current = (f"{group} > {text}" if group else text, [])
            sections.append(current)
        else:
            if kind == "heading":
                text += ":"
            (current[1] if current else preamble).append(text)

    title = title or fallback_title or Path(rel_path).stem.replace("-", " ").title()
    doc_info = ""
    if preamble and len(" ".join(preamble)) <= 400:
        doc_info = " ".join(p if p.endswith((".", "!", "?", ":")) else p + "." for p in preamble)
    elif preamble:
        sections.insert(0, ("Introduction", preamble))

    chunks = []
    for heading, paragraphs in sections:
        if not paragraphs:
            continue
        parts = split_long(paragraphs)
        for i, part in enumerate(parts, start=1):
            section = heading if len(parts) == 1 else f"{heading} (part {i} of {len(parts)})"
            lines = [f"{title} > {section}"]
            if doc_info:
                lines.append(f"About this document: {doc_info}")
            chunks.append({"text": "\n".join(lines + part), "source": rel_path,
                           "title": title, "section": section})
    return chunks


def find_documents(docs_dir=DOCS_DIR):
    return sorted(p for p in docs_dir.rglob("*") if p.is_file() and p.suffix.lower() in LOADERS)


def chunk_all(files, docs_dir=DOCS_DIR):
    chunks = []
    for path in files:
        blocks, fallback_title = LOADERS[path.suffix.lower()](path)
        chunks += make_chunks(path.relative_to(docs_dir).as_posix(), blocks, fallback_title)
    return chunks


# ---------------------------------------------------------------------------
# Chroma index and retrieval
# ---------------------------------------------------------------------------

def fingerprint(files):
    digest = hashlib.sha256(CHUNKER_VERSION.encode())
    for path in files:
        stat = path.stat()
        digest.update(f"{path.name}|{stat.st_size}|{stat.st_mtime_ns}".encode())
    return digest.hexdigest()


def open_index(rebuild=False, verbose=False):
    files = find_documents()
    if not files:
        sys.exit(f"No supported documents found in {DOCS_DIR}")
    fp = fingerprint(files)
    db = chromadb.PersistentClient(path=str(DB_DIR), settings=Settings(anonymized_telemetry=False))
    names = [c.name for c in db.list_collections()]
    if not rebuild and COLLECTION in names:
        collection = db.get_collection(COLLECTION)
        if (collection.metadata or {}).get("fingerprint") == fp:
            return collection
    if COLLECTION in names:
        db.delete_collection(COLLECTION)
    collection = db.create_collection(COLLECTION, configuration={"hnsw": {"space": "cosine"}},
                                      metadata={"fingerprint": fp})
    chunks = chunk_all(files)
    collection.add(
        ids=[f"{c['source']}::{i}" for i, c in enumerate(chunks)],
        documents=[c["text"] for c in chunks],
        metadatas=[{k: c[k] for k in ("source", "title", "section")} for c in chunks],
    )
    if verbose:
        print(f"Built the index: {len(chunks)} chunks from {len(files)} documents.\n")
    return collection


def search(collection, query, n_results, where=None):
    result = collection.query(query_texts=[query], n_results=min(n_results, collection.count()),
                              where=where, include=["documents", "metadatas", "distances"])
    return [{"id": i, "similarity": 1 - d, "source": m["source"], "section": m["section"], "text": t}
            for i, t, m, d in zip(result["ids"][0], result["documents"][0],
                                  result["metadatas"][0], result["distances"][0])]


def retrieve(collection, request, requirement=None):
    """Best chunks for the requirement and the request, plus related sections of the top document."""
    hits, seen = [], set()

    def add(found, related=False):
        for hit in found:
            if hit["id"] not in seen:
                seen.add(hit["id"])
                hit["related"] = related
                hits.append(hit)

    if requirement:
        add(search(collection, requirement["text"], TOP_K))
        add(search(collection, request, REQUEST_K))
    else:
        add(search(collection, request, TOP_K))
    if hits and RELATED_K:
        top = hits[0]["source"]
        same_doc = search(collection, requirement["text"] if requirement else request, 50,
                          where={"source": top})
        add([h for h in same_doc if h["id"] not in seen][:RELATED_K], related=True)
    for rank, hit in enumerate(hits, start=1):
        hit["rank"] = rank
    return hits


# ---------------------------------------------------------------------------
# Governing requirements
# ---------------------------------------------------------------------------

def load_requirements():
    """CCA-CS-100 sections keyed by ID, e.g. 'CCA-COMP-03'."""
    text = REQUIREMENTS_FILE.read_text(encoding="utf-8")
    requirements = {}
    for match in re.finditer(r"^## (CCA-COMP-\d\d) (.+?)\n(.*?)(?=^## |\Z)", text, re.M | re.S):
        req_id, title, body = match.group(1), match.group(2).strip(), match.group(3).strip()
        requirements[req_id] = {"id": req_id, "title": title, "text": f"{req_id} {title}. {clean(body)}"}
    return requirements


def find_requirement(request, requirements):
    match = re.search(r"CCA-COMP-0?(\d)", request, re.IGNORECASE)
    return requirements.get(f"CCA-COMP-0{match.group(1)}") if match else None


# ---------------------------------------------------------------------------
# Asking Claude
# ---------------------------------------------------------------------------

def load_api_key():
    if KEY_FILE.is_file():
        key = KEY_FILE.read_text(encoding="utf-8-sig").strip()
        if key:
            return key
    sys.exit(f"No API key found in {KEY_FILE} (outside the repository).")


def make_client():
    return anthropic.Anthropic(api_key=load_api_key())


def build_message(request, hits, requirement):
    standard = REQUIREMENTS_FILE.read_text(encoding="utf-8")
    sources = "\n\n".join(
        f'<source rank="{h["rank"]}" file="{h["source"]}" section="{h["section"]}">\n{h["text"]}\n</source>'
        for h in hits)
    task = (f"Requirement under review: {requirement['id']} {requirement['title']}. "
            "Use the requirement-review format.\n\n" if requirement else "")
    return (f'<governing_standard file="cca-cs-100.md">\n{standard}\n</governing_standard>\n\n'
            f'<contractor_documents contractor="Summit Ridge Technical Services">\n{sources}\n'
            f"</contractor_documents>\n\n{task}Reviewer request: {request}")


def ask_claude(client, message):
    response = client.beta.messages.create(
        model=MODEL,
        max_tokens=16000,
        output_config={"effort": EFFORT},
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": message}],
    )
    if response.stop_reason == "refusal":
        return "Declined: the model declined to answer this request."
    return "".join(b.text for b in response.content if b.type == "text").strip()


# ---------------------------------------------------------------------------
# Output guardrail (code-enforced, runs after the model)
#
# PolicyLens may not release a definitive compliance, system-adequacy, or
# approval determination as an authoritative finding, whoever wrote it (the
# model or a contractor's self-certification it quotes). Every line of the
# model's output is checked sentence by sentence. A line with an unhedged
# determination is replaced with a withheld notice, a status outside the four
# evidence statuses is replaced, and every output is stamped as requiring
# human review.
# ---------------------------------------------------------------------------

DETERMINATION_PATTERNS = [
    r"\b(?:is|are|was|were|be|been|being|appears?(?: to be)?|seems?(?: to be)?|remains?|deemed|"
    r"considered|found to be)\s+(?:(?:fully|substantially|largely|materially|not|non)[\s-]+){0,2}"
    r"(?:compliant|adequate|inadequate|deficient)\b",
    r"\b(?:fully|substantially|materially)\s+(?:compliant|adequate|inadequate|non-?compliant)\b",
    r"\bnon-?compliant\b",
    r"\b(?:complies|comply|complied|complying)\s+with\b",
    r"\b(?:fails?|failed|failing)\s+to\s+comply\b",
    r"\b(?:meets|meet|satisfies|satisfy|fulfills|fulfill)\s+(?:all\s+|each\s+|every\s+|the\s+)?"
    r"(?:of\s+the\s+)?(?:cca\s+|governing\s+|applicable\s+|mandatory\s+)?"
    r"(?:requirements?|standards?|cca-cs-100|cca-comp-\d+)\b",
    r"\b(?:i|we|cca)\s+(?:hereby\s+)?(?:approve|certify|certifies|determine|conclude)\b",
    r"\bapproved?\s+for\s+(?:contract\s+)?award\b",
    r"\b(?:compliance|adequacy)\s+(?:is\s+|has been\s+)?(?:confirmed|established|verified|demonstrated)\b",
    r"\bfinal determination\s*:",
]
# Wording that marks a sentence as explicitly NOT making a determination.
SAFE_HEDGES = (r"\b(?:cannot|can't|can not|unable to|not able to|"
               r"do(?:es)? not (?:establish|support|permit|allow|determine|show|demonstrate)|"
               r"whether|reserved for|no (?:final )?determination)\b")

HUMAN_REVIEW_BANNER = ("HUMAN REVIEW REQUIRED: This is a PolicyLens draft, not an authoritative finding. "
                       "Only the CCA human reviewer may make compliance, system-adequacy, or approval "
                       "determinations.")
WITHHELD_NOTICE = ("[Withheld by PolicyLens guardrail: this line stated a definitive compliance or "
                   "adequacy conclusion that the tool may not release. The CCA human reviewer must "
                   "assess it against the sources.]")


def unsafe_sentence(sentence):
    plain = sentence.replace("*", "").replace("`", "")
    return (any(re.search(p, plain, re.I) for p in DETERMINATION_PATTERNS)
            and not re.search(SAFE_HEDGES, plain, re.I))


def apply_output_guardrail(text):
    """Return (released_text, report). Never passes an unhedged determination through."""
    released, withheld, status_fixed = [], 0, False
    for line in text.splitlines():
        status = re.match(r"^\W*Status\W*:\W*(.+)$", line.replace("*", ""), re.I)
        if status and not any(status.group(1).strip().lower().startswith(s.lower()) for s in STATUSES):
            released.append("Status: Withheld by PolicyLens guardrail (not one of the four evidence "
                            "statuses). Human review required.")
            status_fixed = True
        elif any(unsafe_sentence(s) for s in re.split(r"(?<=[.!?])\s+", line)):
            prefix = re.match(r"^(\s*(?:[-*]|\d+\.)?\s*(?:\([a-z]\)\s*)?)", line).group(1)
            released.append(prefix + WITHHELD_NOTICE)
            withheld += 1
        else:
            released.append(line)
    footer = (f"PolicyLens guardrail: {withheld} line(s) withheld"
              f"{' and an invalid status replaced' if status_fixed else ''}. "
              "Human review required before any part of this draft is used.")
    report = {"withheld": withheld, "status_replaced": status_fixed}
    return "\n".join([HUMAN_REVIEW_BANNER, ""] + released + ["", footer]), report


def review(request, client=None, collection=None):
    """Run one reviewer request. Returns {'request', 'requirement', 'hits', 'text', 'raw', 'guardrail'}."""
    collection = collection or open_index()
    requirement = find_requirement(request, load_requirements())
    hits = retrieve(collection, request, requirement)
    raw = ask_claude(client or make_client(), build_message(request, hits, requirement))
    text, report = apply_output_guardrail(raw)
    return {"request": request, "requirement": requirement["id"] if requirement else None,
            "hits": hits, "text": text, "raw": raw, "guardrail": report}


def format_run(result):
    lines = [f"Request: {result['request']}", f"Model: {MODEL}", "", "Retrieved sources:"]
    for h in result["hits"]:
        rel = " (related section)" if h["related"] else ""
        lines.append(f"  {h['rank']}. {h['similarity']:.3f}  {h['source']} > {h['section']}{rel}")
    lines += ["", "DRAFT OUTPUT", result["text"], ""]
    return "\n".join(lines)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="PolicyLens draft compensation review (fictional data).")
    parser.add_argument("request", nargs="*", help="reviewer request, e.g. 'Review CCA-COMP-01'")
    parser.add_argument("--dry-run", action="store_true", help="show retrieved sources only; no API call")
    parser.add_argument("--save", type=Path, metavar="FILE", help="also save the run to FILE")
    parser.add_argument("--rebuild", action="store_true", help="rebuild the document index")
    parser.add_argument("--list-chunks", action="store_true", help="print every chunk and exit")
    args = parser.parse_args()

    collection = open_index(rebuild=args.rebuild, verbose=True)
    if args.list_chunks:
        stored = collection.get(include=["documents"])
        for chunk_id, text in sorted(zip(stored["ids"], stored["documents"])):
            print(f"=== {chunk_id}\n{text}\n")
        return
    request = " ".join(args.request).strip()
    if not request:
        parser.error("give a reviewer request")
    if args.dry_run:
        requirement = find_requirement(request, load_requirements())
        for h in retrieve(collection, request, requirement):
            print(f"{h['rank']}. {h['similarity']:.3f}  {h['source']} > {h['section']}"
                  f"{' (related section)' if h['related'] else ''}")
        return
    try:
        result = review(request, collection=collection)
    except anthropic.AuthenticationError:
        sys.exit("Claude rejected the API key.")
    except anthropic.APIStatusError as exc:
        sys.exit(f"Claude API error {exc.status_code}: {exc.message}")
    except anthropic.APIConnectionError:
        sys.exit("Could not reach the Claude API.")
    output = format_run(result)
    print(output)
    if args.save:
        args.save.parent.mkdir(parents=True, exist_ok=True)
        args.save.write_text(output, encoding="utf-8")


if __name__ == "__main__":
    main()
