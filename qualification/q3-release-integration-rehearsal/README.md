# Disposable graphics release source-union rehearsal

This is an isolated source integration check, not a graphics execution, merge,
connected admission or release. It combines the public main commit recorded in
`pins.json` with the exact additive producer and offline metadata consumer
source paths. The temporary source tree is deleted at exit.

Prerequisites: a full public Git checkout with the four fixed source objects,
Git, tar, Python 3 and Go. Use a standard public Ubuntu runner. The Go compiler
must be locally installed; dependency fetching is disabled during testing.

Run from the checkout root:

    python3 qualification/q3-release-integration-rehearsal/rehearse.py --out evidence/normal
    python3 -O qualification/q3-release-integration-rehearsal/rehearse.py --out evidence/optimized

Expected per mode: exactly 27 distinct, non-overlapping added paths with
matching Git blobs and SHA-256; six rejected manifest mutations; Go test and
build; offline registry inspection; 36 producer shape, 28 producer review
and 30 consumer cases, including six positive and 88 refusal cases. Each
successful run writes a receipt and supporting raw logs. A missing receipt is
not success.

The source inventory records 12 MIT SPDX markings, one fixture MIT notice and
14 files without individual markings observed; the six checked conventional
root notice names were absent at the pinned base. These are source observations,
not a licensing determination or a grant of rights. Owner review remains
necessary. No native graphics, physical GPU, Venus, performance, connected
runtime or release claim is made by this rehearsal.
