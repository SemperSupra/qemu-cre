#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Standalone shape contract tests. No guest, native graphics or raw validation."""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch

SOURCE = Path(__file__).with_name("group.py").resolve()
def baseline(cell):
    r = dict(cell="no-cursor" if cell == "2d" else "virgl", result="PASS", guest_fixture_exit=0, hardware_qualified=False)
    if cell == "2d":
        r.update(guest_cmdline="quiet vt.global_cursor_default=0", frames=[
            dict(file=f"screen-{i}.ppm", width=1280, height=800, checked_pixels=1024000,
                 mismatch_pixels=0, mismatch_bbox=None, sha256="a"*64)
            for i in range(4)])
    else:
        r.update(actual_bytes=1024, expected_pixels=256, byte_exact=True)
    return r

def exercise(block, case):
    start = Path.cwd()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root/"evidence").mkdir()
        (root/"qualification").mkdir()
        os.chdir(root)
        try:
            with patch.object(sys, "argv", [str(SOURCE), str(block)]):
                spec = importlib.util.spec_from_file_location("candidate", SOURCE)
                m = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(m)
            m.census = lambda: {"scope": "synthetic"}
            m.qemu_sha = lambda: "a"*64
            m.identity = lambda _: {"qemu":"a"*64, "kernel":"b"*64, "initramfs":"c"*64}
            def child(argv, cwd, **kw):
                if argv[0]=="bash":
                    return subprocess.CompletedProcess(argv, 0)
                c = "2d" if argv[-1]=="no-cursor" else "virgl"
                r = baseline(c)
                if c=="2d":
                    if case=="null_frames": r["frames"]=[None]*4
                    if case=="string_frames": r["frames"]="xxxx"
                    if case=="short_frames": r["frames"].pop()
                    if case=="boolean_exit": r["guest_fixture_exit"]=False
                    if case=="nonzero_mismatch": r["frames"][0]["mismatch_pixels"]=1
                    if case=="boolean_mismatch": r["frames"][0]["mismatch_pixels"]=False
                    if case=="bad_digest": r["frames"][0]["sha256"]="!"*64
                    if case=="wrong_file": r["frames"][0]["file"]="screen-1.ppm"
                    if case=="wrong_pixel_count": r["frames"][0]["checked_pixels"]=1
                    if case=="hardware_flag": r["hardware_qualified"]=True
                    if case=="missing_cursor": r["guest_cmdline"]="quiet"
                if c=="virgl":
                    if case=="float_bytes": r["actual_bytes"]=1024.0
                    if case=="float_pixels": r["expected_pixels"]=256.0
                    if case=="false_byte_exact": r["byte_exact"]=False
                    if case=="numeric_byte_exact": r["byte_exact"]=1
                if not(case=="missing_result" and c=="2d"):
                    (cwd/"evidence"/"result.json").write_text(json.dumps(r))
                return subprocess.CompletedProcess(argv, 1 if case=="child_error" and c=="2d" else 0)
            with patch.object(m.subprocess, "run", child):
                m.main()
            return m.report["result"]
        finally:
            os.chdir(start)
cases = ("valid_shape", "null_frames","string_frames","short_frames","boolean_exit",
         "nonzero_mismatch","boolean_mismatch","bad_digest","wrong_file","wrong_pixel_count",
         "hardware_flag","missing_cursor","float_bytes","float_pixels","false_byte_exact",
         "numeric_byte_exact","missing_result","child_error")
rows=[]
for block in (1,2):
    for case in cases:
        got=exercise(block,case)
        expected="PASS_SCOPED" if case=="valid_shape" else "FAIL"
        if got!=expected: raise SystemExit(f"block {block} {case}: {got} != {expected}")
        rows.append(dict(block=block,case=case,result=got))
print(json.dumps(dict(scope="synthetic receipt shape only",cases=rows), sort_keys=True))

