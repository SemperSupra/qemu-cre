"""Separate Linux host observer for the public, guestless QEMU fixture."""
import hashlib
import json
import os
from pathlib import Path
import select
import socket
import stat
import subprocess
import sys
import time
from contextlib import contextmanager, ExitStack


@contextmanager
def observe(probe, root, out, pid, session):
    """Stop the producer at each barrier until the other process samples it."""
    if probe is None:
        yield lambda phase: None
        return
    parent, child = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
    with parent, child:
        parent.settimeout(30)
        command = [sys.executable, "-I", "-B", str(Path(__file__).resolve()),
                   str(child.fileno()), str(probe.resolve()), str(root), str(out), str(pid), session]
        with subprocess.Popen(command, pass_fds=(child.fileno(),),
                              stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL) as observer:
            child.close()

            def barrier(phase):
                message = phase.encode("ascii")
                parent.sendall(message)
                reply = parent.recv(512)
                if reply != message:
                    detail = reply.decode("ascii", "replace")
                    raise RuntimeError(f"observer did not confirm {phase}: {detail}")

            try:
                yield barrier
                if observer.wait(timeout=5) != 0:
                    raise RuntimeError("phase observer failed")
            finally:
                parent.close()
                if observer.poll() is None:
                    try:
                        observer.wait(timeout=2)
                    except subprocess.TimeoutExpired:
                        observer.kill()
                        observer.wait(timeout=5)


def file_id(st):
    if not stat.S_ISREG(st.st_mode):
        raise ValueError("host effect is not a regular file")
    return [st.st_dev, st.st_ino]


def hash_file(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def collect(sock, probe, root, out, pid, session):
    # The observer reads the process identity and original host file itself.
    proc = Path("/proc") / str(pid)
    target = root / "debugcon.bin"
    sock.settimeout(150)  # includes the producer's go run timeout
    with ExitStack() as stack:
        pidfd = os.pidfd_open(pid)
        stack.callback(os.close, pidfd)
        effect = os.open(target, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        stack.callback(os.close, effect)
        identity = file_id(os.fstat(effect))
        fields = (proc / "stat").read_text().rsplit(")", 1)[1].split()
        if int(fields[1]) != os.getppid():
            raise ValueError("unexpected QEMU parent")
        ticks = fields[19]
        executable = hash_file(proc / "exe")
        peer_command = [str(probe), "-socket", str(root / "qmp.sock"), "-pid", str(pid),
                        "-start-ticks", ticks, "-exe-sha256", executable, "-timeout", "8s"]
        evidence = {
            "schema": "cre.qemu.phase-observer/v1", "session": session,
            "observer_pid": os.getpid(), "producer_pid": os.getppid(),
            "target_pid": pid, "start_ticks": ticks, "executable_sha256": executable,
            "run_id": os.environ["GITHUB_RUN_ID"], "attempt": os.environ["GITHUB_RUN_ATTEMPT"],
            "checkout": os.environ["GITHUB_SHA"], "probe_sha256": hash_file(probe),
            "authorization": "NOT_ESTABLISHED", "workspace_connection": "NOT_CONNECTED",
            "samples": [],
        }

        def snapshot():
            return (file_id(target.lstat()), os.pread(effect, 4, 0),
                    bool(select.select([pidfd], [], [], 0)[0]))

        for phase, expected in (("pre", b""), ("wrong-port", b""),
                                ("post", b"CRE"), ("retired", b"CRE")):
            request = sock.recv(64)
            if request != phase.encode("ascii"):
                raise ValueError("missing or out-of-order observation request")
            sample = {"phase": phase,
                      "start_ns": time.monotonic_ns(), "utc_ns": time.time_ns()}
            initial = snapshot()
            if initial != (identity, expected, phase == "retired"):
                raise ValueError(f"unexpected file, bytes or process state at {phase}")
            if phase in ("pre", "post"):
                # Separate read-only QMP connection, outside the producer.
                raw = subprocess.run(peer_command, stdin=subprocess.DEVNULL,
                                     stdout=subprocess.PIPE, timeout=12, check=True).stdout
                if not 0 < len(raw) <= 65536:
                    raise ValueError("invalid observer peer record length")
                (out / f"observer-{phase}.json").write_bytes(raw)
                sample["peer_sha256"] = hashlib.sha256(raw).hexdigest()
            current, data, exited = snapshot()
            if (current, data, exited) != initial:
                raise ValueError(f"host state changed during {phase}")
            sample.update(file=current, data_hex=data.hex(), exited=exited,
                          end_ns=time.monotonic_ns())
            # Content identity includes the interval and phase even if both
            # observations returned identical bytes. This is not a signature.
            binding = {k: v for k, v in evidence.items() if k != "samples"}
            packed = json.dumps([binding, sample], sort_keys=True, separators=(",", ":"))
            sample["id"] = hashlib.sha256(packed.encode("ascii")).hexdigest()
            evidence["samples"].append(sample)
            if phase == "retired":
                with (out / "phase-witness.json").open("x", encoding="utf-8") as dest:
                    json.dump(evidence, dest, sort_keys=True, indent=2)
                    dest.write("\n")
            sock.sendall(request)


if __name__ == "__main__":
    fd, binary, root_dir, output, process, run_session = sys.argv[1:]
    with socket.socket(fileno=int(fd)) as channel:
        try:
            collect(channel, Path(binary), Path(root_dir), Path(output), int(process), run_session)
        except (ValueError, OSError, subprocess.SubprocessError, KeyError) as error:
            try:
                channel.sendall(f"refused: {error}".encode("ascii", "replace")[:500])
            except OSError:
                pass
            sys.exit(1)
