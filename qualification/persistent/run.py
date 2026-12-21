"""One disposable, explicitly provisioned allocator per public synthetic panel."""
from pathlib import Path
import concurrent.futures
import json
import os
import shutil
import sqlite3
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "epochs"))
import epochs as host

check = host.check
root = Path("out").resolve()
db = root / "leases.db"
rom = root / "guest.bin"


def reserve(action):
    # Existing ledger only. Commit before revealing an ID or starting QEMU.
    con = sqlite3.connect(db.as_uri() + "?mode=rw", uri=True, isolation_level=None)
    con.execute("PRAGMA synchronous=FULL")
    con.execute("BEGIN IMMEDIATE")
    ids = [row[0] for row in con.execute("SELECT id FROM leases ORDER BY id")]
    check(ids == list(range(len(ids))) and ids, "invalid ledger")
    sid = len(ids)
    if sid > 255:
        con.close()
        sys.exit(66)
    con.execute("INSERT INTO leases VALUES (?)", (sid,))
    if action == "before":
        os._exit(71)
    con.commit()
    if action == "after":
        os._exit(72)
    con.close()
    return sid


def drive(fd, child, sid, dest):
    host.await_condition(lambda: os.pread(fd, 1, 0x512) == bytes([1]), child)
    seq = 0
    port = bytearray([176])

    def put(offset, data):
        check(os.pwrite(fd, bytes(data), offset) == len(data), "short write")

    def send(op, tag, session, status):
        nonlocal seq
        seq += 1
        packet = bytes([op, tag & 255, 31 if op else 0, 7 if op else 0, tag >> 8, session])
        before = os.pread(fd, 28, 0x500)
        put(0x611, packet)
        put(0x610, [seq])
        host.await_condition(lambda: os.pread(fd, 1, 0x510) == bytes([seq]), child)
        after = os.pread(fd, 28, 0x500)
        print("FRAME", sid, packet.hex(), after.hex(), flush=True)
        with (dest / "frames.txt").open("a") as log:
            print(packet.hex(), before.hex(), after.hex(), file=log)
        check(after[17] == status and after[18] == 1, "status or boot")
        if status in (2, 4, 5, 6):
            check(before[:16] + before[18:] == after[:16] + after[18:], "refusal mutated state")
        else:
            check((after[19], after[26], after[27]) == (tag & 255, tag >> 8, sid), "identity")
            check(after[25] == int(op == 8), "closure")
            if op == 0:
                port.extend([tag >> 8, tag & 255, 124])
                check(after[:5] == bytes([31, 7, 38, 124, 124]) and after[20] == 0, "start")
            else:
                check(after[20:23] == bytes([1, 31, 7]), "commit")
                if op == 8:
                    port.append(1)

    put(0x600, [31, 7, 0, 0, 0, 0])
    send(0, 1, 0, 5)
    put(0x51b, [sid])
    old = int(os.environ["OLD"])
    send(0, 1, old, 5)
    send(0, 2, sid, 2)
    send(0, 1, sid, 0)
    send(1, 1, sid, 1)
    send(0, 1, sid, 4)
    send(0, 2, sid, 4)
    send(8, 1, old, 5)
    send(8, 1, sid, 8)
    send(0, 1, sid, 2)
    send(0, 2, sid, 0)
    send(1, 2, sid, 1)
    send(8, 2, sid, 8)
    # Seed only while closed. Check high byte separately and retire at 65535.
    put(0x513, [254])
    put(0x51a, [255])
    send(0, 255, sid, 5)
    send(0, 65535, sid, 0)
    send(1, 65535, sid, 1)
    send(8, 65535, sid, 8)
    send(0, 0, sid, 6)
    send(0, 1, sid, 6)
    (dest / "expected.bin").write_bytes(port)


def worker(action, probe):
    sid = reserve(action)
    if action == "boot":
        dest = root / str(sid)
        host.drive = drive
        host.guest(Path(shutil.which("qemu-system-x86_64")).resolve(), rom, sid, dest, Path(probe))
        check((dest / "port.bin").read_bytes() == (dest / "expected.bin").read_bytes(), "port")
        peer = json.loads((dest / "before.json").read_text())
        life = json.loads((dest / "lifecycle.json").read_text())
        check(str(peer["peer_pid"]) == str(life["pid"]) and
              str(peer["process_start_ticks"]) == str(life["start_ticks"]) and
              peer["process_executable_sha256"] == life["executable"] and life["pidfd_exit"], "peer")
        print("BOUND", sid, life["pid"], life["start_ticks"], life["executable"])
    print(sid)


def panel(mode, probe):
    root.mkdir()
    with sqlite3.connect(db) as con:
        con.execute("CREATE TABLE leases(id INTEGER PRIMARY KEY CHECK(id BETWEEN 0 AND 255))")
        start = 1 if mode == "interrupt" else 252
        con.executemany("INSERT INTO leases VALUES (?)", [(i,) for i in range(start)])
    con.close()
    obj = root / "guest.o"
    subprocess.run(["as", "--32", "-o", obj, HERE / "guest.S"], check=True)
    subprocess.run(["ld", "-m", "elf_i386", "-Ttext=0", "--oformat", "binary", "-o", rom, obj], check=True)
    check(host.digest(rom) == "ff81e7e00ec48bd21a81c93247c7cc6378956901eb3557db6fffe95cad5a1d63", "ROM")

    def run(action, code=0, old=0):
        proc = subprocess.run([sys.executable, "-I", "-B", __file__, action, probe],
                              env=dict(os.environ, OLD=str(old)), stdout=subprocess.PIPE,
                              text=True, timeout=60)
        print(action, proc.returncode, proc.stdout, flush=True)
        check(proc.returncode == code, action)
        if not code:
            return int(proc.stdout.splitlines()[-1])
        check(not proc.stdout, "unexpected issuance")

    check(run("boot") == start, "initial")
    if mode == "interrupt":
        run("before", 71)
        run("after", 72)
        last = 3
    else:
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            check(sorted(pool.map(run, ["reserve", "reserve"])) == [253, 254], "race")
        last = 255
    check(run("boot", old=start) == last, "restart")
    if mode == "limit":
        run("boot", 66)
        run("reserve", 66)
    with sqlite3.connect(db) as con:
        check(con.execute("SELECT count(*) FROM leases").fetchone()[0] == last + 1, "ledger")
        check(con.execute("PRAGMA integrity_check").fetchone()[0] == "ok", "integrity")
    peers = [json.loads((root / str(i) / "lifecycle.json").read_text()) for i in (start, last)]
    check(len({(p["pid"], p["start_ticks"]) for p in peers}) == 2, "peer reuse")
    print("PASS", mode, start, last, host.digest(db))


if __name__ == "__main__":
    action, probe = sys.argv[1:]
    (panel if action in ("interrupt", "limit") else worker)(action, probe)
