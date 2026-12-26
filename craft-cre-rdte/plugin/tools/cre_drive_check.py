#!/usr/bin/env python3
"""SYNTHETIC CI STUB for cre_drive_check.py — not the real CRE tool.

Stands in for ~/workspace/qemu-cre-tools/cre_drive_check.py inside the
Craft CRE RDTE plugin-gate CI job only. Accepts exactly the argument
surface the server builds (--outdir, optional --skip-drive), writes a
clearly-marked synthetic reconciliation record under the output
directory, and exits 0. It never contacts Google Drive, with or
without --skip-drive.
"""
import argparse
import json
import os
from datetime import datetime, timezone


def main():
    ap = argparse.ArgumentParser(
        description="SYNTHETIC stub of cre_drive_check.py")
    ap.add_argument("--outdir", required=True)
    ap.add_argument("--skip-drive", action="store_true")
    args = ap.parse_args()

    os.makedirs(args.outdir, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    record = {
        "tool": "cre_drive_check.py (SYNTHETIC CI STUB)",
        "synthetic": True,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "skip_drive": args.skip_drive,
        "drive_half": "NOT_RUN (stub never contacts Drive)",
        "note": "No real Drive reconciliation ran. This stub exists so "
                "the MCP server wrapping can be qualified in CI; the "
                "real cre_drive_check.py stays in the private CRE "
                "tools directory.",
    }
    with open(os.path.join(args.outdir, f"drive-check-{stamp}.json"),
              "w") as f:
        json.dump(record, f, indent=2)
    print(f"synthetic drive check written to {args.outdir} "
          f"(skip_drive={args.skip_drive})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
