#!/usr/bin/env python3
"""QEMU CRE MCP server — Rung 0 of the Craft Anything adaptation.

A minimal Model Context Protocol server (Python 3 stdlib only, stdio
transport, newline-delimited JSON-RPC) that wraps the deterministic CRE
tools in ~/workspace/qemu-cre-tools/:

  census        -> cre_census.py        (portfolio triage census)
  evidence_pack -> cre_evidence_pack.py (facts-only evidence pack)
  drive_check   -> cre_drive_check.py   (Drive reconciliation)
  doctor        -> server-local preflight (no subprocess to CRE scripts;
                   version_only semantics per the design packet, Lesson 3)

Safety shape:
  - No shell, ever. Subprocesses are [sys.executable, <fixed script path>]
    plus an argument list built only from validated, typed parameters.
  - Every tool has an explicit JSON input schema; unknown parameters are
    rejected, ranges are enforced, and validation failures return before
    any subprocess starts.
  - Output directories are single path components resolved under a fixed
    output root (CRE_MCP_OUT_ROOT, default ./out next to this file) —
    no traversal, no absolute paths, no writes anywhere else.
  - Each wrapped call has a hard timeout and its captured stdout/stderr
    are truncated before being returned.
  - All tools are read-only with respect to the systems they inspect
    (GitHub API reads, Drive metadata reads); they write only their own
    report files under the output root, which is their designed function.
  - drive_check defaults to skip_drive=true at this seam: contacting
    Google Drive must be opted into per call (skip_drive=false).

Results are evidence-shaped records:
  {engine: "plugin:qemu-cre", tool, generated_at, status, exit_code,
   timed_out, argv, outdir, artifacts[], stdout_tail, stderr_tail,
   limitations[]}

Registration: see craft-plugin-config.toml (Craft Anything plugin id
"qemu-cre"; Craft prefixes these bare tool names per its convention —
tool ids become qemu_cre_<tool name>).

Config (environment):
  CRE_TOOLS_DIR   directory holding the cre_*.py scripts
                  (default ~/workspace/qemu-cre-tools)
  CRE_MCP_OUT_ROOT  output root for wrapped-tool report files
                  (default <this file's directory>/out)
"""
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone

SERVER_NAME = "qemu-cre-mcp"
SERVER_VERSION = "0.1.0"
ENGINE_ID = "plugin:qemu-cre"
DEFAULT_PROTOCOL = "2025-06-18"

TOOLS_DIR = os.environ.get(
    "CRE_TOOLS_DIR", os.path.expanduser("~/workspace/qemu-cre-tools"))
OUT_ROOT = os.environ.get(
    "CRE_MCP_OUT_ROOT",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "out"))

MAX_LINE_BYTES = 1_000_000
TAIL_CHARS = 6000

REPO_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,99}/[A-Za-z0-9][A-Za-z0-9_.-]{0,99}$")
OUTDIR_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
SCRIPT_RE = re.compile(r"^cre_[a-z0-9_]+\.py$")

SCRIPTS = {
    "census": "cre_census.py",
    "evidence_pack": "cre_evidence_pack.py",
    "drive_check": "cre_drive_check.py",
}

# Hard per-tool timeouts (seconds). Reference runtimes from the CRE
# runbook: census ~4 min full, evidence pack minutes (custody search),
# drive check ~6 min. Timeouts sit above those, not at them.
TIMEOUTS = {"census": 600, "evidence_pack": 900, "drive_check": 900,
            "doctor": 30}


def log(*a):
    print("[cre-mcp]", *a, file=sys.stderr, flush=True)


# ---------------------------------------------------------------- tools

TOOLS = [
    {
        "name": "doctor",
        "description": "Preflight: report Python version, presence of the "
                       "wrapped CRE scripts, and QEMU/Ghidra presence "
                       "(version_only — proves installation only, never "
                       "entitlement, quota, or a version pin).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "expected_scripts": {
                    "type": "array",
                    "items": {"type": "string"},
                    "maxItems": 10,
                    "description": "Script basenames (cre_*.py) that must "
                                   "be present in CRE_TOOLS_DIR.",
                },
                "subject": {
                    "type": "string", "maxLength": 128,
                    "description": "Optional free-text subject label "
                                   "recorded in the evidence record.",
                },
            },
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False,
                        "openWorldHint": False},
    },
    {
        "name": "census",
        "description": "Run the deterministic CRE triage census "
                       "(cre_census.py) over the eight programme repos "
                       "plus the ghidra-tools DLE issues. GitHub API "
                       "reads only; writes census-<stamp>.md/.json "
                       "under the output root.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "stale_days": {"type": "integer", "minimum": 1,
                               "maximum": 90, "default": 5},
                "skip_comments": {"type": "boolean", "default": False,
                                  "description": "Skip the per-PR comment "
                                                 "scan (REVIEWED class "
                                                 "then unused)."},
                "outdir": {"type": "string",
                           "description": "Single path component under "
                                          "the server output root."},
            },
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False,
                        "openWorldHint": True},
    },
    {
        "name": "evidence_pack",
        "description": "Build a facts-only evidence pack "
                       "(cre_evidence_pack.py) for one PR or one workflow "
                       "run: exact head/base SHAs, mergeable state, file "
                       "list, run/job/step decomposition, artifact "
                       "metadata, and a Git custody check. Exactly one "
                       "of pr / run is required.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "repo": {"type": "string",
                         "description": "owner/name, e.g. "
                                        "SemperSupra/qemu-cre"},
                "pr": {"type": "integer", "minimum": 1},
                "run": {"type": "integer", "minimum": 1},
                "custody_repo": {"type": "string",
                                 "description": "owner/name of the "
                                                "custody repo (default "
                                                "SemperSupra/qemu-cre-private)."},
                "no_custody": {"type": "boolean", "default": False},
                "outdir": {"type": "string"},
            },
            "required": ["repo"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False,
                        "openWorldHint": True},
    },
    {
        "name": "drive_check",
        "description": "Run the CRE Drive reconciliation "
                       "(cre_drive_check.py): extract Drive references "
                       "from the four recovery repos and, unless "
                       "skip_drive is true, verify them against Google "
                       "Drive metadata (no downloads). skip_drive "
                       "defaults to true at this seam — the Drive half "
                       "must be opted into per call.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "skip_drive": {"type": "boolean", "default": True},
                "outdir": {"type": "string"},
            },
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False,
                        "openWorldHint": True},
    },
]


# ------------------------------------------------------------ validation

class Invalid(Exception):
    pass


def _check_keys(args, allowed):
    extra = set(args) - set(allowed)
    if extra:
        raise Invalid(f"unknown parameter(s): {sorted(extra)}")


def _bool(args, key, default):
    v = args.get(key, default)
    if not isinstance(v, bool):
        raise Invalid(f"{key} must be a boolean")
    return v


def _int(args, key, lo, hi, default=None, required=False):
    v = args.get(key, default)
    if v is None:
        if required:
            raise Invalid(f"{key} is required")
        return None
    if isinstance(v, bool) or not isinstance(v, int):
        raise Invalid(f"{key} must be an integer")
    if not (lo <= v <= hi):
        raise Invalid(f"{key} must be between {lo} and {hi}")
    return v


def _outdir(args, tool):
    name = args.get("outdir", tool)
    if not isinstance(name, str) or not OUTDIR_RE.match(name) or name in (".", ".."):
        raise Invalid("outdir must be a single path component "
                      "[A-Za-z0-9._-], max 64 chars")
    path = os.path.join(OUT_ROOT, name)
    if os.path.commonpath([os.path.abspath(path), os.path.abspath(OUT_ROOT)]) \
            != os.path.abspath(OUT_ROOT):
        raise Invalid("outdir escapes the output root")
    return name, path


def _repo(args, key, required=False, default=None):
    v = args.get(key, default)
    if v is None:
        if required:
            raise Invalid(f"{key} is required")
        return None
    if not isinstance(v, str) or not REPO_RE.match(v):
        raise Invalid(f"{key} must look like owner/name")
    return v


# ------------------------------------------------------------ execution

def _run_wrapped(tool, argv, outdir_path, timeout, limitations):
    """Run one wrapped script. argv[0] is the script basename inside
    TOOLS_DIR; the interpreter and script path are fixed here, never
    taken from caller input."""
    script = os.path.join(TOOLS_DIR, argv[0])
    record = {
        "engine": ENGINE_ID, "tool": tool,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "argv": argv, "outdir": outdir_path,
        "limitations": limitations,
    }
    if not os.path.isfile(script):
        record.update(status="error", exit_code=None, timed_out=False,
                      stdout_tail="", stderr_tail="",
                      artifacts=[],
                      error=f"wrapped script not found: {script}")
        return record, True
    os.makedirs(outdir_path, exist_ok=True)
    env = dict(os.environ, PYTHONUNBUFFERED="1")
    try:
        p = subprocess.run([sys.executable, script] + argv[1:],
                           capture_output=True, text=True,
                           timeout=timeout, env=env)
        record.update(
            status="ok" if p.returncode == 0 else "failed",
            exit_code=p.returncode, timed_out=False,
            stdout_tail=(p.stdout or "")[-TAIL_CHARS:],
            stderr_tail=(p.stderr or "")[-TAIL_CHARS:])
        is_err = p.returncode != 0
    except subprocess.TimeoutExpired as e:
        record.update(
            status="timeout", exit_code=None, timed_out=True,
            stdout_tail=((e.stdout or b"").decode("utf-8", "replace")
                         if isinstance(e.stdout, bytes) else (e.stdout or ""))[-TAIL_CHARS:],
            stderr_tail=((e.stderr or b"").decode("utf-8", "replace")
                         if isinstance(e.stderr, bytes) else (e.stderr or ""))[-TAIL_CHARS:],
            error=f"exceeded hard timeout of {timeout}s and was killed")
        is_err = True
    artifacts = []
    for name in sorted(os.listdir(outdir_path))[:50]:
        fp = os.path.join(outdir_path, name)
        if os.path.isfile(fp):
            artifacts.append({"name": name, "size_bytes": os.path.getsize(fp)})
    record["artifacts"] = artifacts
    return record, is_err


def call_doctor(args):
    _check_keys(args, ["expected_scripts", "subject"])
    expected = args.get(
        "expected_scripts",
        ["cre_census.py", "cre_evidence_pack.py", "cre_drive_check.py"])
    if not isinstance(expected, list) or len(expected) > 10:
        raise Invalid("expected_scripts must be a list of at most 10 names")
    for s in expected:
        if not isinstance(s, str) or not SCRIPT_RE.match(s):
            raise Invalid(f"expected_scripts entry is not a cre_*.py "
                          f"basename: {s!r}")
    subject = args.get("subject")
    if subject is not None and (not isinstance(subject, str)
                                or len(subject) > 128):
        raise Invalid("subject must be a string of at most 128 chars")
    scripts = {s: os.path.isfile(os.path.join(TOOLS_DIR, s))
               for s in expected}
    qemu = {}
    for exe in ("qemu-system-x86_64", "qemu-system-aarch64", "qemu-img"):
        path = shutil.which(exe)
        version = None
        if path:
            try:
                p = subprocess.run([path, "--version"], capture_output=True,
                                   text=True, timeout=5)
                version = (p.stdout or "").splitlines()[0] if p.stdout else None
            except Exception:
                version = None
        qemu[exe] = {"found": bool(path), "path": path, "version": version}
    record = {
        "engine": ENGINE_ID, "tool": "doctor",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "subject": subject,
        "status": "ok" if all(scripts.values()) else "degraded",
        "python_version": sys.version.split()[0],
        "tools_dir": TOOLS_DIR,
        "scripts_present": scripts,
        "qemu": qemu,
        "ghidra": {"analyzeHeadless_found": bool(shutil.which("analyzeHeadless")),
                   "pin": "UNKNOWN"},
        "limitations": [
            "version_only: presence/version checks prove installation "
            "only — not entitlement, quota, or a version pin.",
            "Ghidra pin is UNKNOWN (design packet §4); presence is "
            "reported, no version is adopted.",
            "QEMU presence here says nothing about CRE run capability: "
            "no QEMU execution is performed by this server (Rung 0).",
        ],
    }
    return record, not all(scripts.values())


def call_census(args):
    _check_keys(args, ["stale_days", "skip_comments", "outdir"])
    stale = _int(args, "stale_days", 1, 90, default=5)
    skip = _bool(args, "skip_comments", False)
    _, out_path = _outdir(args, "census")
    argv = [SCRIPTS["census"], "--outdir", out_path, "--stale-days", str(stale)]
    if skip:
        argv.append("--skip-comments")
    return _run_wrapped("census", argv, out_path, TIMEOUTS["census"], [
        "TERMINAL_CLAIMED in census output is a claim, not a verdict; "
        "SUPERSEDED_SUSPECT is a heuristic with expected false positives "
        "(cre_census.py docstring)."])


def call_evidence_pack(args):
    _check_keys(args, ["repo", "pr", "run", "custody_repo", "no_custody",
                       "outdir"])
    repo = _repo(args, "repo", required=True)
    pr = _int(args, "pr", 1, 2**62)
    run = _int(args, "run", 1, 2**62)
    if (pr is None) == (run is None):
        raise Invalid("exactly one of pr / run is required")
    custody = _repo(args, "custody_repo")
    no_custody = _bool(args, "no_custody", False)
    _, out_path = _outdir(args, "evidence_pack")
    argv = [SCRIPTS["evidence_pack"], "--repo", repo, "--outdir", out_path]
    argv += ["--pr", str(pr)] if pr is not None else ["--run", str(run)]
    if custody:
        argv += ["--custody-repo", custody]
    if no_custody:
        argv.append("--no-custody")
    return _run_wrapped("evidence_pack", argv, out_path,
                         TIMEOUTS["evidence_pack"], [
                             "Facts only; the pack contains no verdicts. "
                             "Custody NOT FOUND means not found in the "
                             "stated search scope, nothing more."])


def call_drive_check(args):
    _check_keys(args, ["skip_drive", "outdir"])
    skip = _bool(args, "skip_drive", True)
    _, out_path = _outdir(args, "drive_check")
    argv = [SCRIPTS["drive_check"], "--outdir", out_path]
    if skip:
        argv.append("--skip-drive")
    lims = ["Drive half is metadata only; no downloads are performed."]
    if skip:
        lims.append("Drive half NOT_RUN in this call (skip_drive=true); "
                    "classes stay NOT_RUN.")
    return _run_wrapped("drive_check", argv, out_path,
                         TIMEOUTS["drive_check"], lims)


CALLERS = {"doctor": call_doctor, "census": call_census,
           "evidence_pack": call_evidence_pack, "drive_check": call_drive_check}


# ------------------------------------------------------------- protocol

def _result(rid, result):
    return {"jsonrpc": "2.0", "id": rid, "result": result}


def _error(rid, code, message):
    return {"jsonrpc": "2.0", "id": rid,
            "error": {"code": code, "message": message}}


def handle(msg):
    """Returns a response dict, or None for notifications."""
    if not isinstance(msg, dict):
        return _error(None, -32600, "request must be an object")
    method = msg.get("method")
    rid = msg.get("id")
    params = msg.get("params") or {}
    if method == "initialize":
        proto = params.get("protocolVersion") or DEFAULT_PROTOCOL
        return _result(rid, {
            "protocolVersion": proto,
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
        })
    if rid is None:
        return None  # notification: initialized, cancelled, etc.
    if method == "ping":
        return _result(rid, {})
    if method == "tools/list":
        return _result(rid, {"tools": TOOLS})
    if method in ("resources/list", "prompts/list"):
        key = "resources" if method.startswith("resources") else "prompts"
        return _result(rid, {key: []})
    if method == "tools/call":
        name = params.get("name")
        args = params.get("arguments") or {}
        if name not in CALLERS:
            return _error(rid, -32602, f"unknown tool: {name!r}")
        if not isinstance(args, dict):
            return _error(rid, -32602, "arguments must be an object")
        try:
            record, is_err = CALLERS[name](args)
        except Invalid as e:
            record = {"engine": ENGINE_ID, "tool": name,
                      "generated_at": datetime.now(timezone.utc).isoformat(),
                      "status": "invalid_arguments", "error": str(e)}
            is_err = True
        except Exception as e:  # never crash the server on one bad call
            log("tool error:", name, repr(e))
            record = {"engine": ENGINE_ID, "tool": name,
                      "generated_at": datetime.now(timezone.utc).isoformat(),
                      "status": "error", "error": f"{type(e).__name__}: {e}"}
            is_err = True
        return _result(rid, {
            "content": [{"type": "text",
                         "text": json.dumps(record, indent=2)}],
            "structuredContent": record,
            "isError": is_err,
        })
    return _error(rid, -32601, f"method not found: {method!r}")


def main():
    log(f"{SERVER_NAME} {SERVER_VERSION} tools_dir={TOOLS_DIR} "
        f"out_root={OUT_ROOT}")
    for raw in sys.stdin.buffer:
        if len(raw) > MAX_LINE_BYTES:
            log("oversized line dropped")
            continue
        line = raw.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            resp = _error(None, -32700, "parse error")
            sys.stdout.write(json.dumps(resp) + "\n")
            sys.stdout.flush()
            continue
        resp = handle(msg)
        if resp is not None:
            sys.stdout.write(json.dumps(resp) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()
