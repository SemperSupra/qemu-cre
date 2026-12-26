#!/usr/bin/env python3
"""Synthetic qualification client for the QEMU CRE MCP server (Rung 0).

Spawns cre_mcp_server.py over stdio and checks, using only the fixture
inputs in ./fixtures/ (no real repo data, no real targets):

  1. initialize handshake: serverInfo name + negotiated protocol version
  2. tools/list shape: exactly the fixture's expected tool set; every
     tool carries an object inputSchema and readOnlyHint=true
  3. tools/call doctor with the fixture arguments: not an error, and the
     structured result is a well-formed evidence record
     (engine == "plugin:qemu-cre", all fixture scripts present)
  4. negative: census with stale_days out of range is rejected as
     invalid arguments BEFORE any subprocess runs
  5. negative: drive_check with an outdir traversal attempt is rejected
  6. negative: a call to an unknown tool returns a JSON-RPC error

Prints one PASS/FAIL line per check and exits non-zero on any FAIL.

Usage: python3 qual_client.py [--server PATH]
"""
import argparse
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
FIXTURES = os.path.join(HERE, "fixtures")

results = []


def check(name, ok, detail=""):
    results.append((name, ok, detail))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f" — {detail}" if detail else ""))


class Client:
    def __init__(self, server_path):
        self.proc = subprocess.Popen(
            [sys.executable, server_path],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, text=True)
        self._id = 0

    def send(self, method, params=None, notify=False):
        self._id += 1
        msg = {"jsonrpc": "2.0", "method": method}
        if not notify:
            msg["id"] = self._id
        if params is not None:
            msg["params"] = params
        self.proc.stdin.write(json.dumps(msg) + "\n")
        self.proc.stdin.flush()
        if notify:
            return None
        line = self.proc.stdout.readline()
        if not line:
            raise RuntimeError("server closed stdout")
        return json.loads(line)

    def close(self):
        self.proc.stdin.close()
        self.proc.wait(timeout=10)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--server", default=os.path.join(HERE, "cre_mcp_server.py"))
    args = ap.parse_args()

    with open(os.path.join(FIXTURES, "expected_tools.json")) as f:
        expected_tools = json.load(f)
    with open(os.path.join(FIXTURES, "doctor_input.json")) as f:
        doctor_args = json.load(f)

    c = Client(args.server)
    try:
        # 1. initialize
        r = c.send("initialize", {
            "protocolVersion": "2025-06-18",
            "capabilities": {},
            "clientInfo": {"name": "cre-rung0-qual", "version": "0.1.0"}})
        res = r.get("result") or {}
        check("initialize handshake",
              res.get("serverInfo", {}).get("name") == "qemu-cre-mcp"
              and res.get("protocolVersion") == "2025-06-18",
              f"serverInfo={res.get('serverInfo')}, "
              f"protocolVersion={res.get('protocolVersion')}")
        c.send("notifications/initialized", notify=True)

        # 2. tools/list
        r = c.send("tools/list")
        tools = (r.get("result") or {}).get("tools") or []
        names = sorted(t.get("name") for t in tools)
        shape_ok = all(
            isinstance(t.get("inputSchema"), dict)
            and t["inputSchema"].get("type") == "object"
            and (t.get("annotations") or {}).get("readOnlyHint") is True
            for t in tools)
        check("tools/list matches fixture set", names == expected_tools,
              f"got {names}")
        check("tools/list shape (object schema, readOnlyHint=true)",
              shape_ok and len(tools) == len(expected_tools))

        # 3. tools/call doctor with fixture input
        r = c.send("tools/call", {"name": "doctor", "arguments": doctor_args})
        res = r.get("result") or {}
        sc = res.get("structuredContent") or {}
        scripts = sc.get("scripts_present") or {}
        check("tools/call doctor (fixture input) succeeds",
              res.get("isError") is False and sc.get("status") == "ok",
              f"isError={res.get('isError')}, status={sc.get('status')}")
        check("doctor result is a well-formed evidence record",
              sc.get("engine") == "plugin:qemu-cre"
              and sc.get("tool") == "doctor"
              and "generated_at" in sc and "limitations" in sc
              and all(scripts.get(s) for s in doctor_args["expected_scripts"])
              and sc.get("subject") == doctor_args["subject"],
              f"engine={sc.get('engine')}, scripts_present={scripts}")

        # 4. negative: out-of-range argument rejected pre-subprocess
        r = c.send("tools/call", {"name": "census",
                                  "arguments": {"stale_days": 100000}})
        res = r.get("result") or {}
        sc = res.get("structuredContent") or {}
        check("negative: census stale_days=100000 rejected",
              res.get("isError") is True
              and sc.get("status") == "invalid_arguments",
              f"status={sc.get('status')}")

        # 5. negative: outdir traversal rejected
        r = c.send("tools/call", {"name": "drive_check",
                                  "arguments": {"outdir": "../evil"}})
        res = r.get("result") or {}
        sc = res.get("structuredContent") or {}
        check("negative: drive_check outdir '../evil' rejected",
              res.get("isError") is True
              and sc.get("status") == "invalid_arguments",
              f"status={sc.get('status')}")

        # 6. negative: unknown tool
        r = c.send("tools/call", {"name": "no_such_tool", "arguments": {}})
        check("negative: unknown tool returns JSON-RPC error",
              "error" in r, f"error={r.get('error')}")
    finally:
        c.close()

    failed = [n for n, ok, _ in results if not ok]
    print(f"\n{len(results) - len(failed)}/{len(results)} checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
