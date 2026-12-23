# SPDX-License-Identifier: MIT
"""Relate the synthetic direct reads to guest requests and QEMU SD blocks.
This narrow control requires a single successful request per requested length.
"""
import json
from pathlib import Path
import re
import sys
import zlib
import hashlib

READS = ((1024,64),(4096,200),(8192,256))


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def payload(lba, count):
    return b"".join(hashlib.sha256(i.to_bytes(4,"little")+j.to_bytes(4,"little")).digest()
                    for i in range(lba,lba+count) for j in range(16))


def join(uart, log, high):
    character = 1 if high else 512
    where = b"new high speed SDHC card" if high else b"new high speed SD card"
    check(b"mmc0: " + where in uart and uart.count(b"SDHOST mmcblk0 trace=1") == 1, "card class or trace")
    check(uart.endswith(b"CRE_SD END READ\r\n") or uart.endswith(b"CRE_SD END READ\n"), "end")
    fields = uart.decode("ascii","replace").split("SDHOST mmcblk0 trace=1")[1].strip().splitlines()
    check(len(fields) == 19, "report length")
    model = []
    for line in log.decode().splitlines():
        if line.startswith("sdbus_command"):
            m = re.fullmatch(r"sdbus_command @sd-bus CMD(\d+) arg (0x[0-9a-fA-F]+)", line)
            check(m, "bad command")
            model.append([int(m[1]), int(m[2],16), []])
        if line.startswith("sdcard_read_block"):
            m = re.fullmatch(r"sdcard_read_block addr (0x[0-9a-fA-F]+) size (0x[0-9a-fA-F]+)", line)
            check(m and model and model[-1][0] in (17,18), "bad block")
            model[-1][2].append((int(m[1],16),int(m[2],16)))
    records = []
    for i, (lba,n) in enumerate(READS):
        a,b,s,d,c,r = fields[i*6:i*6+6]
        check(a == f"BEGIN {lba} {n}" and b.startswith("BEFORE ") and c.startswith("AFTER "), "read markers")
        check([int(y)-int(x) for x,y in zip(b.split()[1:],c.split()[1:])] == [1,n], "sector counters")
        data = payload(lba,n)
        crc = "%08x" % zlib.crc32(data)
        check(r == f"READ {len(data)} {crc}", "buffer crc")
        def parse(line, op, kind):
            m = re.match(r"TRACE mmc_request_"+op+r": mmc0: "+kind+r" struct mmc_request\[([a-f0-9]+)\]: ",line)
            check(m, "request object")
            raw = re.findall(r"\b(\w+)=(-?0x[0-9a-f]+|-?\d+)\b", line)
            check(len(raw)==len(dict(raw)), "duplicate field")
            values = {k:int(v,16 if "0x" in v else 10) for k,v in raw}
            check(values["cmd_opcode"] == 18 and values["stop_opcode"] == 12, "guest commands")
            return (m[1], values["tag"]), values
        k, req = parse(s,"start","start")
        kk, done = parse(d,"done","end")
        arg = lba*character
        check(k == kk and [req[key] for key in ("blk_addr","cmd_arg","stop_arg","blocks","block_size")]
              == [lba,arg,0,n,512], "start pairing")
        check(done["bytes_xfered"] == len(data) and all(done[x] == 0 for x in
              ("cmd_err","data_err","stop_err","sbc_err")), "completion")
        hits = [j for j, (opcode,x,_) in enumerate(model) if (opcode,x)==(18,arg)]
        check(len(hits) == 1 and hits[0] == len(model)-6+2*i, "ambiguous model read")
        j = hits[0]
        check(model[j+1] == [12,0,[]] and model[j][2] == [(512*x,512) for x in range(lba,lba+n)], "model span")
        records.append(dict(lba=lba, cmd18_arg=arg, blocks=n, bytes_xfered=len(data), crc32=crc,
                            tag=k[1], model_ordinal=j+1, model_blocks=len(model[j][2])))
    return dict(address_unit="sector" if high else "byte", requests=records)


def main(root):
    pins = json.loads((root/"inputs.json").read_text())
    size = pins.get("card_bytes", 8<<20)
    check(size in (8<<20,4<<30), "card size")
    result = {}
    for case in ("first","second"):
        uart = (root/case/"uart0").read_bytes()
        log = (root/case/"stderr").read_bytes()
        result[case] = join(uart,log,size == 4<<30)
        for u,l,h in ((uart,log,size != 4<<30),
                      (uart.replace(b"bytes_xfered=102400", b"bytes_xfered=0"),log,size == 4<<30),
                      (uart.replace(b"cdc7cb06",b"ffffffff"),log,size == 4<<30),
                      (uart,log.replace(b"addr 0x200000 ",b"addr 0x200200 "),size == 4<<30),
                      (uart,log.replace(b"CMD12 arg",b"CMD11 arg"),size == 4<<30)):
            try:
                join(u,l,h)
            except ValueError:
                continue
            raise ValueError("altered trace admitted")
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
