# SPDX-License-Identifier: MIT
"""Independent full-pixel oracle for the original fixture's known geometry."""
import hashlib
import json
from pathlib import Path
import sys
def check(ok, message):
    if not ok:
        raise ValueError(message)
def expected():
    # Pixel centers (x+.5,y+.5) inside the square with viewport corners (8,8),(24,24).
    return bytes(c for y in range(32) for x in range(32)
                 for c in ((255,0,0,255) if 8<=x<24 and 8<=y<24 else (0,0,255,255)))
def same(data):
    check(len(data)==4096 and data==expected(),"full pixel oracle mismatch")
def validate(path):
    rec=json.loads((path/"receipt.json").read_text())
    batch=rec["batch"]
    check(batch in ("A","C"),"unexpected batch")
    cases=["normal"]*3 if batch=="A" else ["normal","invalid","early_exit","normal"]
    entries=rec["entries"]
    check([x["case"] for x in entries]==cases,"case coverage")
    digests=[]
    for i,entry in enumerate(entries):
        w=entry["worker"]
        if entry["case"]=="early_exit":
            check(entry["exit"]==23 and entry["image"] is None and not (path/f"{i:02d}.rgba").exists()
                  and w=={"phase":"context_active","ordinary_process_exit":23},"process exit evidence")
            continue
        check(entry["exit"]==0 and entry["image"]==f"{i:02d}.rgba","worker outcome")
        check(w["case"]==entry["case"] and w["cleanup"]=="context_surface_display_retired","cleanup outcome")
        check(all(isinstance(w[k],str) and w[k] for k in ("egl_version","renderer","vendor","gl_version")),"renderer identity")
        data=(path/entry["image"]).read_bytes()
        same(data)
        h=hashlib.sha256(data).hexdigest()
        check(h==w["rgba_sha256"],"reported hash mismatch")
        digests.append(h)
        if entry["case"]=="invalid":
            check(w["invalid_shader_rejected"] is True and w["invalid_enum_reported_and_cleared"] is True,"invalid-input control")
    check(len(set(digests))==1,"repeat mismatch")
    controls=[b"", expected()[:-1], bytes([0])+expected()[1:], expected()[:32]+b"\x00"+expected()[33:]]
    # Deliberately alter two distinct valid bytes as well as truncation.
    m=bytearray(expected());m[2]=0;controls[2]=bytes(m)
    m=bytearray(expected());m[3]=0;controls[3]=bytes(m)
    rejected=0
    for data in controls:
        try: same(data)
        except ValueError: rejected+=1
    check(rejected==len(controls),"oracle accepted mutated input")
    return {"batch":batch,"verdict":"PASS","verified_images":len(digests),
            "exact_rgba_sha256":digests[0],"verified_pixels_per_image":1024,
            "pixel_mutations_rejected":rejected,
            "scope":"software/host graphics only unless hardware evidence separately supplied"}
if __name__=="__main__":
    path=Path(sys.argv[1])
    result=validate(path)
    (path/"verification.json").write_text(json.dumps(result,indent=2,sort_keys=True)+"\n")
    print(json.dumps(result,sort_keys=True))
