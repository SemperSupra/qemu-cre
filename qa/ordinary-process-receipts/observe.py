"""Ordinary process receipt observations: controlled synthetic child only."""
import hashlib
import json
import os
import pathlib
import platform
import subprocess
import sys
import time

# These fixed commands neither read inputs nor contact any service.
CHILDREN = {
    "voluntary-124": "raise SystemExit(124)",
    "delayed": "import time; time.sleep(3)",
    "ordinary-zero": "raise SystemExit(0)",
}
LIMIT_SECONDS = 1

def observe(boundary, workload):
    process = [sys.executable, "-c", CHILDREN[workload]]
    if boundary == "gnu-wrapper":
        process = ["timeout", "1s", *process]
    started = time.monotonic()
    try:
        # The external guard is only a separate safety bound for the wrapper.
        completed = subprocess.run(process, capture_output=True, text=True,
                                   timeout=8 if boundary == "gnu-wrapper" else LIMIT_SECONDS,
                                   env=dict(os.environ, LC_ALL="C"), check=False)
        return dict(boundary=boundary, workload=workload,
                    return_code=completed.returncode,
                    supervisor_timeout_event=False,
                    stdout=completed.stdout, stderr=completed.stderr,
                    elapsed_s=time.monotonic()-started)
    except subprocess.TimeoutExpired:
        return dict(boundary=boundary, workload=workload, return_code=None,
                    supervisor_timeout_event=True,
                    elapsed_s=time.monotonic()-started)

def main():
    rows = [observe(b, w) for b in ("gnu-wrapper", "python-supervisor")
            for w in CHILDREN]
    observed = {(r["boundary"], r["workload"]):
                (r["return_code"], r["supervisor_timeout_event"]) for r in rows}
    expected = {
        ("gnu-wrapper", "voluntary-124"): (124, False),
        ("gnu-wrapper", "delayed"): (124, False),
        ("gnu-wrapper", "ordinary-zero"): (0, False),
        ("python-supervisor", "voluntary-124"): (124, False),
        ("python-supervisor", "delayed"): (None, True),
        ("python-supervisor", "ordinary-zero"): (0, False),
    }
    version = subprocess.run(["timeout", "--version"], check=True, capture_output=True,
                             text=True, timeout=5).stdout.splitlines()[0]
    print(json.dumps(dict(scope="ordinary fixed synthetic process receipt observation; no GPU or external target",
                          python=platform.python_version(), timeout_version=version,
                          source_sha256=hashlib.sha256(pathlib.Path(__file__).read_bytes()).hexdigest(),
                          rows=rows, matched=sum(observed[k] == v for k,v in expected.items()),
                          total=len(expected)), indent=2))
    return 0 if observed == expected else 1

if __name__ == "__main__":
    raise SystemExit(main())
