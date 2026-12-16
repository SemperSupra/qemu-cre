"""Fresh synthetic boots with a separate, measurement-limited rule process."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "investigation"))
from investigate import HERE as SOURCE, check, digest, guest, record

# load, sum, encoding, port, omit. The grader independently reconstructs truth.
PLAN = (
    ("0000000000", 3, None, "CLEAN"),
    ("8080000000", 3, None, "LOAD"),
    ("0004040000", 2, None, "ADD"),
    ("0000101000", 2, None, "ENCODE"),
    ("0000002000", 2, None, "OUTPUT"),
    ("0002000000", 2, None, "ADD"),
    ("0100000800", 2, None, "LOAD"),
    ("0000000000", 2, None, "UNRESOLVED"),
    ("8080000000", 2, None, "UNRESOLVED"),
    ("8080000000", 3, "LOAD", "UNRESOLVED"),
    ("0000000000", 3, "LOAD", "UNRESOLVED"),
    ("0000000001", 2, None, "INSUFFICIENT"),
    ("0000000000", 3, None, "CLEAN"),
)


def design(seed):
    operands = {1: (19, 42), 2: (241, 39)}[seed]
    for suffix, budget, withheld, expected in PLAN:
        yield bytes(operands) + bytes.fromhex(suffix), budget, withheld, expected


def assess(sample, budget, withheld):
    # The rule only receives the present view, with no case index or plan.
    view = dict(inputs=sample["inputs"], output=sample["output"], budget=budget, observations=[])
    fields = {"LOAD": "loaded", "ADD": "sum", "ENCODE": "encoded"}
    requested = set()
    for _ in range(budget + 1):
        with tempfile.TemporaryDirectory() as work:
            result = subprocess.run([sys.executable, "-I", "-B", "-S", str(HERE / "rule.py")],
                                    input=json.dumps(view).encode(), cwd=work, env={},
                                    capture_output=True, timeout=5, check=True)
        reply = json.loads(result.stdout)
        if set(reply) == {"decision"}:
            return dict(view, decision=reply["decision"])
        check(set(reply) == {"ask"} and len(requested) < budget, "invalid request")
        stage = reply["ask"]
        check(stage in fields and stage not in requested, "unexpected or repeated stage")
        requested.add(stage)
        value = None if withheld == stage else sample[fields[stage]]
        view["observations"].append(dict(stage=stage, value=value))
    raise ValueError("rule did not terminate")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--probe", type=Path, required=True)
    parser.add_argument("--seed", type=int, choices=(1, 2), required=True)
    args = parser.parse_args()
    out = args.out.resolve()
    out.mkdir(parents=True)
    binary = Path(shutil.which("qemu-system-x86_64")).resolve(strict=True)
    probe = args.probe.resolve(strict=True)
    rom = out / "fixture.bin"
    with tempfile.TemporaryDirectory() as tmp:
        obj = Path(tmp) / "fixture.o"
        subprocess.run(["as", "--32", "-o", str(obj), str(SOURCE / "fixture.S")], check=True)
        subprocess.run(["ld", "-m", "elf_i386", "-Ttext=0", "--oformat", "binary",
                        "-o", str(rom), str(obj)], check=True)
    check(digest(rom) == "9dd0a38faea7b13b8874d594f939d949ea6b17aa228b51e6f65a5397194b0f68",
          "unexpected ROM")
    info = dict(schema="cre.paired/v1", checkout=os.environ["GITHUB_SHA"],
                run=os.environ["GITHUB_RUN_ID"], attempt=os.environ["GITHUB_RUN_ATTEMPT"],
                seed=args.seed, rom=digest(rom), binary=digest(binary), probe=digest(probe),
                rule=digest(HERE / "rule.py"), authorization="NOT_ESTABLISHED",
                workspace_connection="NOT_CONNECTED", trials=[])
    counts = Counter()
    for i, (plan, budget, withheld, expected) in enumerate(design(args.seed)):
        case = f"case-{i}"
        dest = out / case
        try:
            sample = guest(binary, rom, plan, dest, probe)
            result = assess(sample, budget, withheld)
            record(dest / "assessment.json", result)
            observed = result["decision"]
            counts[observed] += 1
            info["trials"].append(dict(case=case, intervention=plan.hex(), budget=budget,
                                       withheld=withheld, observed=observed))
            record(out / "summary.json", info)
            check(observed == expected, "wrong or overconfident decision")
            print(case, observed, len(result["observations"]), "requests, pidfd exit verified", flush=True)
        except Exception as exc:
            record(out / "failure.json", dict(case=case, error=type(exc).__name__, detail=str(exc)[:400]))
            raise
    print(json.dumps(counts, sort_keys=True))


if __name__ == "__main__":
    main()
