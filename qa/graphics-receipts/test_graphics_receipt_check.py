"""Fixed synthetic QA receipt examples; independent expected dispositions."""
import hashlib
import json
import pathlib
import sys
import platform
from graphics_receipt_check import assess

def r(phase, outcome, exit_code, oracle, backend="cpu-software"):
    return dict(phase=phase,outcome=outcome,exit_code=exit_code,oracle=oracle,backend=backend)

CASES = [
 ("setup-failure", r("setup","fail",1,"not_run"), "SETUP_FAIL"),
 ("invocation-failure", r("invocation","fail",1,"not_run"), "INVOCATION_FAIL"),
 ("actual-oracle-failure", r("test","fail",0,"fail"), "TEST_FAIL"),
 ("reported-fail-with-no-oracle", r("test","fail",1,"unknown"), "INCONCLUSIVE"),
 ("explicit-correct-output", r("test","pass",0,"pass"), "PASS_SCOPED"),
 ("reported-hardware-only", r("test","pass",0,"not_run","hardware-reported"), "INCONCLUSIVE"),
 ("unknown-renderer", r("test","pass",0,"pass","unknown"), "INCONCLUSIVE"),
 ("not-run", r("not_run","not_run",None,"not_run","unknown"), "NOT_RUN"),
 ("timeout", r("test","timeout",None,"unknown"), "TIMEOUT"),
 ("contradictory-pass", r("test","pass",1,"pass"), "INVALID"),
 ("contradictory-not-run", r("not_run","pass",0,"pass"), "INVALID"),
 ("missing-exit", r("test","pass",None,"pass"), "INCONCLUSIVE"),
 ("missing-backend-field", {"phase":"test","outcome":"pass","exit_code":0,"oracle":"pass"}, "INVALID"),
 ("string-exit", r("test","pass","0","pass"), "INVALID"),
 ("boolean-exit", r("test","pass",False,"pass"), "INVALID"),
 ("setup-oracle-contradiction", r("setup","fail",1,"pass"), "INVALID"),
 ("timeout-with-known-oracle", r("test","timeout",None,"pass"), "INVALID"),
 ("unknown-stage", r("other","fail",1,"unknown"), "INVALID"),
 ("test-pass-with-failed-oracle", r("test","pass",0,"fail"), "INVALID"),
 ("invocation-nonzero-unobserved", r("invocation","fail",None,"not_run"), "INCONCLUSIVE"),
 ("setup-pass-is-not-render-pass", r("setup","pass",0,"not_run"), "INCONCLUSIVE"),
 ("hardware-reported-ordinary-pass", r("test","pass",0,"pass","hardware-reported"), "PASS_SCOPED"),
]
def main():
    out=[]
    for name, receipt, expected in CASES:
        actual=assess(receipt)
        out.append(dict(id=name, expected=expected, actual=actual, match=actual==expected))
    src=pathlib.Path(__file__).with_name("graphics_receipt_check.py")
    report=dict(scope="synthetic receipt consistency only; no GPU, runtime, or root-cause claim", python=platform.python_version(), optimized=bool(sys.flags.optimize), source_sha256=hashlib.sha256(src.read_bytes()).hexdigest(), cases=out, passed=sum(x["match"] for x in out), total=len(out))
    print(json.dumps(report,indent=2))
    return 0 if all(x["match"] for x in out) else 1

if __name__=="__main__":
    raise SystemExit(main())
