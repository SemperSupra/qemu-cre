# Code, experiment and evidence admission

All target-specific and restricted material stays with its owning producer until classification and custody review. Public synthetic experiments may use standard free-tier hosted GitHub Actions directly; Agent Dispatch need not run the job. Keep `permissions: contents: read`, no private checkout or credentials, bounded resource/time use, and no real device effects.

A reusable contribution must state: capability ID, workstream, producer repo and immutable SHA, SPDX/redistribution rights, PR ancestor graph if stacked, input classification, exact artifact provenance, independent positive+negative checks, known failures, connected status, intended consumer, versioned interface, and release-admission owner. Do not copy entire private history to public. Do not mistake external producer success or a self-report for this repository's evidence.

Work is not closed at import. Reconcile source PR and issue links only after executable qualification, consumer pin and native evidence review. `UNKNOWN` is an acceptable outcome and must never be silently converted to PASS.

The registry is **read-only, offline metadata**, not an API to launch arbitrary code or mint execution permission. Manifest validators only check schema invariants; they cannot authenticate a remote runner or prove a past event occurred.
