# Can the investigator justify a clean verdict?

This public synthetic check uses the original [reset ROM](../investigation/fixture.S)
and [launch harness](../investigation/investigate.py) at parent
`2d3daf879d2e42c52d407c36d51894c7ec3c3f91`. The two independent
panels add 19 and 42, then 241 and 39 with byte wraparound. Each
case starts a new QEMU process. The model permits one bit change at up
to two distinct stages. Only the first loaded operand can change.
Omitted output is a separate control. The score concerns the first
observed divergence, with no inference about the underlying cause.

A stateless Python process receives just the inputs, output byte or null,
request budget and observation history on stdin. Each subsequent request
starts a fresh process in an empty working directory. No case number,
intervention, evaluator label or advance withholding flag enters the view.
The controller collects RAM and port evidence in full before answering.
Request counts measure information exposed to the rule. The process
boundary does not isolate hostile code, and both channels share QEMU.

## Controls and expected outcomes

| Case | Intervention | Request cap | Result |
| --- | --- | ---: | --- |
| 0 | Clean | 3 | CLEAN |
| 1 | Load and sum cancel | 3 | LOAD |
| 2 | Sum and encoding cancel | 2 | ADD |
| 3 | Encoding and port cancel | 2 | ENCODE |
| 4 | Port | 2 | OUTPUT |
| 5 | Sum | 2 | ADD |
| 6 | Load and port | 2 | LOAD |
| 7 and 8 | Clean versus canceled load | 2 | Both UNRESOLVED |
| 9 and 10 | Canceled load versus clean, requested load withheld | 3 | Both UNRESOLVED |
| 11 | No port byte | 2 | INSUFFICIENT |
| 12 | Fresh clean boot | 3 | CLEAN |

For example, toggling the high bit before 8-bit addition and again
after addition leaves the sum and every later byte correct. A third
measurement of the loaded pair separates cases 0 and 1. Cases 7 and 8
exhaust the budget. Cases 9 and 10 have budget, but receive null when
they request the loaded pair. The rule has to preserve ambiguity in
both pairs. Unavailable data is never substituted with an expected value.

## Reproduction

The read-only public workflow builds the Go observer and reset ROM,
installs QEMU and runs both panels. For an extracted original panel
with verified provider digest and matching source checkout, run

```bash
python3 -I -B -S qualification/paired/test_rule.py
python3 -I -B -S -O qualification/paired/test_rule.py
python3 -I -B -S qualification/paired/verify.py "$PANEL" \
  --run "$RUN_ID" --attempt "$ATTEMPT" --checkout "$CHECKOUT" --seed "$SEED"
```

The independent grader reconstructs the raw observations, examines
the competing explanations for each view and checks the QMP and
immediate process exit evidence. It does not execute the archived ROM.
These are known controls for a fixed decision rule. No learned actor,
platform fidelity, descendant retirement or live workspace is qualified.
