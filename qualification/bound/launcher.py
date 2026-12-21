"""Bound variant of epochs.guest at 3c4eabb1517eb7edbd2405b75259ee99ccc31b58."""
import json
import os
from pathlib import Path
import select
import socket
import struct
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "epochs"))
from epochs import prepare_output, SIZE, await_condition, check, digest, record


def guest(binary, rom, seed, dest, probe, gate, drive):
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
                    bound = gate("bind", before, process, qmp)
                    active = False
                    if bound:
                        request("cont")
                        active = gate("activate", before, process, qmp)
                        if active:
                            drive(ram.fileno(), process, seed, dest)
                        request("stop")
                    final = "paused" if bound else "prelaunch"
                    check(request("query-status")["status"] == final, "unexpected final status")
                    if not active:
                        check(read(0x610, 7) == bytes(7) and read(0x510, 2) == bytes(2), "command sent")
                output = port.read_bytes()
                (dest / "port.bin").write_bytes(output)
            if not active:
                check(output in (b"", bytes([176])), "unexpected sample")
            record(dest / "control.json", trace)
            after = observe("after")
            for name in ("peer_pid", "socket_inode", "process_start_ticks", "boot_id",
                         "process_executable_sha256"):
                check(before[name] == after[name], "process drift")
            check(before["qmp"]["status"] == "prelaunch" and after["qmp"]["status"] == final,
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
