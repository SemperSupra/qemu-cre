"""Synthetic reuse fixture. The harness owns START and assigns the session byte."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "epochs"))
import epochs as host

variant, mode, probe = sys.argv[1:]
guard = variant == "session"
check = host.check
check(variant in ("session", "pair") and mode in ("wrap", "restart"), "matrix")
old = {}
peers = []


def drive(fd, child, phase, dest):
    seq = 0
    port = bytearray([176])
    host.await_condition(lambda: os.pread(fd, 1, 0x512) == b"\x01", child)

    def put(offset, data):
        check(os.pwrite(fd, data, offset) == len(data), "short write")

    def send(packet, status, tag, epoch, mask, value, closed):
        nonlocal seq
        seq += 1
        put(0x611, packet)
        put(0x610, bytes([seq]))
        host.await_condition(lambda: os.pread(fd, 1, 0x510) == bytes([seq]), child)
        reply = os.pread(fd, 12, 0x510)
        expected = bytes([seq, status, 1, tag & 255, mask, value, 7 if mask else 0,
                          0, 0, closed, tag >> 8, epoch if guard else 0])
        with (dest / "frames.txt").open("a") as log:
            print(packet.hex(), reply.hex(), expected.hex(), file=log)
        check(reply == expected, f"frame {seq}: {reply.hex()} vs {expected.hex()}")

    def sample(tag, epoch, x, replay=False):
        put(0x600, bytes([x, 7, 0, 0, 0, 0]))
        send(bytes(6), 0, tag, epoch, 0, 0, 0)
        raw = os.pread(fd, 5, 0x500)
        encoded = (x + 7) ^ 90
        check(raw == bytes([x, 7, x + 7, encoded, encoded]), "raw")
        port.extend([tag >> 8, tag & 255, encoded])
        load = bytes([1, tag & 255, *raw[:2], tag >> 8, epoch])
        finish = bytes([8, tag & 255, 0, 0, tag >> 8, epoch])
        if replay:
            stale, late = old[tag]
            send(stale, 5 if guard else 1, tag, epoch, int(not guard),
                 0 if guard else stale[2], 0)
            send(load, 1 if guard else 3, tag, epoch, 1, x if guard else stale[2], 0)
            send(late, 5 if guard else 8, tag, epoch, 1, x if guard else stale[2], int(not guard))
            send(finish, 8 if guard else 4, tag, epoch, 1, x if guard else stale[2], 1)
        else:
            send(load, 1, tag, epoch, 1, x, 0)
            send(finish, 8, tag, epoch, 1, x, 1)
            if epoch == 0:
                old[tag] = load, finish
        port.append(1)

    if phase != "second":
        sample(1, 0, 31)
        sample(2, 0, 32)
    if phase == "wrap":
        # Advance only the dormant counter. No claim of 65536 elapsed samples.
        put(0x513, bytes([254]))
        put(0x51a, bytes([255]))
        sample(65535, 0, 42)
        sample(0, 1, 43)
    if phase == "second" and guard:
        put(0x51b, bytes([1]))
    if phase != "first":
        sample(1, 1, 31, True)
        sample(2, 1, 88, True)
        sample(3, 1, 44)
    (dest / "expected.bin").write_bytes(port)


host.drive = drive
with tempfile.TemporaryDirectory() as tmp:
    rom = Path(tmp) / "rom"
    obj = Path(tmp) / "guest.o"
    source = HERE / "session.S" if guard else HERE.parent / "generations/stream.S"
    subprocess.run(["as", "--32", "-o", obj, source], check=True)
    subprocess.run(["ld", "-m", "elf_i386", "-Ttext=0", "--oformat", "binary",
                    "-o", rom, obj], check=True)
    check(host.digest(rom) == ("4a9884981222a87e08e292768070da9d4f833c03a0372addb506555e44a1b33d"
                              if guard else "08c5e9be52f6982f759d551b73f32760b1171d3ac586a6a869c802f02a2b650d"), "ROM")
    for phase in (["wrap"] if mode == "wrap" else ["first", "second"]):
        dest = Path("out") / phase
        host.guest(Path(shutil.which("qemu-system-x86_64")).resolve(), rom,
                   phase, dest, Path(probe).resolve())
        check((dest / "port.bin").read_bytes() == (dest / "expected.bin").read_bytes(), "port")
        life = json.loads((dest / "lifecycle.json").read_text())
        peer = life["pid"], life["start_ticks"]
        check(peer not in peers and life["pidfd_exit"], "process")
        peers.append(peer)
        print(phase, peer, (dest / "port.bin").read_bytes().hex())
        print((dest / "frames.txt").read_text())
    print("PASS", variant, mode, host.digest(rom), "recovery=1")
