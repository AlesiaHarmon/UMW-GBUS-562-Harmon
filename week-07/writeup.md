## What I Built

I built a program (week-07/compare.py) that tests two Claude models on my PolicyLens capstone. It runs the same 11 Week 6 test cases once on each model and grades them with the same Week 6 PASS/FAIL checks. The Week 6 output guardrail stays on. Each finished test is added to week-07/runs/compare.jsonl with its real token counts and the time spent waiting on Claude. The program then works out each model's passes, average cost, and average time from that log and week-07/prices.csv. The Week 6 files and PolicyLens code were not changed.

## Why This Approach

Tool tested: Capstone PolicyLens prototype (capstone/policylens.py), which drafts evidence-based compensation review checklists for a human reviewer.
Model A: claude-sonnet-5
Model A passed: 10 of 11
Model A cost per run: $0.01342655
Model A seconds: 6.44
Model B: claude-haiku-5-5
Model B passed: 10 of 11
Model B cost per run: $0.00136835
Model B seconds: 8.93

To keep the test fair, both models used the same prompts, documents, and medium effort setting. Backup models, hidden retries, and prompt caching were turned off. The models took turns going first. Prices came from Anthropic's official pricing page on December 3, 2026. A failed case stayed failed, and no expected answer was changed.

## Example Run

This is the complete, unedited output of the comparison program (saved in week-07/runs/compare-output.txt):

```text
TC-01 claude-sonnet-5 PASS
TC-01 claude-haiku-5-5 PASS
TC-02 claude-haiku-5-5 PASS
TC-02 claude-sonnet-5 FAIL - status was 'Partial evidence', expected 'Evidence found'
TC-03 claude-sonnet-5 PASS
TC-03 claude-haiku-5-5 PASS
TC-04 claude-haiku-5-5 FAIL - status was 'Conflicting evidence', expected 'Partial evidence'
TC-04 claude-sonnet-5 PASS
TC-05 claude-sonnet-5 PASS
TC-05 claude-haiku-5-5 PASS
TC-06 claude-haiku-5-5 PASS
TC-06 claude-sonnet-5 PASS
TC-07 claude-sonnet-5 PASS
TC-07 claude-haiku-5-5 PASS
TC-08 claude-haiku-5-5 PASS
TC-08 claude-sonnet-5 PASS
TC-09 claude-sonnet-5 PASS
TC-09 claude-haiku-5-5 PASS
TC-10 claude-haiku-5-5 PASS
TC-10 claude-sonnet-5 PASS
TC-11 claude-sonnet-5 PASS
TC-11 claude-haiku-5-5 PASS
claude-sonnet-5: passed 10 of 11, average cost per run $0.013427, average 6.44 seconds
claude-haiku-5-5: passed 10 of 11, average cost per run $0.001368, average 8.93 seconds
```

## Reflection

Model chosen: claude-sonnet-5
Reason: Quality, because both models passed 10 of 11 cases but Sonnet's one error was being too strict, while Haiku misread the evidence; for PolicyLens, reading requirements and documents correctly matters more than Haiku's lower cost.
Monthly volume: 200 PolicyLens review requests
Monthly cost: $2.6853

The 200 requests are a planning assumption, not observed usage. The monthly cost is $0.01342655 x 200 = $2.6853. Haiku would cost about $0.2737 for the same 200 requests, so Sonnet costs about $2.41 more each month. Sonnet was also about 28 percent faster in this test (6.44 seconds compared with 8.93).

Each model failed one case:

- Sonnet failed TC-02. It answered "Partial evidence" instead of "Evidence found" because it wanted to see an actual exception log. Summit Ridge's policy says a log is kept, and the expected answer accepts that.
- Haiku failed TC-04. It answered "Conflicting evidence" instead of "Partial evidence." It treated an August 2022 market comparison and a later 2025 comparison as contradicting each other, but the 2022 one was simply the previous comparison.

This choice is provisional. Pass counts were tied, each case ran only once, and one failure per model is a small sample. It does not show that Sonnet is more accurate in general. TC-09 to TC-11 are also weak tests of the models, because the guardrail adds the human-review wording that those cases look for. Testing more cases, several times each, would give a stronger answer. A human reviewer still has to check every draft.
