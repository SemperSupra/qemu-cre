"""Synthetic external counter double and real QEMU interruption panels."""
from contextlib import closing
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


def matrix():
    results = []
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "external.db"
        with closing(sqlite3.connect(path)) as db:
            db.execute("CREATE TABLE anchor(high INTEGER)")
        stores = (local.ledger, local.journal)
        for left, right, mode in itertools.product((0, 1), (0, 1), ("current", "absent", "stale")):
            for p in stores:
                p.unlink(missing_ok=True)
            setup()
            with closing(sqlite3.connect(path, isolation_level=None)) as a:
                a.execute("DELETE FROM anchor")
                a.execute("INSERT INTO anchor VALUES(0)")
                check(grant(path, "current") == 1, "one")
                old = [p.read_bytes() for p in stores]
                check(grant(path, "current") == 2, "two")
                local.advance("bind", 2, ["fixture"])
                local.advance("activate", 2, ["fixture"])
                current = [p.read_bytes() for p in stores]
                for i, present in enumerate((left, right)):
                    if not present:
                        stores[i].write_bytes(old[i])
                outcome = grant(path, mode)
                expected = mode if mode != "current" else (3 if left and right else "history")
                check(outcome == expected, "rollback")
                high = a.execute("SELECT high FROM anchor").fetchone()[0]
                check(high == (3 if outcome == 3 else 2), "unexpected issuance")
                if outcome != 3:
                    for p, data in zip(stores, current):
                        p.write_bytes(data)
                    check(grant(path, "current") == 3, "recovery")
                results.append([left, right, mode, outcome, high, 3])
    return results


class Interrupted(Exception):
    pass


def interrupt():
    setup()
    results = []
    for sid, point in enumerate(("before", "after", "unacked", "control"), 1):
        dest = root / str(sid)
        local.advance("reserve", sid)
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
        check(port in (b"", bytes([176])) if sid <= 2 else port == bytes.fromhex("b000017c"), "effect")
        # Retire even a merely bound reservation after observed exit.
        with closing(local.open_existing(local.journal)) as db:
            state = db.execute("SELECT state FROM sessions WHERE id=?", (sid,)).fetchone()[0]
            check(state == ("bound" if sid == 1 else "active"), "state")
            final = "quarantined" if sid == 3 else "retired"
            db.execute("UPDATE sessions SET state=? WHERE id=?", (final, sid))
        check(local.attempt("activate", sid, context["peer"]) == "spent", "retry")
        results.append([sid, point, events, port.hex(), final, launcher.digest(rom)])
    return results


root.mkdir()
rows = matrix() if sys.argv[1] == "matrix" else interrupt()
launcher.record(root / "results.json", rows)
print("PASS", json.dumps(rows))
