## Comparison prompt

Both messages below were submitted to Claude Code, in this order, and are copied verbatim.

**First message (original comparison prompt):**

```text
We are completing GBUS 562 Week 7 Part B: Choose a Model for Your Capstone.

Our goal is to compare two Claude models on the existing PolicyLens capstone using the same Week 6 test cases, record every run, and evaluate performance, cost, and speed to choose a model for deployment.

Please inspect the existing repository, especially:
- capstone/policylens.py
- week-06/evaluate.py
- week-06/test-cases.csv
- week-06/runs/eval-2.txt
- week-06/writeup.md
- README.md
- .gitignore

I propose comparing Claude Sonnet 5 and Claude Haiku 5.5, provided both are available to my Anthropic API account. Confirm the exact model identifiers supported by the API and verify their standard input and output prices per million tokens using Anthropic's official pricing information. Do not assume the example prices in the lecture are still current.

Propose a minimal Week 7 implementation that:

1. Reuses all 11 Week 6 test cases and the existing PolicyLens evaluation criteria without modifying the original cases.
2. Runs each case independently on both models, retaining our existing output guardrail.
3. Creates week-07/prices.csv with exactly these columns: model,input_per_million,output_per_million.
4. Appends one JSON record per completed test to week-07/runs/compare.jsonl with exactly these required fields: timestamp, model, case_id, input, output, input_tokens, output_tokens, seconds, result.
5. Records the actual input and output token usage and total elapsed seconds across all Claude API calls for each case. Do not estimate token usage, and leave prompt caching disabled.
6. Uses the same objective PASS/FAIL criteria from Week 6 for both models. Preserve failures honestly; do not modify expected outcomes to improve scores.
7. Calculates each model's pass count, average cost per run, and average response time from its logged runs using the verified prices.
8. Creates week-07/prompts.md with a ## Comparison prompt section preserving the exact wording of this prompt.
9. Produces week-07/writeup.md with all four required headings and exact labeled lines from the Week 7 assignment.
10. Adds item 7 to the README Weekly Work list.

Our final model decision will consider accuracy first, then cost and speed. Do not select a winner before collecting results.

Security: Our API key file is named API Key.txt, with a space, and is located in the parent folder above the repository. Read it at runtime only. Never print, copy, commit, or embed the key.

Keep the existing Week 6 work unchanged. Do not build a user interface or implement additional PolicyLens modules.

IMPORTANT: For now, inspect and propose your plan only. Do not create or modify files, make paid API calls, commit, or push.

End with a concise plan of no more than 15 lines and identify any critical issues that could affect the comparison.
```

**Second message (approval and implementation instruction):**

```text
I approve your Week 7 comparison plan using claude-sonnet-5 and claude-haiku-5-5, the prices you verified, and all 11 existing Week 6 test cases.

Proceed with implementing the minimum Week 7 comparison. Preserve the original Week 6 files and PolicyLens code. Disable model fallbacks, hidden retries, and prompt caching for these runs. Use medium effort for both models and capture the actual input tokens, output tokens, and elapsed seconds across every Claude call.

The comparison log must be append-only at week-07/runs/compare.jsonl, with all nine fields required by the assignment. Do not fabricate or manually edit run records. Use the same Week 6 PASS/FAIL checks for both models.

The Week 7 writeup must contain exactly these four headings:

## What I Built
## Why This Approach
## Example Run
## Reflection

Under ## Why This Approach, use these exact labels, each followed by its value on the same line:

Tool tested:
Model A:
Model A passed:
Model A cost per run:
Model A seconds:
Model B:
Model B passed:
Model B cost per run:
Model B seconds:

Under ## Example Run, include the actual unedited output printed by the comparison program, containing cases and their PASS/FAIL outcomes.

Under ## Reflection, use:

Model chosen:
Reason:
Monthly volume:
Monthly cost:

Tool tested must begin with Capstone. Reason must begin with Quality, Cost, or Speed and contain at least 15 words.

Use a provisional monthly volume of 200 PolicyLens review requests. Explain that this is a planning assumption, not an observed usage figure.

Do not decide which model to select until both models have completed testing. Do not include a model recommendation in the final writeup unless it is supported by the results.

Save this exact instruction and my original Week 7 comparison prompt verbatim in week-07/prompts.md under ## Comparison prompt, preserving which wording was actually submitted rather than inventing a replacement.

First implement and validate the comparison program without paid API calls. Then run the 22 authorized model evaluations, calculate the metrics from the real log, and report the results in a concise table.

After the results are available, STOP before finalizing the model selection, committing, or pushing. I want to review the accuracy, failure types, cost, and speed before making the final model decision.

Keep the final terminal summary to 15 lines or fewer. Never print or save the API key, which is stored as ../API Key.txt (with a space).
```
