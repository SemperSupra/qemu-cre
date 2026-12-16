"""One continuous guest per panel. Record every request, reply and guest commit."""
import argparse
import json
import os
from pathlib import Path
import select
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "paired"))
sys.path.insert(0, str(HERE.parent / "investigation"))
from investigate import SIZE, await_condition, check, digest, record
from verify import check_host, data, load, model, same

ROM = "33aa8fd3b2a783fbb7c899746677d58c99c71fff2cbb162ded551e0c862248d1"
FIELDS = {1: slice(0, 2), 2: slice(2, 3), 4: slice(3, 4)}


def schedule(seed):
    a, b = {1: (32, 57), 2: (232, 63)}[seed]
    for block, field in enumerate((2, 1, 4) if seed == 1 else (4, 1, 2)):
        for phase in range(6):
            x = a + block + (7 if phase >= 4 else 0)
            flip = 128 if phase == 4 else 0
            yield field, phase, bytes([x, b, flip, flip, 0, 0])


def payload(raw, field):
    return raw[FIELDS[field]].ljust(2, b"\x00")


def drive(fd, child, seed, dest):
    sequence = 0
    history = {}
    records = []

    def send(op, tag=0, value=b"\0\0"):
        nonlocal sequence
        sequence += 1
        packet = bytes([op, tag]) + value
        check(os.pwrite(fd, packet, 0x611) == 4, "packet write")
        check(os.pwrite(fd, bytes([sequence]), 0x610) == 1, "commit write")
        await_condition(lambda: os.pread(fd, 1, 0x510) == bytes([sequence]), child)
        reply = os.pread(fd, 10, 0x510)
        messages.append([packet.hex(), reply.hex(), time.monotonic_ns()])
        return reply

    for epoch, (target, phase, plan) in enumerate(schedule(seed), 1):
        messages = []
        check(os.pwrite(fd, plan, 0x600) == 6, "plan write")
        send(0)
        raw = os.pread(fd, 5, 0x500)
        history[epoch] = raw
        for field in FIELDS:
            if field != target:
                send(field, epoch, payload(raw, field))
        if phase in (2, 3):
            send(target, epoch - 2, payload(history[epoch-2], target))
        if phase not in (1, 2):
            send(target, epoch, payload(raw, target))
        if phase == 4:
            send(target, epoch - 2, payload(history[epoch-2], target))
        if phase == 5:
            original = payload(raw, target)
            send(target, epoch, bytes([original[0] ^ 1, original[1]]))
        final = send(8)
        if phase == 1:
            send(target, epoch, payload(raw, target))
        check(os.pread(fd, 6, 0x600) == plan, "changed plan")
        records.append(dict(epoch=epoch, plan=plan.hex(), raw=raw.hex(),
                            messages=messages, committed=final.hex()))
        record(dest / "epochs.json", records)


def prepare_output(dest):
    dest.mkdir(parents=True, exist_ok=False)


def guest(binary, rom, seed, dest, probe):
    prepare_output(dest)
    with tempfile.TemporaryDirectory(prefix="cre-case-") as tmp, \
            (dest / "stderr.txt").open("wb") as err:
        root = Path(tmp)
        memory, port, qmp = (root / f for f in ("ram", "port", "qmp"))
        with memory.open("wb") as f:
            f.truncate(SIZE)
            f.seek(0x600)
            f.write(bytes(7))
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
            with memory.open("r+b", buffering=0) as ram, socket.socket(socket.AF_UNIX) as channel:
                def read(offset, length):
                    return os.pread(ram.fileno(), length, offset)

                check(read(0x500, 5) == bytes(5) and read(0x600, 7) == bytes(7)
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
                    drive(ram.fileno(), process, seed, dest)
                    request("stop")
                    check(request("query-status")["status"] == "paused", "not paused")
                output = port.read_bytes()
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


def verify_stream(rows, port, seed):
    check(len(rows) == 18, "epoch count")
    stream = bytearray([176])
    seq = last_time = 0
    history = {}
    for epoch, (target, phase, plan) in enumerate(schedule(seed), 1):
        row = rows[epoch-1]
        sample = model(*plan[:2], [*plan[2:], 0])
        raw = bytes([*sample["LOAD"], sample["ADD"], sample["ENCODE"], sample["OUTPUT"]])
        history[epoch] = raw
        check(row["plan"] == plan.hex() and same(row["epoch"], epoch) and row["raw"] == raw.hex(),
              "guest sample mismatch")
        # Expected order is independent of the recorded status and accepted mask.
        events = [(0, 0, 0)] + [(f, epoch, 1) for f in (1, 2, 4) if f != target]
        events += {
            0: [(target, epoch, 1)],
            1: [],
            2: [(target, epoch-2, 2)],
            3: [(target, epoch-2, 2), (target, epoch, 1)],
            4: [(target, epoch, 1), (target, epoch-2, 2)],
            5: [(target, epoch, 1), (target, epoch, 3)],
        }[phase]
        events.append((8, 0, 8))
        if phase == 1:
            events.append((target, epoch, 4))
        state = bytearray(4)
        mask = closed = 0
        check(len(events) == len(row["messages"]), "delivery count")
        for (op, tag, status), (request, response, stamp) in zip(events, row["messages"]):
            seq += 1
            check(type(stamp) is int and stamp > last_time, "clock order")
            last_time = stamp
            value = payload(history[tag], op) if tag else bytes(2)
            if status == 3:
                value = bytes([value[0] ^ 1, value[1]])
            check(request == (bytes([op, tag]) + value).hex(), "wrong source observation")
            if status == 1:
                mask |= op
                state[FIELDS[op]] = raw[FIELDS[op]]
            if status == 8:
                closed = 1
                stream.extend((epoch, raw[4], mask))
                check(response == row["committed"], "commit mismatch")
            expected = bytes([seq, status, 1, epoch, mask]) + bytes(state) + bytes([closed])
            check(response == expected.hex(), "unexpected guest state")
        check(mask == (7 ^ target if phase in (1, 2) else 7), "exposure")
    check(port == bytes(stream), "boot, epoch, output or mask mismatch")
    return seq


def audit(out, seed, run, attempt, checkout):
    doc = load(out / "summary.json")
    check(doc["schema"] == "cre.epochs/v1" and doc["run"] == run and doc["attempt"] == attempt
          and doc["checkout"] == checkout and same(doc["seed"], seed)
          and doc["rom"] == digest(out / "stream.bin") == ROM
          and doc["workspace_connection"] == "NOT_CONNECTED"
          and doc["authorization"] == "NOT_ESTABLISHED", "identity")
    check_host(out, doc["binary"])
    seq = verify_stream(load(out / "epochs.json"), data(out / "port.bin"), seed)
    print("PASS one boot, 18 epochs,", seq, "commands, 9 stale, 3 duplicate, 3 closed refusals")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--seed", type=int, choices=(1, 2), required=True)
    parser.add_argument("--probe", type=Path)
    parser.add_argument("--audit", nargs=3)
    args = parser.parse_args()
    out = args.out.resolve()
    if args.audit:
        audit(out, args.seed, *args.audit)
        return
    probe = args.probe.resolve(strict=True)
    binary = Path(shutil.which("qemu-system-x86_64")).resolve(strict=True)
    with tempfile.TemporaryDirectory() as tmp:
        rom = Path(tmp) / "stream.bin"
        obj = Path(tmp) / "stream.o"
        subprocess.run(["as", "--32", "-o", str(obj), str(HERE / "stream.S")], check=True)
        subprocess.run(["ld", "-m", "elf_i386", "-Ttext=0", "--oformat", "binary",
                        "-o", str(rom), str(obj)], check=True)
        check(digest(rom) == ROM, "ROM drift")
        guest(binary, rom, args.seed, out, probe)
        shutil.copyfile(rom, out / "stream.bin")
    record(out / "summary.json", dict(schema="cre.epochs/v1", checkout=os.environ["GITHUB_SHA"],
           run=os.environ["GITHUB_RUN_ID"], attempt=os.environ["GITHUB_RUN_ATTEMPT"],
           seed=args.seed, rom=ROM, binary=digest(binary), probe=digest(probe),
           authorization="NOT_ESTABLISHED", workspace_connection="NOT_CONNECTED"))


if __name__ == "__main__":
    main()
