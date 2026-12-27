#!/usr/bin/env python3
"""Original bounded model corrections against exact public QEMU 11.2.0-rc2 blobs."""
import argparse,subprocess
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument("source");p.add_argument("cell");a=p.parse_args()
root=Path(a.source)
def need(x,m):
    if not x: raise SystemExit(m)
def replace_once(s,old,new):
    need(s.count(old)==1,"source anchor not unique");return s.replace(old,new,1)
if a.cell.startswith("timer"):
    rel="hw/timer/bcm2835_systmr.c"; expected="06a919b1f8b07c3175eef0625799019c176b741f"
else:
    rel="hw/display/virtio-gpu.c";expected="d248e50abcb60cd10ae4797b82e9bc66a1083141"
f=root/rel
need(subprocess.check_output(["git","hash-object",str(f)],text=True).strip()==expected,"unexpected source blob")
s=f.read_text()
if a.cell.startswith("timer"):
    old="    memset(&s->reg, 0, sizeof(s->reg));\n}"
    new="""    /* Reset is an epoch boundary: retire queued compares and their IRQs. */
    memset(&s->reg, 0, sizeof(s->reg));
    for (size_t i = 0; i < ARRAY_SIZE(s->tmr); i++) {
        timer_del(&s->tmr[i].timer);
        qemu_set_irq(s->tmr[i].irq, 0);
    }
}"""
    s=replace_once(s,old,new)
else:
    s=replace_once(s,"    uint32_t src_offset, dst_offset, stride;\n","    uint64_t src_offset, span;\n    size_t backing_size;\n    uint32_t dst_offset, stride;\n")
    old="""    img_data = pixman_image_get_data(res->image);

    if (t2d.r.x || t2d.r.width != pixman_image_get_width(res->image)) {"""
    new="""    img_data = pixman_image_get_data(res->image);

    /* A transfer is atomic with respect to backing coverage.  Check the
     * complete source span before copying any part of the destination. */
    if (!t2d.r.width || !t2d.r.height) {
        return;
    }
    backing_size = iov_size(res->iov, res->iov_cnt);
    if (t2d.r.x || t2d.r.width != pixman_image_get_width(res->image)) {
        span = (uint64_t)(t2d.r.height - 1) * stride +
               (uint64_t)t2d.r.width * bpp;
    } else {
        span = (uint64_t)stride * t2d.r.height;
    }
    if (t2d.offset > backing_size || span > backing_size - t2d.offset) {
        cmd->error = VIRTIO_GPU_RESP_ERR_INVALID_PARAMETER;
        return;
    }

    if (t2d.r.x || t2d.r.width != pixman_image_get_width(res->image)) {"""
    s=replace_once(s,old,new)
    s=replace_once(s,"src_offset = t2d.offset + stride * h;","src_offset = t2d.offset + (uint64_t)stride * h;")
f.write_text(s)
print(rel)
