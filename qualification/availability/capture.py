"""Public synthetic availability and recovery panels. No policy runs here."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "investigation"))
sys.path.insert(0, str(ROOT / "paired"))
from investigate import HERE as SOURCE, check, digest, guest, record
from verify import check_host, data, load, model, same

ROM = "9dd0a38faea7b13b8874d594f939d949ea6b17aa228b51e6f65a5397194b0f68"
MASKS = ("0000000000", "8080000000", "0004040000", "0000101000", "0000002000",
         "0002000000", "0100000800", "4000000000", "0000800000", "0000000001")
STAGES = ("LOAD", "ADD", "ENCODE")


def schedule(seed):
    pair = bytes({1: (53, 74), 2: (224, 83)}[seed])
    for loss in (None, "ADD", "LOAD", "ENCODE"):
        for masks in MASKS:
            yield pair + bytes.fromhex(masks), loss, False
        if loss:
            for masks in MASKS[:2]:
                yield pair + bytes.fromhex(masks), None, True


def disclose(sample, loss):
    view = {"inputs": sample["inputs"], "output": sample["output"],
            "LOAD": sample["loaded"], "ADD": sample["sum"], "ENCODE": sample["encoded"]}
    if loss:
        del view[loss]
    return view


def audit(out, seed, run, attempt, checkout):
    doc = load(out / "summary.json")
    check(doc["schema"] == "cre.availability/v1" and doc["run"] == run and
          doc["attempt"] == attempt and doc["checkout"] == checkout and same(doc["seed"], seed)
          and doc["workspace_connection"] == "NOT_CONNECTED" and
          doc["authorization"] == "NOT_ESTABLISHED", "context")
    check(digest(out / "fixture.bin") == doc["rom"] == ROM, "ROM drift")
    check(len(doc["trials"]) == 46 and not (out / "failure.json").exists(), "partial panel")
    seen = set()
    for i, (plan, loss, restored) in enumerate(schedule(seed)):
        case = f"case-{i}"
        folder = out / case
        check(same(doc["trials"][i], dict(case=case, intervention=plan.hex(),
                                         unavailable=loss, recovery=restored)), "plan drift")
        expected = model(*plan[:2], plan[2:])
        memory = bytes([*expected["LOAD"], expected["ADD"], expected["ENCODE"], 165])
        port = b"" if expected["OUTPUT"] is None else bytes([expected["OUTPUT"]])
        check(data(folder / "memory.bin") == memory and data(folder / "port.bin") == port,
              "observation drift")
        view = dict(inputs=list(plan[:2]), output=expected["OUTPUT"])
        view.update({key: expected[key] for key in STAGES if key != loss})
        check(same(view, load(folder / "view.json")), "disclosure drift")
        seen.add(check_host(folder, doc["binary"]))
    check(len(seen) == 46, "process reuse")
    print("PASS 46 unique exits, 30 limited views, 6 recovery boots")


def capture(out, seed, probe):
    out.mkdir(parents=True)
    binary = Path(shutil.which("qemu-system-x86_64")).resolve(strict=True)
    rom = out / "fixture.bin"
    with tempfile.TemporaryDirectory() as tmp:
        obj = Path(tmp) / "fixture.o"
        subprocess.run(["as", "--32", "-o", str(obj), str(SOURCE / "fixture.S")], check=True)
        subprocess.run(["ld", "-m", "elf_i386", "-Ttext=0", "--oformat", "binary",
                        "-o", str(rom), str(obj)], check=True)
    check(digest(rom) == ROM, "unexpected ROM")
    info = dict(schema="cre.availability/v1", checkout=os.environ["GITHUB_SHA"],
                run=os.environ["GITHUB_RUN_ID"], attempt=os.environ["GITHUB_RUN_ATTEMPT"],
                seed=seed, rom=ROM, binary=digest(binary), probe=digest(probe),
                authorization="NOT_ESTABLISHED", workspace_connection="NOT_CONNECTED", trials=[])
    for i, (plan, loss, restored) in enumerate(schedule(seed)):
        case = f"case-{i}"
        try:
            sample = guest(binary, rom, plan, out / case, probe)
            record(out / case / "view.json", disclose(sample, loss))
            info["trials"].append(dict(case=case, intervention=plan.hex(),
                                       unavailable=loss, recovery=restored))
            record(out / "summary.json", info)
        except Exception as exc:
            record(out / "failure.json", dict(case=case, error=type(exc).__name__))
            raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--seed", type=int, choices=(1, 2), required=True)
    parser.add_argument("--probe", type=Path)
    parser.add_argument("--audit", nargs=3, metavar=("RUN", "ATTEMPT", "CHECKOUT"))
    args = parser.parse_args()
    if args.audit and not args.probe:
        audit(args.out, args.seed, *args.audit)
    elif args.probe and not args.audit:
        capture(args.out.resolve(), args.seed, args.probe.resolve(strict=True))
    else:
        parser.error("select either --probe or --audit")
