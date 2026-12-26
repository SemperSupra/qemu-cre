# Craft CRE RDTE plugin material (CI copy)

In-repo copy of the Rung 0 QEMU CRE MCP plugin, used by the
`plugin-gate` job of `.github/workflows/craft-cre-rdte.yml`. The
originals live in the CRE lane's local workspace (`rung0/` of the
Craft Anything × QEMU CRE adaptation); this copy exists so a
disposable GitHub Actions runner can qualify the plugin end-to-end
with no private material.

| File | What it is |
|---|---|
| `cre_mcp_server.py` | The Rung 0 MCP server (Python 3 stdlib only, stdio, newline-delimited JSON-RPC). Byte-identical copy of the Rung 0 original. |
| `qual_client.py` | Synthetic qualification harness: handshake, exact tool list, doctor evidence-record shape, three negative validation checks. Byte-identical copy. |
| `fixtures/` | `expected_tools.json` + `doctor_input.json` for the harness. Byte-identical copies. |
| `plugin.toml` | Registration fragment (plugin id `qemu_cre`, `consent = true`). The CI job registers via `plugins-add`/`plugins-refresh`; the fragment documents the resulting entry. |
| `tools/` | **Synthetic stub equivalents** of the CRE tool scripts — see the substitution record below. |

## Substitution record (read this before trusting any CI output)

The real CRE tools (`cre_census.py`, `cre_evidence_pack.py`,
`cre_drive_check.py` in the private local `qemu-cre-tools` directory)
operate on real programme data (GitHub API reads, Drive metadata) and
**stay private-local; they are not in this repo**. The plugin's
`doctor`/`census`/`evidence_pack`/`drive_check` paths in CI therefore
point at the stubs in `tools/`:

- Each stub accepts exactly the argument surface the MCP server
  builds for the real script (same flags, same `--outdir`
  convention), writes a clearly-marked **synthetic** report under the
  output directory, and exits 0.
- The stubs contact no API, read no repo data, and never touch
  Google Drive (with or without `--skip-drive`).
- The fixture layout matches what the server expects: the server
  resolves wrapped scripts as `$CRE_TOOLS_DIR/cre_<name>.py`, and the
  job sets `CRE_TOOLS_DIR` to this directory's `tools/`. `doctor`
  only checks presence of the three script files, which the stubs
  satisfy by existing.

What CI therefore proves: the MCP contract (handshake, tool list,
validation, evidence-record shape), Craft's plugin registration and
consent configuration, a through-Craft Deep-mode call producing a
Craft evidence record with `engine: plugin:qemu_cre`, and Craft's
Clean-room refusal of plugin tools. What CI does **not** prove:
anything about the real CRE tools' behaviour — that stays covered by
the CRE runbook's own reference runs.
