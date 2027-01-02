# Offline release-candidate packaging

This candidate contains only the public **read-only** `crectl` registry validator, the public registry declarations, build provenance and a component inventory. It is not a connected runtime, a release tag, an operational qualification, an SBOM completeness claim or a rights clearance. The workflow never publishes a GitHub Release.

Two separate standard public Ubuntu jobs build the same exact source with their local Go toolchain; a third compares full candidate ZIP bytes and checksum receipts. Toolchain version differences cause comparison failure rather than a silent claim of reproducibility. The build jobs independently verify archive structure, source fixture bytes, content digests, installed executable mode, normal CLI validation and invalid-input refusal. The package tests exercise wrong source, corrupt binary, changed registry, duplicate/unexpected entry and deterministic build controls on ordinary Python and Python -O.

## Candidate handling

1. Retain the original provider archive and checksum plus source revision in evidence custody.
2. With the exact source checkout, run `python3 qualification/release-package/package.py verify --archive candidate.zip --source <40-hex source SHA> --registry registry/capabilities --output new-install-dir`.
3. Compare the candidate checksum to an independently trusted receipt before execution. Embedded hashes establish integrity relative to the manifest, not authenticity. A self-consistent malicious archive is not trusted.
4. Execute the candidate in that new directory only. To roll back, retain the previous independently approved directory, verify its original receipt and switch back; do not overwrite the previous artifact. No system installation or release switch is performed here.

Release approval, rights, signed provenance, complete SBOM/license inventory and actual deployment/rollback exercises are separate gates. The package is a scoped engineering artifact, not proof of C1–C4.
