"""Synthetic external counter double and real QEMU interruption panels."""
from contextlib import closing
import ctypes
import signal
import itertools
import json
import os
from pathlib import Path
import select
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import uuid

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "bound"))
import check as local
import launcher

check = launcher.check
root = local.root


def setup():
    with closing(sqlite3.connect(local.ledger)) as db:
        db.execute("CREATE TABLE leases(id INTEGER PRIMARY KEY)")
    with closing(sqlite3.connect(local.journal)) as db:
        db.execute("CREATE TABLE sessions(id INTEGER PRIMARY KEY,state TEXT,peer TEXT UNIQUE)")


def grant(path, mode):
    # The separate SQLite authority is outside the two restored files.
    # A cached reply cannot answer the new request. No fallback on timeout.
    nonce = uuid.uuid4().hex
    if mode == "absent":
        return "absent"
    with closing(local.open_existing(path)) as authority:
        authority.execute("BEGIN IMMEDIATE")
        high, = authority.execute("SELECT high FROM anchor").fetchone()
        reply = ("previous", 1) if mode == "stale" else (nonce, high)
        if reply[0] != nonce:
            return "stale"
        with closing(local.open_existing(local.ledger)) as a, closing(local.open_existing(local.journal)) as b:
            expected = [(i,) for i in range(1, high + 1)]
            for con, table in ((a, "leases"), (b, "sessions")):
                if con.execute("SELECT id FROM " + table + " ORDER BY id").fetchall() != expected:
                    return "history"
        if high >= 255:
            return "limit"
        changed = authority.execute("UPDATE anchor SET high=high+1 WHERE high=?", (high,))
        check(changed.rowcount == 1, "conditional claim")
        authority.commit()
    # A local failure after consumption strands an ID. Never decrement the anchor.
    local.advance("reserve", high + 1)
    return high + 1



class Interrupted(Exception):
    pass


def launch(sid, point, dest, supervisor):
    source = (HERE.parent / "persistent/guest.S").read_text()
    if point == "unacked":
        check(source.count("ack:") == 1, "ack hook")
        source = source.replace("ack:", "ack:\n    hlt\n    jmp ack")
    (root / "fixture.S").write_text(source)
    rom = root / f"{sid}.bin"
    obj = root / "guest.o"
    subprocess.run(["as", "--32", "-o", obj, root / "fixture.S"], check=True)
    subprocess.run(["ld", "-m", "elf_i386", "-Ttext=0", "--oformat", "binary", "-o", rom, obj], check=True)
    events = []
    context = {}

    def stop(child):
        if supervisor:
            os.kill(os.getpid(), signal.SIGKILL)
        fd = os.pidfd_open(child.pid)
        try:
            child.kill()
            check(child.wait(timeout=6) == -9 and select.select([fd], [], [], 1)[0], "exit")
        finally:
            os.close(fd)
        events.append("exit")
        (dest / "port.bin").write_bytes(context["port"].read_bytes())
        raise Interrupted()

    def gate(step, before, child, qmp):
        identity = [before[k] for k in local.keys]
        proc = Path("/proc") / str(child.pid)
        actual = [Path("/proc/sys/kernel/random/boot_id").read_text().strip(), child.pid,
                  (proc / "stat").read_text().rsplit(")", 1)[1].split()[19],
                  launcher.digest(proc / "exe"), qmp.stat().st_ino]
        check(identity == actual and child.poll() is None, "peer")
        context.update(peer=identity, port=qmp.parent / "port")
        if supervisor and step == "activate":
            launcher.record(dest / "child.json", [child.pid, str(context["port"])])
        if step == "activate" and point == "before":
            stop(child)
        local.advance(step, sid, actual)
        events.append(step)
        if step == "activate" and point == "after":
            stop(child)
        return True

    def drive(fd, child, session, output):
        launcher.await_condition(lambda: os.pread(fd, 1, 0x512) == bytes([1]), child)
        check(os.pwrite(fd, bytes([sid]), 0x51b) == 1, "session install")
        check(os.pread(fd, 1, 0x51b) == bytes([sid]), "session readback")
        check(os.pwrite(fd, bytes([31, 7, 0, 0, 0, 0]), 0x600) == 6, "operands")
        check(os.pwrite(fd, bytes([0, 1, 0, 0, 0, sid]), 0x611) == 6, "payload")
        check(os.pwrite(fd, bytes([1]), 0x610) == 1, "START")
        events.append("start")
        launcher.await_condition(lambda: len(context["port"].read_bytes()) == 4, child)
        if point == "unacked":
            check(os.pread(fd, 1, 0x510) == bytes(1), "unexpected ack")
            stop(child)
        launcher.await_condition(lambda: os.pread(fd, 2, 0x510) == bytes([1, 0]), child)
        events.append("ack")

    try:
        launcher.guest(Path(shutil.which("qemu-system-x86_64")).resolve(), rom,
                       sid, dest, Path(sys.argv[2]).resolve(), gate, drive)
    except Interrupted:
        check(point != "control", "unexpected interruption")
    else:
        check(point == "control", "missed interruption")
        events.append("exit")
    port = (dest / "port.bin").read_bytes()
    check(port in (b"", bytes([176])) if point in ("before", "after") else port == bytes.fromhex("b000017c"), "effect")
    return events, port.hex()


def init(folder):
    folder.mkdir()
    local.ledger = folder / "leases.db"
    local.journal = folder / "witness.db"
    setup()
    anchor = folder / "anchor.db"
    with closing(sqlite3.connect(anchor, isolation_level=None)) as a:
        a.execute("CREATE TABLE anchor(high INTEGER)")
        a.execute("INSERT INTO anchor VALUES(0)")
    check(grant(anchor, "current") == 1, "initial")
    stores = [local.ledger, local.journal, anchor]
    old = [p.read_bytes() for p in stores]
    check(grant(anchor, "current") == 2, "second")
    local.advance("bind", 2, ["prior"])
    local.advance("activate", 2, ["prior"])
    return stores, old


def retire(sid, prior, final):
    with closing(local.open_existing(local.journal)) as db:
        state, peer = db.execute("SELECT state,peer FROM sessions WHERE id=?", (sid,)).fetchone()
        check(state == prior, "wrong state")
        db.execute("UPDATE sessions SET state=? WHERE id=?", (final, sid))
    check(local.attempt("activate", sid, json.loads(peer)) == "spent", "retry")


points = ("before", "after", "unacked", "control")


def combined():
    results = []
    launches = []
    qemu = Path(shutil.which("qemu-system-x86_64")).resolve()

    def audit(event, args):
        if event == "subprocess.Popen" and Path(args[0]).resolve() == qemu:
            launches.append(len(results))

    sys.addaudithook(audit)
    for left, right, mode, point in itertools.product((0,1), (0,1), ("current","absent","stale"), points):
        with tempfile.TemporaryDirectory() as tmp:
            count = len(launches)
            stores, old = init(Path(tmp) / "cell")
            for i, current in enumerate((left, right)):
                if not current:
                    stores[i].write_bytes(old[i])
            sid = grant(stores[2], mode)
            expected = mode if mode != "current" else (3 if left and right else "history")
            check(sid == expected, "admission")
            dest = root / (point if sid == 3 else f"denied-{len(results)}")
            evidence = None
            if sid == 3:
                events, port = launch(sid, point, dest, False)
                final = "quarantined" if point == "unacked" else "retired"
                retire(sid, "bound" if point == "before" else "active", final)
                evidence = [events, port, final]
                shutil.copyfile(local.journal, dest / "witness.db")
            else:
                check(not dest.exists(), "denial launched")
            check(len(launches) - count == int(sid == 3), "launch delta")
            results.append([left, right, mode, point, sid, evidence])
    launcher.record(root / "launches.json", launches)
    return results


def supervisor_loss():
    # The outer observer adopts and reaps only the fixture's own orphan.
    check(ctypes.CDLL(None).prctl(36, 1, 0, 0, 0) == 0, "subreaper")
    stores, _ = init(root / "state")
    results = []
    for sid, point in enumerate(points[:3], 3):
        check(grant(stores[2], "current") == sid, "grant")
        dest = root / point
        with tempfile.TemporaryDirectory() as tmp:
            pid = os.fork()
            if pid == 0:
                try:
                    tempfile.tempdir = tmp
                    launch(sid, point, dest, True)
                finally:
                    os._exit(99)
            _, status = os.waitpid(pid, 0)
            check(os.waitstatus_to_exitcode(status) == -9, "supervisor")
            child, path = json.loads((dest / "child.json").read_text())
            proc = Path("/proc") / str(child)
            before = json.loads((dest / "before.json").read_text())
            fd = os.pidfd_open(child)
            try:
                fields = (proc / "stat").read_text().rsplit(")", 1)[1].split()
                check(int(fields[1]) == os.getpid() and child == before["peer_pid"]
                      and fields[19] == before["process_start_ticks"]
                      and launcher.digest(proc / "exe") == before["process_executable_sha256"], "orphan")
                signal.pidfd_send_signal(fd, signal.SIGKILL)
                check(select.select([fd], [], [], 5)[0] and os.waitpid(child, 0)[1] == 9, "reap")
            finally:
                os.close(fd)
            data = Path(path).read_bytes()
            (dest / "port.bin").write_bytes(data)
            check(data == bytes.fromhex("b000017c") if point == "unacked" else data in (b"", bytes([176])), "port")
            # A fresh process reads only durable state. Uncertain active work is never retried.
            cmd = [sys.executable, "-I", "-B", __file__, "recover", str(sid)]
            first, second = [subprocess.check_output(cmd, text=True, timeout=10).strip() for _ in range(2)]
            check(first == ("retired" if point == "before" else "quarantined") and second == "noop", "recovery")
            results.append([sid, point, pid, child, data.hex(), first, second])
    check(grant(stores[2], "current") == 6, "next")
    events, port = launch(6, "control", root / "clean", False)
    retire(6, "active", "retired")
    return results + [[6, "clean", events, port]]


def recover(sid):
    local.journal = root / "state/witness.db"
    local.ledger = root / "state/leases.db"
    with closing(local.open_existing(local.journal)) as db:
        state, = db.execute("SELECT state FROM sessions WHERE id=?", (sid,)).fetchone()
    if state in ("quarantined", "retired"):
        print("noop")
        return
    check(state in ("active", "bound"), "recovery state")
    final = "quarantined" if state == "active" else "retired"
    retire(sid, state, final)
    print(final)


def service():
    # A restarted service can echo a new nonce while reading old state.
    with closing(local.open_existing(Path(sys.argv[2]))) as db:
        high, = db.execute("SELECT high FROM anchor").fetchone()
    print(json.dumps([sys.argv[3], high]))


def restoration():
    results = []
    with tempfile.TemporaryDirectory() as external:
        floor = Path(external) / "floor.db"
        for left, right, authority in itertools.product((0,1), repeat=3):
            with tempfile.TemporaryDirectory() as tmp:
                stores, old = init(Path(tmp) / "service")
                current = [p.read_bytes() for p in stores]
                # Independent fixture retains the consumed high water mark.
                with closing(sqlite3.connect(floor, isolation_level=None)) as witness:
                    witness.execute("CREATE TABLE IF NOT EXISTS floor(id INTEGER PRIMARY KEY)")
                    witness.execute("DELETE FROM floor")
                    witness.execute("INSERT INTO floor VALUES(2)")
                    for i, present in enumerate((left,right,authority)):
                        if not present:
                            stores[i].write_bytes(old[i])
                    nonce = uuid.uuid4().hex
                    echoed, high = json.loads(subprocess.check_output(
                        [sys.executable, "-I", "-B", __file__, "service", str(stores[2]), nonce], timeout=10))
                    check(echoed == nonce, "nonce")
                    retained, = witness.execute("SELECT id FROM floor").fetchone()
                    if high != retained:
                        result = "authority"
                    else:
                        histories = []
                        for p, table in zip(stores, ("leases", "sessions")):
                            with closing(local.open_existing(p)) as db:
                                histories.append(db.execute("SELECT id FROM " + table + " ORDER BY id").fetchall())
                        if histories != [[(1,), (2,)]] * 2:
                            result = "history"
                        else:
                            check(witness.execute("UPDATE floor SET id=3 WHERE id=2").rowcount == 1, "claim")
                            result = grant(stores[2], "current")
                    check(result == ("authority" if not authority else 3 if left and right else "history"), "restore")
                    if result != 3:
                        for path, data in zip(stores, current):
                            path.write_bytes(data)
                        check(witness.execute("UPDATE floor SET id=3 WHERE id=2").rowcount == 1, "repair")
                        check(grant(stores[2], "current") == 3, "repair grant")
                    results.append([left,right,authority,echoed,high,result,3])
        # Counterfactual without the floor. Disposable state only.
        stores, old = init(root / "negative")
        for path, data in zip(stores, old):
            path.write_bytes(data)
        check(grant(stores[2], "current") == 2, "missing negative")
    return results


mode = sys.argv[1]
if mode == "recover":
    recover(int(sys.argv[2]))
elif mode == "service":
    service()
else:
    root.mkdir()
    rows = {"combined": combined, "supervisor": supervisor_loss, "authority": restoration}[mode]()
    launcher.record(root / "results.json", rows)
    print("PASS", mode, len(rows), launcher.digest(root / "results.json"))
