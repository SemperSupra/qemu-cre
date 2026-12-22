# CRE-07 · rutabaga.context/v1

Candidate for graphics integration. From a clean checkout on a disposable standard Ubuntu 24.04 runner create out/ and run bash hardware/accelerators/rutabaga/run.sh. Requires sudo package installation and Docker. Only public stock ARM64 Debian Linux and synthetic graphics requests. No private inputs.

This unstacked experiment consumes [producer #1628](https://github.com/SemperSupra/agent-dispatch/pull/1628) at 81919b58a273bff4cdbfdef0e53d28cf8f14189f through pinned source digests. Source remains with its owner. New check and guest extension are repository-local candidates, SPDX NOASSERTION pending maintainer review. No external redistribution grant. QEMU GPL-2.0, Rutabaga BSD-3-Clause, gfxstream Apache-2.0 subject to upstream notices. No compiled images in the receipts.

Inputs are requests for capability IDs 8 and 9. Outputs are out/plain.serial and out/android.serial plus host logs. check.py requires negative plain controls and positive DRM context and resource handles. Exit zero establishes guest ioctl acceptance only. It cannot certify rendered pixels or service stability. Failure to compile, unavailable device, missing negative or stale evidence blocks admission. Preserve the workflow artifact digest and run in the PR before release review. CRE-07 maintainer owns release. Consumer integration pending.

## Stock Android SDK fixture observations

The separate `cre07-capture.yml` workflow uses the existing pinned host build,
the publicly available SDK 34 ARM64 default image, TCG, and a disposable runner.
It executes two independent boots using the same `boundary.c` binary: pbuffer
(readback only) and AHB (readback followed by allocation/import). No private
images or credentials. Shell runs as UID 2000 with enforcing policy. Record
image and probe digests from the run log.

- Offline regression: in this directory run
  `python3 -B -m unittest -v test_boundary test_capture` and repeat with `-BO`.
- Hosted boot: on a clean eligible Ubuntu runner, create `out/` at repo root and
  run `lane=pbuffer bash hardware/accelerators/rutabaga/capture.sh`; use
  `lane=ahb` in a separate clean checkout/runner. Requires SDK+NDK and existing
  build dependencies in `capture.sh`. A 500-second guest observer cap applies.
- Replay (stdlib only): `python3 -BO capture_report.py /path/to/unpacked/out pbuffer`
  or `ahb`. Inputs are `attempts.log`, `errors.log`, `serial`, and `gpu`.
  Preserve the provider ZIP/digest and derived JSON.
- Qualification: receipt collection success is separate from target outcome.
  Each attempt must have an unambiguous PID and ordered monotonic phase receipts.
  Missing or duplicate mapper/fatal records leave attribution unknown. Service
  exits and context lifetimes are independent facts, with no cross-clock or
  cross-boot correlation. A readback is not proof of allocator, compositor,
  display, hardware or physical compatibility. AHB qualification also needs
  successful allocation, import, independent pixel comparison and release.

The new shell/Python helpers are repository-local candidates under the module's
existing license review and provenance boundary. The analyzer never changes
guest or host state. The live harness changes only its own disposable fixture
and stops its own observer. Maintainer acceptance and consumer pin remain
separate. No assertion about proprietary target builds.

Before calling two independently hosted boots a matched pair, run
`python3 -BO pair_diagnose.py first.zip FIRST_SHA256 second.zip SECOND_SHA256`
from this directory. The checker verifies each outer archive against its
provider digest and compares listed guest image, probe, QEMU, backend and
Vulkan byte identities. Missing/duplicate required hashes are rejected.
Different bytes preserve the independent observations but hold strict matched
comparison. Equal listed bytes still do not establish equal runner hardware,
load, or dynamic system libraries.

## Functional ARM64 emulated display and matched Android boots

The `cre07-functional.yml` workflow has independent standard Ubuntu jobs.
The `paired-android.sh` lane freezes the host build and SDK guest/probe bytes
once, then launches two separately initialized disposable Android guests.
`paired-boot.sh` captures the existing observer reports and hashes the same
input files before and after each boot. Any mismatch prevents a strict pair
claim. Both guest result classes remain independent.

The `scanout.sh` lane builds the same pinned host sources, prepares a generic
Debian ARM64 kernel/initramfs with ordinary DRM KMS, and boots one plain VirtIO
GPU and one Rutabaga guest. `scanout.c` creates two dumb framebuffers, paints
distinct quadrant patterns, requests normal KMS modesetting and retirement.
`scanout_host.py` obtains QMP screenshots from the disposable guest and
`scanout_check.py` independently checks every RGB pixel against the specified
pattern and dimensions. Run the synthetic tests with
`python3 -B -m unittest -v test_scanout` and repeat in optimized mode.
From the repository root in an eligible clean runner, create `out/` and run
the selected shell script. These use public SDK/Debian and pinned upstream
host build sources, no private artifacts, no deployed device. Fixture outputs
are retained even when a guest fails, with acquisition and functional
outcomes distinct. A scanout PASS requires both frames exact, framebuffer
retirement and clean guest exit. No physical display, target hardware,
Horizon-specific compatibility, or Android compositor claim follows from
generic KMS success. No release or license acceptance change.

## Repeated virtual display and standard buffer interoperability

`cre07-display.yml` runs two separate public Ubuntu jobs (same pinned host
build within each). Set `profile=lifecycle` or `profile=exchange`, create
`out/` and run `display.sh` from the repository root in an eligible clean
runner. The generic ARM64 Debian fixture uses ordinary DRM KMS and does not
contain proprietary inputs.

- Lifecycle: two distinct full-color framebuffer patterns, disable and retire,
  then a fresh framebuffer pair and display re-enable. Full-frame oracle for
  all four images, ordered epoch markers and normal guest exit required.
- Exchange: two independent producer processes create a synthetic dumb buffer,
  export an ordinary PRIME DMA-BUF, transfer its descriptor through a local
  socket and retire their own mappings and handles. The consumer waits for
  actual producer exit, imports, closes the received descriptor, displays and
  retires the imported framebuffer. Two exact frames and ordered producer/
  consumer receipts are required. No Android AHB, physical GPU, target
  firmware or framework compatibility inference.

`display_check.py` checks whole PPM byte content and ordered guest events.
Run `python3 -B -m unittest -v test_display` and repeat with `-BO`.
Preserve original provider archives, guest serial, host QMP and resource
trace, including partial/negative results. Numeric resource IDs can be reused
only after a prior lifetime is retired; no global leak-free claim. This is a
candidate under the same module provenance/license and review boundaries.
