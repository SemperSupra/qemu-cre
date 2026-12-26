#!/usr/bin/env python3
"""SYNTHETIC CI STUB for cre_census.py — not the real CRE census tool.

Stands in for ~/workspace/qemu-cre-tools/cre_census.py inside the
Craft CRE RDTE plugin-gate CI job only, so the Rung 0 MCP server can be
qualified end-to-end on a disposable runner without the private CRE
tooling or its GitHub data. Accepts exactly the argument surface the
server builds (--outdir, --stale-days, --skip-comments), writes a
clearly-marked synthetic census report under the output directory, and
exits 0. It reads nothing external and contacts no API.
"""
import argparse
import json
import os
from datetime import datetime, timezone


def main():
    ap = argparse.ArgumentParser(description="SYNTHETIC stub of cre_census.py")
    ap.add_argument("--outdir", required=True)
    ap.add_argument("--stale-days", type=int, default=5)
    ap.add_argument("--skip-comments", action="store_true")
    args = ap.parse_args()

    os.makedirs(args.outdir, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    record = {
        "tool": "cre_census.py (SYNTHETIC CI STUB)",
        "synthetic": True,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "stale_days": args.stale_days,
        "skip_comments": args.skip_comments,
        "repos": [],
        "note": "No real census ran. This stub exists so the MCP server "
                "wrapping can be qualified in CI; the real cre_census.py "
                "stays in the private CRE tools directory.",
    }
    with open(os.path.join(args.outdir, f"census-{stamp}.json"), "w") as f:
        json.dump(record, f, indent=2)
    with open(os.path.join(args.outdir, f"census-{stamp}.md"), "w") as f:
        f.write("# CRE census (SYNTHETIC CI STUB)\n\n"
                "No real census ran; see census JSON for details.\n")
    print(f"synthetic census written to {args.outdir} "
          f"(stale_days={args.stale_days}, skip_comments={args.skip_comments})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
