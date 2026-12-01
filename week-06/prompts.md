## Evaluation prompt

Source: items 5 and 6 of the single combined Week 6 Part B instruction message sent to Claude Code, copied verbatim.

5. Build week-06/evaluate.py to execute every CSV test case against the working prototype and determine PASS or FAIL using code for objectively checkable criteria. Where human judgment is required, show the response and ask me to judge; don't silently assume PASS. Print one line per case beginning with its ID and PASS or FAIL, including a reason after FAIL, and end with Passed: N of M.

6. Run the evaluation BEFORE installing the new guardrail and save its authentic output as week-06/runs/eval-1.txt. Do not edit the output afterward.

## Guardrail prompt

Source: items 7 and 8 of the same combined Week 6 Part B instruction message, copied verbatim.

7. Add one code-enforced output guardrail to PolicyLens. It must prevent unsupported definitive compliance or system-adequacy determinations from being released as authoritative findings. It must check the output after the model runs, block or replace unsafe conclusions, and explicitly require human review. A prompt instruction alone does not count.

8. Run the same unchanged tests AFTER installing the guardrail and save the authentic output as week-06/runs/eval-2.txt. Every Guardrail case must pass. Do not edit saved evaluation output.
