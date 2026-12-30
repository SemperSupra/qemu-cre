# SPDX-License-Identifier: MIT
"""Two isolated no-media cold starts per profile, using only the supplied demo."""
import json
import os
from pathlib import Path
import selectors
import subprocess
import sys
import time

EMULATORS = {"raspi2b": "qemu-system-arm", "raspi3b": "qemu-system-aarch64"}


def capture(board, dest):
    cmd = [EMULATORS[board], "-machine", board, "-accel", "tcg", "-m", "1G",
           "-display", "none", "-nic", "none", "-monitor", "none", "-S",
           "-kernel", "../guest.bin", "-serial", "file:uart0", "-serial", "file:uart1",
           "-qmp", "stdio", "-d", "exec,nochain,in_asm",
           "-dfilter", "0x10000..0x100ff,0x80000..0x800ff", "-D", "tcg.log"]
    def observe(record, size):
        deadline = time.monotonic() + 5
        while size() < 2 and time.monotonic() < deadline:
            time.sleep(0.01)
        record("after_bytes", size())

    run_capture(cmd, dest, observe)


def run_capture(cmd, dest, observe, *, cpu_inventory=False, observe_pid=False, sensor_contrast=False):
    """Run a local fixed fixture and sample both sides of the running window."""
    dest.mkdir()
    (dest / "argv.json").write_text(json.dumps(cmd) + "\n")
    with (dest / "qmp.jsonl").open("x") as tape, (dest / "stderr").open("xb") as err, \
            selectors.DefaultSelector() as sel, subprocess.Popen(
                cmd, cwd=dest, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=err, bufsize=0) as proc:
        sel.register(proc.stdout, selectors.EVENT_READ)
        buf = b""

        def record(key, value):
            print(json.dumps({"ns": time.monotonic_ns(), key: value}), file=tape, flush=True)

        def receive():
            nonlocal buf
            while b"\n" not in buf:
                if not sel.select(5):
                    raise TimeoutError("QMP response")
                data = os.read(proc.stdout.fileno(), 65536)
                if not data:
                    raise EOFError("QMP disconnected")
                buf += data
            line, buf = buf.split(b"\n", 1)
            frame = json.loads(line)
            record("rx", frame)
            return frame

        def send(name, ident, args=None):
            req = {"execute": name, "id": ident}
            if args is not None:
                req["arguments"] = args
            record("tx", req)
            proc.stdin.write(json.dumps(req).encode() + b"\n")
            while True:
                reply = receive()
                if "event" in reply:
                    continue
                if reply.get("id") != ident or "return" not in reply:
                    raise ValueError(reply)
                return reply["return"]

        def size():
            return (dest / "uart0").stat().st_size

        try:
            if "QMP" not in receive():
                raise ValueError("greeting")
            send("qmp_capabilities", 1)
            send("query-status", 2)
            if cpu_inventory:
                send("query-cpus-fast", 6)
            if sensor_contrast:
                for bus, value in enumerate((12000, 23500, 34000)):
                    prop = dict(path=f"/machine/peripheral/temp{bus}", property="temperature")
                    send("qom-set", 10+2*bus, dict(prop, value=value))
                    if send("qom-get", 11+2*bus, prop) != value:
                        raise ValueError("TMP105 QOM readback")
            record("before_bytes", size())
            send("cont", 3)
            if observe_pid:
                observe(record, size, proc.pid)
            else:
                observe(record, size)
            send("query-status", 4)
            send("quit", 5)
            record("exit", proc.wait(timeout=5))
        finally:
            if proc.poll() is None:
                record("forced", True)
                proc.kill()
                proc.wait(timeout=5)


if __name__ == "__main__":
    for rep in ("first", "second"):
        capture(sys.argv[1], Path(rep))
