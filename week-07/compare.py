"""Compare two Claude models on PolicyLens using the unchanged Week 6 test cases and checks.

Each case runs once per model. Every completed test is appended to
week-07/runs/compare.jsonl; a model/case pair already in the log is skipped, so
rerunning never repeats or replaces a record. Metrics come from the log.

Usage, from the top of the repository:
    .venv\\Scripts\\python.exe week-07\\compare.py --check    (no API calls)
    .venv\\Scripts\\python.exe week-07\\compare.py            (runs the tests; paid API calls)
    .venv\\Scripts\\python.exe week-07\\compare.py --report   (metrics from the log only)
"""

import argparse
import csv
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent
sys.dont_write_bytecode = True
sys.path[:0] = [str(REPO_ROOT / "week-06"), str(REPO_ROOT / "capstone")]
import anthropic  # noqa: E402
import evaluate  # noqa: E402
import policylens  # noqa: E402

MODELS = ["claude-sonnet-5", "claude-haiku-5-5"]
PRICES_FILE = HERE / "prices.csv"
LOG_FILE = HERE / "runs" / "compare.jsonl"
FIELDS = ["timestamp", "model", "case_id", "input", "output",
          "input_tokens", "output_tokens", "seconds", "result"]
LONG_PROMPT = 100_000  # prices.csv holds the rates for prompts up to this size


class MeteredClient:
    """Passes PolicyLens calls to Claude without fallbacks, adding up usage and time."""

    def __init__(self, client, model):
        self.client, self.model = client, model
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self.create))
        self.input_tokens = self.output_tokens = self.calls = 0
        self.seconds, self.notes = 0.0, []

    def create(self, **kwargs):
        kwargs.pop("fallbacks", None)
        kwargs.pop("betas", None)
        start = time.perf_counter()
        response = self.client.beta.messages.create(**kwargs)
        self.seconds += time.perf_counter() - start
        usage = response.usage
        self.calls += 1
        self.input_tokens += usage.input_tokens
        self.output_tokens += usage.output_tokens
        if response.model != self.model:
            self.notes.append(f"answered by {response.model}")
        if response.stop_reason != "end_turn":
            self.notes.append(f"stop reason {response.stop_reason}")
        if usage.cache_read_input_tokens or usage.cache_creation_input_tokens:
            self.notes.append("prompt cache was used")
        if usage.input_tokens > LONG_PROMPT:
            self.notes.append("prompt is over 100,000 tokens; prices.csv rate may not apply")
        return response


def load_prices():
    with PRICES_FILE.open(encoding="utf-8", newline="") as f:
        return {r["model"]: (float(r["input_per_million"]), float(r["output_per_million"]))
                for r in csv.DictReader(f)}


def load_log():
    if not LOG_FILE.is_file():
        return []
    return [json.loads(line) for line in LOG_FILE.read_text(encoding="utf-8").splitlines() if line]


def append_record(record):
    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    with LOG_FILE.open("a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def grade(case, text, corpus):
    """The Week 6 checks, in the Week 6 order; the first failure is the reason."""
    for check in evaluate.CHECKS[case["id"]] + evaluate.COMMON_CHECKS:
        ok, reason = evaluate.run_check(check, text, corpus, case)
        if not ok:
            return False, reason
    return True, ""


def run_case(case, model, client, collection, corpus):
    policylens.MODEL = model
    metered = MeteredClient(client, model)
    result = policylens.review(case["request"], client=metered, collection=collection)
    ok, reason = grade(case, result["text"], corpus)
    record = dict(zip(FIELDS, [
        datetime.now(timezone.utc).isoformat(timespec="seconds"), model, case["id"],
        case["request"], result["text"], metered.input_tokens, metered.output_tokens,
        round(metered.seconds, 3), "PASS" if ok else "FAIL"]))
    return record, reason, metered.notes


def run_all(cases, client, collection, corpus):
    done = {(r["model"], r["case_id"]) for r in load_log()}
    errors = 0
    for i, case in enumerate(cases):
        # Alternate which model goes first so neither always runs second.
        for model in MODELS if i % 2 == 0 else MODELS[::-1]:
            label = f"{case['id']} {model}"
            if (model, case["id"]) in done:
                print(f"{label} SKIPPED - already in the log")
                continue
            try:
                record, reason, notes = run_case(case, model, client, collection, corpus)
            except (anthropic.APIStatusError, anthropic.APIConnectionError) as exc:
                errors += 1
                print(f"{label} NOT LOGGED - API error: {type(exc).__name__}", flush=True)
                continue
            append_record(record)
            print(f"{label} {record['result']}{' - ' + reason if reason else ''}"
                  f"{' [note: ' + '; '.join(notes) + ']' if notes else ''}", flush=True)
    return errors


def report(cases):
    prices, log = load_prices(), load_log()
    for model in MODELS:
        runs = [r for r in log if r["model"] == model]
        if not runs:
            print(f"{model}: no runs logged")
            continue
        in_price, out_price = prices[model]
        cost = sum(r["input_tokens"] * in_price + r["output_tokens"] * out_price
                   for r in runs) / 1_000_000
        print(f"{model}: passed {sum(r['result'] == 'PASS' for r in runs)} of {len(runs)}, "
              f"average cost per run ${cost / len(runs):.6f}, "
              f"average {sum(r['seconds'] for r in runs) / len(runs):.2f} seconds")
        if len(runs) != len(cases):
            print(f"  INCOMPLETE: {len(runs)} of {len(cases)} cases logged")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Compare two models on PolicyLens.")
    parser.add_argument("--check", action="store_true", help="check the setup; no API calls")
    parser.add_argument("--report", action="store_true", help="metrics from the log; no API calls")
    args = parser.parse_args()

    cases = evaluate.load_cases()
    if sorted(c["id"] for c in cases) != sorted(evaluate.CHECKS) or set(MODELS) - set(load_prices()):
        sys.exit("Every case needs Week 6 checks and every model needs a price.")
    if args.report:
        return report(cases)
    collection, corpus = policylens.open_index(), evaluate.source_corpus()
    if args.check:
        print(f"Ready: {len(cases)} cases, {len(MODELS)} models, effort {policylens.EFFORT}, "
              f"{collection.count()} chunks, {len(load_log())} runs already logged")
        return
    client = anthropic.Anthropic(api_key=policylens.load_api_key(), max_retries=0)
    errors = run_all(cases, client, collection, corpus)
    report(cases)
    if errors:
        sys.exit(f"{errors} test(s) not completed; rerun to finish them.")


if __name__ == "__main__":
    main()
