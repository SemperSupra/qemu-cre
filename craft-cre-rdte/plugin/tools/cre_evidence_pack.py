#!/usr/bin/env python3
"""SYNTHETIC CI STUB for cre_evidence_pack.py — not the real CRE tool.

Stands in for ~/workspace/qemu-cre-tools/cre_evidence_pack.py inside
the Craft CRE RDTE plugin-gate CI job only. Accepts exactly the
argument surface the server builds (--repo, --outdir, exactly one of
--pr / --run, optional --custody-repo / --no-custody), writes a
clearly-marked synthetic pack record under the output directory, and
exits 0. It contacts no API and reads no real repo data.
"""
import argparse
import json
import os
from datetime import datetime, timezone


def main():
    ap = argparse.ArgumentParser(
        description="SYNTHETIC stub of cre_evidence_pack.py")
    ap.add_argument("--repo", required=True)
    ap.add_argument("--outdir", required=True)
    ap.add_argument("--pr", type=int)
    ap.add_argument("--run", type=int)
    ap.add_argument("--custody-repo")
    ap.add_argument("--no-custody", action="store_true")
    args = ap.parse_args()
    if (args.pr is None) == (args.run is None):
        ap.error("exactly one of --pr / --run is required")

    os.makedirs(args.outdir, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    record = {
        "tool": "cre_evidence_pack.py (SYNTHETIC CI STUB)",
        "synthetic": True,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "repo": args.repo,
        "pr": args.pr,
        "run": args.run,
        "custody_repo": args.custody_repo,
        "no_custody": args.no_custody,
        "facts": [],
        "note": "No real evidence pack was built. This stub exists so "
                "the MCP server wrapping can be qualified in CI; the "
                "real cre_evidence_pack.py stays in the private CRE "
                "tools directory.",
    }
    with open(os.path.join(args.outdir, f"evidence-pack-{stamp}.json"),
              "w") as f:
        json.dump(record, f, indent=2)
    print(f"synthetic evidence pack written to {args.outdir} "
          f"(repo={args.repo}, pr={args.pr}, run={args.run})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
