"""Disposable two-store fixture. Journal must survive allocator-only rollback."""
from contextlib import closing
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import launcher
sys.path.insert(0, str(HERE.parent / "persistent"))
import run as legacy

check = launcher.check
root = Path("out").resolve()
ledger = root / "leases.db"
journal = root / "witness.db"
keys = ("boot_id", "peer_pid", "process_start_ticks", "process_executable_sha256", "socket_inode")


class Refusal(Exception):
    pass


def require(test, reason):
    if not test:
        raise Refusal(reason)


def open_existing(path):
    return sqlite3.connect(path.as_uri() + "?mode=rw", uri=True, isolation_level=None)


def advance(step, sid, peer=None):
    # All cooperating writers take the journal lock first. A committed witness
    # without its matching lease is a stop condition on the next invocation.
    with closing(open_existing(journal)) as w, closing(open_existing(ledger)) as db:
        for con in (w, db):
            con.execute("PRAGMA synchronous=FULL")
            con.execute("BEGIN IMMEDIATE")
        ids = db.execute("SELECT id FROM leases ORDER BY id").fetchall()
        issued = w.execute("SELECT id FROM sessions ORDER BY id").fetchall()
        require(ids == issued == [(i,) for i in range(1, len(issued)+1)], "history")
        if step == "reserve":
            require(sid == len(ids)+1 and sid <= 255, "allocation")
            w.execute("INSERT INTO sessions VALUES (?, 'reserved', NULL)", (sid,))
            w.commit()
            db.execute("INSERT INTO leases VALUES (?)", (sid,))
            db.commit()
            return
        require(sid == len(ids), "superseded")
        state, identity = w.execute("SELECT state, peer FROM sessions WHERE id=?", (sid,)).fetchone()
        encoded = json.dumps(peer, separators=(",", ":"))
        if step == "bind":
            require(state == "reserved", "spent")
            require(not w.execute("SELECT 1 FROM sessions WHERE peer=?", (encoded,)).fetchone(), "reused")
            target = "bound"
        else:
            require(step == "activate" and state == "bound", "spent")
            require(identity == encoded, "peer")
            target = "active"
        w.execute("UPDATE sessions SET state=?,peer=? WHERE id=?", (target, encoded, sid))
        w.commit()


def attempt(step, sid, peer=None):
    try:
        advance(step, sid, peer)
    except Refusal as exc:
        return str(exc)
    except sqlite3.Error:
        return "storage"
    return "ok"


def main(mode, probe):
    root.mkdir()
    with closing(sqlite3.connect(ledger)) as db:
        db.execute("CREATE TABLE leases(id INTEGER PRIMARY KEY)")
    with closing(sqlite3.connect(journal)) as db:
        db.execute("CREATE TABLE sessions(id INTEGER PRIMARY KEY,state TEXT,peer TEXT UNIQUE)")
    obj = root / "guest.o"
    rom = root / "guest.bin"
    subprocess.run(["as", "--32", "-o", obj, HERE.parent / "persistent/guest.S"], check=True)
    subprocess.run(["ld", "-m", "elf_i386", "-Ttext=0", "--oformat", "binary", "-o", rom, obj], check=True)
    check(launcher.digest(rom) == "ff81e7e00ec48bd21a81c93247c7cc6378956901eb3557db6fffe95cad5a1d63", "ROM")
    os.environ["OLD"] = "0"
    for sid in (1, 2, 3):
        snapshot = ledger.read_bytes()
        advance("reserve", sid)
        current = ledger.read_bytes()
        dest = root / str(sid)
        events = []

        def gate(step, before, child, qmp):
            identity = [before[k] for k in keys]
            proc = Path("/proc") / str(child.pid)
            actual = [Path("/proc/sys/kernel/random/boot_id").read_text().strip(), child.pid,
                      (proc / "stat").read_text().rsplit(")", 1)[1].split()[19],
                      launcher.digest(proc / "exe"), qmp.stat().st_ino]
            check(before["identity_bound"] is True and before["qmp"]["status"] == "prelaunch"
                  and identity == actual and child.poll() is None, "live peer")
            if sid == 2 and mode == "rollback" and step == "activate":
                ledger.write_bytes(snapshot)
            claimed = identity
            if sid == 2 and mode == "binding" and step == "bind":
                # Present the previous peer as the claimed target for this reservation.
                prior = json.loads((root / "1/before.json").read_text())
                claimed = [prior[k] for k in keys]
            result = "wrong-target" if claimed != actual else attempt(step, sid, actual)
            if step == "bind" and result == "ok":
                for i in range(len(actual)):
                    wrong = actual.copy()
                    wrong[i] = None
                    check(attempt("activate", sid, wrong) == "peer", "mismatched activation")
            events.append([time.monotonic_ns(), step, sid, actual, result])
            print("GATE", sid, step, result, flush=True)
            return result == "ok"

        launcher.guest(Path(shutil.which("qemu-system-x86_64")).resolve(), rom,
                       sid, dest, Path(probe).resolve(), gate, legacy.drive)
        launcher.record(dest / "gates.json", events)
        if sid == 2:
            expected = ["ok", "history"] if mode == "rollback" else ["wrong-target"]
            check([e[-1] for e in events] == expected and not (dest / "frames.txt").exists(), "denial")
            if mode == "rollback":
                check(attempt("reserve", 3) == "history", "rolled back")
                ledger.unlink()
                check(attempt("reserve", 3) == "storage" and not ledger.exists(), "missing")
                ledger.write_bytes(current[:64])
                check(attempt("reserve", 3) == "storage", "truncated")
                ledger.write_bytes(current)
                with closing(open_existing(ledger)) as db:
                    db.execute("DELETE FROM leases WHERE id=1")
                check(attempt("reserve", 3) == "history", "hole")
                ledger.write_bytes(current)
            continue
        check([e[-1] for e in events] == ["ok", "ok"], "gate")
        check((dest / "port.bin").read_bytes() == (dest / "expected.bin").read_bytes(), "port")
        check(attempt("activate", sid, events[-1][3]) == "spent", "single use")
        os.environ["OLD"] = str(sid)
    check(attempt("activate", 2, events[-1][3]) == "superseded", "late")
    print("PASS", mode, "recovery=3")


if __name__ == "__main__":
    main(*sys.argv[1:])
