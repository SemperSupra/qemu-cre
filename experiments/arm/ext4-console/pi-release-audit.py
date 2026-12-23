import hashlib, json, re, sys, zipfile
from pathlib import Path
DIGESTS = ["df4d8deee2601e819db5094407b31576822d294c6453cd3d9162077e6e7c00cf","0faf5017dca8781b788b72720747229a565c0c1935497e4478dd43e665f2322a"]
CASES = {"i2c": ["bcm2835-i2c0/read_write","bcm2835-i2c1/read_write","bcm2835-i2c2/read_write"], "dma":["dma/test_interrupts"], "ic":["bcm2835-ic/fiq-select-out-of-range","bcm2835-ic/fiq-select-valid"], "genet":["bcm2838-genet/rx-ring-full","bcm2838-genet/tx-index-wrap"]}
def require(v, msg):
    if not v: raise ValueError(msg)
def tap_check(tap, suite):
    rows = [line.split(maxsplit=2) for line in tap.splitlines() if line.startswith("ok ")]
    require(len(rows)==len(CASES[suite]), "case count")
    for i, (row, suffix) in enumerate(zip(rows, CASES[suite]), 1):
        require(row[1]==str(i) and row[2].endswith("/"+suffix) and "#" not in row[2],"case identity")
    require("1.."+str(len(rows)) in tap.splitlines() and not any(x.startswith(("not ok","Bail out")) for x in tap.splitlines()),"plan or failure")
    require(("raspi4b" if suite=="genet" else "raspi3b") in tap and "-accel qtest" in tap,"board")
def inspect(path, digest):
    require(hashlib.sha256(path.read_bytes()).hexdigest()==digest,"provider digest")
    with zipfile.ZipFile(path) as a:
        require(a.testzip() is None and len(a.namelist())==len(set(a.namelist())),"archive")
        def get(k): return a.read(k).decode()
        require(get("common/source.txt").strip()=="8ec419f4d351aa0f2d69bf5ec7626234bf7b80da","exact producer")
        require(get("common/exit-code.txt").strip()=="0","exit")
        count=0; negative=0; cases={}
        for suite in CASES:
            cases[suite]=0
            for i in [1,2]:
                t=get(f"{suite}/tap-{i}.txt"); tap_check(t,suite)
                require(get(f"{suite}/rc-{i}.txt").strip()=="0" and not get(f"{suite}/stderr-{i}.txt"),"suite exit")
                for bad in [t.replace("ok 1 ","not ok 1 ",1),t.replace("ok 1 ","ok 9 ",1)]:
                    try: tap_check(bad,suite)
                    except ValueError: negative+=1
                    else: raise ValueError("mutated TAP accepted")
                before=get(f"{suite}/binary-before-{i}.txt"); after=get(f"{suite}/binary-after-{i}.txt")
                require(before==after and len(before.splitlines())==5 and all(x.endswith(": OK") for x in before.splitlines()),"binary receipt")
                count+=len(CASES[suite]);cases[suite]+=len(CASES[suite])
        q=[json.loads(line) for line in get("lifecycle/qmp-host.jsonl").splitlines()]
        require(all(x["ns"]<y["ns"] for x,y in zip(q,q[1:])),"time ordering")
        ids={x["rx"].get("id"):x["rx"] for x in q if "rx" in x and "id" in x["rx"]}
        require(ids[2]["return"]["running"] is False and len(ids[3]["return"])==4 and ids[4]["error"]["class"]=="CommandNotFound" and ids[5]["return"]=={},"QMP receipts")
        first=q[0]["host_start"]; before=next(x["host_before_quit"] for x in q if "host_before_quit" in x); end=next(x["host_retired"] for x in q if "host_retired" in x)
        require(first["pid"]==before["pid"]==end["pid"] and first["start_ticks"]==before["start_ticks"] and end["exit"]==0 and end["observed_start_ticks"] is None,"process identity")
        return {"sha256":digest,"cases":cases,"total":count,"negative_refusals":negative,"retirement":True,"binary_sha256":get("common/binaries.sha256").split()[0]}
if len(sys.argv)!=3: raise ValueError("two originals")
print(json.dumps({"blocks":[inspect(Path(p),d) for p,d in zip(sys.argv[1:],DIGESTS)],"scope":"public archived evidence; not private PR review or release acceptance"},indent=2))
