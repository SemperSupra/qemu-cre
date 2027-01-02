# SPDX-License-Identifier: GPL-2.0-only
import subprocess
import sys
import socket
import tempfile

for soc, base in [(210, 0x70006000), (194, 0x3100000),
                  (234, 0x3100000), (264, 0xc4e0000)]:
    utc = soc == 264
    ops = []
    def add(cmd, offset, value=None, expect=None):
        line = f"{cmd} {base + offset:#x}"
        if value is not None:
            line += f" {value:#x}"
        ops.append((line, expect))

    if utc:
        add("writel", 32, 0x58)
        add("readl", 0, expect=0)
        add("writel", 0, 1)
        add("readl", 256, expect=1)
    else:
        add("readl", 20, expect=0x60)
        add("writel", 12, 0x83)
        add("writel", 0, 0x58)
        add("readl", 0, expect=0x58)
        add("writel", 12, 3)
    for byte in b"CRE":
        add("writel", 32 if utc else 0, byte)
    with tempfile.TemporaryDirectory() as d, socket.socket(socket.AF_UNIX) as server:
        server.bind(d + "/bus")
        server.listen(1)
        server.settimeout(8)
        with subprocess.Popen([sys.argv[1], "-machine", f"cre-t{soc}",
                               "-accel", "qtest", "-display", "none", "-nodefaults",
                               "-qtest", "unix:" + d + "/bus", "-qtest-log", "/dev/null"],
                              stderr=subprocess.PIPE, text=True) as proc:
            try:
                conn, _ = server.accept()
                with conn:
                    conn.settimeout(3)
                    with conn.makefile("rb") as stream:
                        replies = []
                        for line, _ in ops:
                            conn.sendall((line + "\n").encode())
                            reply = stream.readline()
                            if not reply:
                                raise RuntimeError((soc, line, proc.poll()))
                            replies.append(reply.decode().strip())
            finally:
                proc.terminate()
                log = proc.communicate(timeout=5)[1]
                print(log)
    tx = [x for x in log.splitlines() if x.startswith("CRE_TX=")]
    if not replies or tx != ["CRE_TX=43", "CRE_TX=52", "CRE_TX=45"]:
        raise RuntimeError((soc, log))
    for (line, expected), reply in zip(ops, replies):
        words = reply.split()
        if words[0] != "OK" or (expected is not None and int(words[1], 0) != expected):
            raise RuntimeError((soc, line, reply))
    print(f"PASS T{soc} MMIO readback + TX + suppressed byte")
