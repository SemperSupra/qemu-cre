"""Read-only receipt consistency rules for ordinary graphics QA.

Inputs are explicit recorded facts, not raw-log cause inference.
No system/device access, rendering, command execution or hardware qualification.
"""
from typing import Any

PHASES = {"setup", "invocation", "test", "not_run"}
OUTCOMES = {"pass", "fail", "timeout", "unknown", "not_run"}
BACKENDS = {"cpu-software", "hardware-reported", "unknown"}
ORACLES = {"pass", "fail", "not_run", "unknown"}
FIELDS = {"phase", "outcome", "exit_code", "oracle", "backend"}

def assess(receipt: dict[str, Any]) -> str:
    """Return one bounded evidence disposition; never assert root cause."""
    if type(receipt) is not dict or set(receipt) != FIELDS:
        return "INVALID"
    phase, outcome = receipt["phase"], receipt["outcome"]
    exit_code, oracle, backend = receipt["exit_code"], receipt["oracle"], receipt["backend"]
    if not all(type(v) is str for v in (phase, outcome, oracle, backend)):
        return "INVALID"
    if phase not in PHASES or outcome not in OUTCOMES or oracle not in ORACLES or backend not in BACKENDS:
        return "INVALID"
    if exit_code is not None and type(exit_code) is not int:
        return "INVALID"
    if phase == "not_run":
        return "NOT_RUN" if (outcome, exit_code, oracle) == ("not_run", None, "not_run") else "INVALID"
    if outcome == "not_run":
        return "INVALID"
    if phase != "test" and oracle not in {"not_run", "unknown"}:
        return "INVALID"
    if outcome == "timeout":
        return "TIMEOUT" if oracle in {"not_run", "unknown"} else "INVALID"
    if outcome == "unknown":
        return "INCONCLUSIVE"
    if outcome == "pass":
        if exit_code != 0:
            return "INVALID" if exit_code is not None else "INCONCLUSIVE"
        if phase != "test":
            return "INCONCLUSIVE"
        if oracle != "pass":
            return "INVALID" if oracle == "fail" else "INCONCLUSIVE"
        return "PASS_SCOPED" if backend != "unknown" else "INCONCLUSIVE"
    if outcome == "fail":
        if phase == "test":
            if oracle == "pass":
                return "INCONCLUSIVE"
            return "TEST_FAIL" if oracle == "fail" else "INCONCLUSIVE"
        if exit_code is None:
            return "INCONCLUSIVE"
        if exit_code == 0:
            return "INVALID"
        return "SETUP_FAIL" if phase == "setup" else "INVOCATION_FAIL"
    return "INVALID"
