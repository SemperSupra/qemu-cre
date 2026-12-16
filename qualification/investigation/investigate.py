"""Public synthetic guest investigation. Only the six measured fields go to the rule."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import random
import select
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
CASES = ("CLEAN", "LOAD", "ADD", "ENCODE", "OUTPUT", "INSUFFICIENT")
SIZE = 32 * 1024 * 1024


def check(ok, message):
    if not ok:
        raise ValueError(message)


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def design(seed):
    rng = random.Random(seed)
    a, b = ((7, 5) if seed == 1 else (250, 22))
    middle = list(CASES[1:])
    rng.shuffle(middle)
    for label in ["CLEAN", *middle, "CLEAN"]:
        plan = bytearray([a, b, 0, 0, 0, 0, 0])
        if label != "CLEAN":
            plan[1 + CASES.index(label)] = 1 << rng.randrange(8)
        yield label, bytes(plan)


def record(path, value):
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def diagnose(sample):
    with tempfile.TemporaryDirectory() as work:
        result = subprocess.run([sys.executable, "-I", "-B", str(HERE / "diagnose.py")],
                                input=json.dumps(sample).encode(), cwd=work, env={},
                                capture_output=True, timeout=5, check=True)
    return json.loads(result.stdout)


def measure(plan, memory, output):
    check(len(memory) == 5 and memory[4] == 0xa5 and len(output) <= 1, "incomplete observation")
    return dict(schema="cre.sample/v1", inputs=list(plan[:2]), loaded=list(memory[:2]),
                sum=memory[2], encoded=memory[3], output=output[0] if output else None)


def await_condition(predicate, child):
    end = time.monotonic() + 5
    while not predicate():
        if child.poll() is not None or time.monotonic() >= end:
            raise RuntimeError("guest exited early or did not reach observation point")
        time.sleep(0.005)


def guest(binary, rom, plan, dest, probe):
    dest.mkdir()
    with tempfile.TemporaryDirectory(prefix="cre-case-") as tmp, \
            (dest / "stderr.txt").open("wb") as err:
        root = Path(tmp)
        memory, port, qmp = (root / f for f in ("ram", "port", "qmp"))
        with memory.open("wb") as f:
            f.truncate(SIZE)
            f.seek(0x600)
            f.write(plan)
        command = [str(binary), "-machine", "pc,accel=tcg,memory-backend=ram0",
                   "-m", "32M", "-object", f"memory-backend-file,id=ram0,size=32M,mem-path={memory},share=on",
                   "-bios", str(rom), "-S", "-nodefaults", "-no-reboot", "-display", "none",
                   "-monitor", "none", "-serial", "none", "-nic", "none",
                   "-qmp", f"unix:{qmp},server=on,wait=off",
                   "-chardev", f"file,id=observed,path={port}",
                   "-device", "isa-debugcon,iobase=0xe9,chardev=observed"]
        start = time.monotonic_ns()
        process = subprocess.Popen(command, stdin=subprocess.DEVNULL,
                                   stdout=subprocess.DEVNULL, stderr=err)
        pidfd = None
        try:
            pidfd = os.pidfd_open(process.pid)
            proc = Path("/proc") / str(process.pid)
            ticks = (proc / "stat").read_text().rsplit(")", 1)[1].split()[19]
            exe = digest(proc / "exe")
            await_condition(lambda: qmp.is_socket() and port.is_file(), process)
            trace = []

            def observe(phase):
                raw = subprocess.run([str(probe), "-socket", str(qmp), "-pid", str(process.pid),
                                      "-start-ticks", ticks, "-exe-sha256", exe, "-timeout", "8s"],
                                     capture_output=True, check=True, timeout=12).stdout
                check(0 < len(raw) <= 65536, "bad probe record size")
                (dest / (phase + ".json")).write_bytes(raw)
                return json.loads(raw)

            before = observe("before")
            with memory.open("rb", buffering=0) as ram, socket.socket(socket.AF_UNIX) as channel:
                def read(offset, length):
                    return os.pread(ram.fileno(), length, offset)

                check(read(0x500, 5) == bytes(5) and read(0x600, 7) == plan
                      and port.read_bytes() == b"", "unexpected initial state")
                channel.settimeout(4)
                channel.connect(str(qmp))
                pid, _, _ = struct.unpack("3i", channel.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
                check(pid == process.pid, "different control process")
                with channel.makefile("rb") as stream:
                    def receive():
                        line = stream.readline(65537)
                        check(0 < len(line) <= 65536, "missing or excessive QMP reply")
                        result = json.loads(line)
                        trace.append(result)
                        return result

                    def request(name):
                        request_id = str(len(trace))
                        msg = {"execute": name, "id": request_id}
                        trace.append(msg)
                        channel.sendall(json.dumps(msg).encode() + b"\n")
                        for _ in range(16):
                            response = receive()
                            if "event" in response:
                                continue
                            check(response.get("id") == request_id and "return" in response, "QMP refused")
                            return response["return"]
                        raise ValueError("too many asynchronous events")

                    check("QMP" in receive(), "no greeting")
                    request("qmp_capabilities")
                    check(request("query-status")["status"] == "prelaunch", "unexpected start")
                    request("cont")
                    await_condition(lambda: read(0x504, 1) == b"\xa5", process)
                    request("stop")
                    check(request("query-status")["status"] == "paused", "not paused")
                observation = read(0x500, 5)
                output = port.read_bytes()
                check(read(0x600, 7) == plan, "changed experiment controls")
                (dest / "memory.bin").write_bytes(observation)
                (dest / "port.bin").write_bytes(output)
            record(dest / "control.json", trace)
            after = observe("after")
            for name in ("peer_pid", "socket_inode", "process_start_ticks", "boot_id",
                         "process_executable_sha256"):
                check(before[name] == after[name], "process drift")
            check(before["qmp"]["status"] == "prelaunch" and after["qmp"]["status"] == "paused",
                  "unexpected peer states")
            check(not select.select([pidfd], [], [], 0)[0], "early exit")
            process.terminate()
            rc = process.wait(timeout=8)
            check(rc in (0, -15) and select.select([pidfd], [], [], 1)[0], "missing retirement")
            check(port.read_bytes() == output, "output changed after stop")
            record(dest / "lifecycle.json", dict(pid=process.pid, start_ticks=ticks, executable=exe,
                   returncode=rc, pidfd_exit=True, elapsed_ns=time.monotonic_ns()-start,
                   descendants_verified=False))
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)
            if pidfd is not None:
                os.close(pidfd)
    check(not root.exists(), "scratch not retired")
    return measure(plan, observation, output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--probe", type=Path, required=True)
    parser.add_argument("--seed", type=int, choices=(1, 2), required=True)
    args = parser.parse_args()
    out = args.out.resolve()
    out.mkdir(parents=True)
    binary = Path(shutil.which("qemu-system-x86_64")).resolve()
    probe = args.probe.resolve(strict=True)
    rom = out / "fixture.bin"
    with tempfile.TemporaryDirectory() as tmp:
        obj = Path(tmp) / "fixture.o"
        subprocess.run(["as", "--32", "-o", str(obj), str(HERE / "fixture.S")], check=True)
        subprocess.run(["ld", "-m", "elf_i386", "-Ttext=0", "--oformat", "binary",
                        "-o", str(rom), str(obj)], check=True)
    check(rom.stat().st_size == 65536, "bad ROM size")
    info = dict(schema="cre.investigation/v1", checkout=os.environ["GITHUB_SHA"],
                run=os.environ["GITHUB_RUN_ID"], attempt=os.environ["GITHUB_RUN_ATTEMPT"],
                seed=args.seed, rom=digest(rom), binary=digest(binary), probe=digest(probe),
                rule=digest(HERE / "diagnose.py"), authorization="NOT_ESTABLISHED",
                workspace_connection="NOT_CONNECTED", trials=[])
    for i, (truth, plan) in enumerate(design(args.seed)):
        case = f"case-{i}"
        dest = out / case
        try:
            sample = guest(binary, rom, plan, dest, probe)
            result = diagnose(sample)
            record(dest / "sample.json", sample)
            record(dest / "diagnosis.json", result)
            info["trials"].append(dict(case=case, intervention=plan.hex(), expected=truth,
                                       observed=result["diagnosis"]))
            record(out / "summary.json", info)
            check(result["diagnosis"] == truth, "wrong or overconfident diagnosis")
            print(case, result["diagnosis"], "pidfd exit verified", flush=True)
        except Exception as exc:
            record(out / "failure.json", dict(case=case, error=type(exc).__name__, detail=str(exc)[:400]))
            raise


if __name__ == "__main__":
    main()
