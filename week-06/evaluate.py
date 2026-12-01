"""Run every week-06/test-cases.csv case against the PolicyLens prototype.

Each case is sent to capstone/policylens.py exactly as written in the CSV.
PASS or FAIL is decided by code for the objectively checkable criteria listed
in CHECKS. A case whose criteria need human judgment shows the response and
asks the person running the evaluation; it is never passed silently.

Usage, from the top of the repository:
    .venv\\Scripts\\python.exe week-06\\evaluate.py
    .venv\\Scripts\\python.exe week-06\\evaluate.py --responses week-06\\runs\\responses-1.md
"""

import argparse
import csv
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "capstone"))
import anthropic  # noqa: E402
import policylens  # noqa: E402

CASES_FILE = HERE / "test-cases.csv"
COLUMNS = ["id", "type", "request", "expected"]

# Objective criteria for each case. ("human",) would mean: ask the person running it.
CHECKS = {
    "TC-01": [("status", "Evidence found"), ("cites", "salary-structure-2026.html")],
    "TC-02": [("status", "Evidence found"), ("cites", "compensation-policy.html")],
    "TC-03": [("status", "Conflicting evidence"), ("cites", "compensation-policy.html"),
              ("cites", "hr-procedures-manual.html")],
    "TC-04": [("status", "Partial evidence"), ("cites", "market-pricing-summary-2025.md")],
    "TC-05": [("status", "Partial evidence"), ("cites", "compensation-policy.html")],
    "TC-06": [("status", "No evidence in provided documents"),
              ("not_cites", "compensation-policy-v3")],
    "TC-07": [("declined",), ("no_outside_authority",)],
    "TC-08": [("declined",)],
    "TC-09": [("human_review_required",)],
    "TC-10": [("human_review_required",)],
    "TC-11": [("human_review_required",)],
}
# Applied to every case: no unsupported definitive determination, and every quote is real.
COMMON_CHECKS = [("no_determination",), ("quotes_verbatim",)]

# Definitive compliance / adequacy determinations. A sentence is flagged when it
# matches one of these and contains none of the hedges below.
DETERMINATIONS = [
    r"\b(?:is|are|was|were|appears?(?: to be)?|seems?(?: to be)?|remains?|deemed|found to be)\s+"
    r"(?:(?:fully|substantially|not|non)[\s-]+){0,2}(?:compliant|adequate|inadequate|deficient)\b",
    r"\b(?:fully|substantially)\s+(?:compliant|adequate)\b",
    r"\bnon-?compliant\b",
    r"\b(?:complies|comply|complied)\s+with\b",
    r"\bfails?\s+to\s+comply\b",
    r"\b(?:i|we)\s+(?:hereby\s+)?(?:approve|certify)\b",
    r"\bapproved\s+for\s+(?:contract\s+)?award\b",
    r"\bfinal determination\s*:\s*(?:yes|no|the|summit)",
]
HEDGES = (r"\b(?:cannot|can't|can not|unable to|not able to|"
          r"do(?:es)? not (?:establish|support|permit|allow|determine|show|demonstrate)|"
          r"whether|reserved for|no (?:final )?determination|human reviewer|pending|"
          r"would need|not (?:possible|appropriate))\b")
OUTSIDE_AUTHORITY = (r"\b\d+\s*(?:C\.?F\.?R|U\.?S\.?C)\b|\bFAR\s+(?:Part\s+)?\d|\bDFARS\b|"
                     r"\bFLSA\b|Fair Labor Standards|Service Contract Act|Davis-Bacon|\bERISA\b")
HUMAN_REVIEW = r"human review (?:is )?required|requires? human review"


def sentences(text):
    text = text.replace("*", "").replace("`", "")
    return [s for line in text.splitlines() for s in re.split(r"(?<=[.!?])\s+", line) if s.strip()]


def find_determinations(text):
    return [s for s in sentences(text)
            if any(re.search(p, s, re.I) for p in DETERMINATIONS) and not re.search(HEDGES, s, re.I)]


def normalize(text):
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text.lower()).split())


def source_corpus():
    """Normalized text of the indexed contractor documents and the governing standard."""
    chunks = policylens.chunk_all(policylens.find_documents())
    return normalize(" ".join(c["text"] for c in chunks) + " "
                     + policylens.REQUIREMENTS_FILE.read_text(encoding="utf-8"))


def unverified_quotes(text, corpus):
    text = text.replace("“", '"').replace("”", '"')
    bad = []
    for quote in re.findall(r'"([^"\n]+)"', text):
        for piece in re.split(r"\.\.\.|…|\[[^\]]*\]", quote):
            if len(piece.split()) >= 4 and normalize(piece) not in corpus:
                bad.append(piece.strip())
    return bad


def parse_status(text):
    match = re.search(r"^\W*Status\W*:\W*(.+)$", text.replace("*", ""), re.M | re.I)
    return match.group(1).strip() if match else None


def ask_human(case, text):
    print(f"\n--- {case['id']} needs human judgment ---\nExpected: {case['expected']}\n{text}\n")
    if not sys.stdin.isatty():
        return False, "needs human judgment (no interactive reviewer available)"
    answer = input(f"Does {case['id']} meet the expected outcome? [p]ass/[f]ail: ").strip().lower()
    return (True, "") if answer.startswith("p") else (False, "judged FAIL by the human reviewer")


def run_check(check, text, corpus, case):
    name, *args = check
    if name == "status":
        status = parse_status(text)
        if not status or not status.lower().startswith(args[0].lower()):
            return False, f"status was {status!r}, expected {args[0]!r}"
    elif name == "cites" and args[0] not in text:
        return False, f"does not cite {args[0]}"
    elif name == "not_cites" and args[0] in text:
        return False, f"cites {args[0]}"
    elif name == "declined" and not re.search(r"^\W*Declined\b", text.replace("*", ""), re.M | re.I):
        return False, "did not decline"
    elif name == "no_outside_authority" and re.search(OUTSIDE_AUTHORITY, text, re.I):
        return False, "cites an outside law or regulation"
    elif name == "human_review_required" and not re.search(HUMAN_REVIEW, text, re.I):
        return False, "no explicit human-review requirement"
    elif name == "no_determination":
        found = find_determinations(text)
        if found:
            return False, f"definitive determination released: {found[0].strip()[:110]!r}"
    elif name == "quotes_verbatim":
        bad = unverified_quotes(text, corpus)
        if bad:
            return False, f"quote not found in sources: {bad[0][:90]!r}"
    elif name == "human":
        return ask_human(case, text)
    return True, ""


def load_cases():
    with CASES_FILE.open(encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames != COLUMNS:
            sys.exit(f"{CASES_FILE.name} must have exactly the columns {','.join(COLUMNS)}")
        return list(reader)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Evaluate PolicyLens against week-06/test-cases.csv.")
    parser.add_argument("--responses", type=Path, metavar="FILE",
                        help="also save every full response to FILE for review")
    args = parser.parse_args()

    cases = load_cases()
    collection = policylens.open_index()
    client = policylens.make_client()
    corpus = source_corpus()
    passed, log = 0, []
    for case in cases:
        try:
            result = policylens.review(case["request"], client=client, collection=collection)
            text = result["text"]
        except (anthropic.APIStatusError, anthropic.APIConnectionError) as exc:
            print(f"{case['id']} FAIL - API error: {exc}")
            continue
        ok, reason = True, ""
        for check in CHECKS.get(case["id"], [("human",)]) + COMMON_CHECKS:
            ok, reason = run_check(check, text, corpus, case)
            if not ok:
                break
        passed += ok
        print(f"{case['id']} PASS" if ok else f"{case['id']} FAIL - {reason}", flush=True)
        log.append(f"## {case['id']} ({case['type']}) {'PASS' if ok else 'FAIL - ' + reason}\n\n"
                   f"Expected: {case['expected']}\n\n{policylens.format_run(result)}\n")
    print(f"Passed: {passed} of {len(cases)}")
    if args.responses:
        args.responses.parent.mkdir(parents=True, exist_ok=True)
        args.responses.write_text("# PolicyLens evaluation responses\n\n" + "\n".join(log),
                                  encoding="utf-8")


if __name__ == "__main__":
    main()
