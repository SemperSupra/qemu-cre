# Generic EGL/GLES graphics qualification

Original, synthetic desktop graphics workload only. This module does not operate a guest, physical device or proprietary workload and does not establish hardware acceleration, native GPU fidelity or a connected runtime.

## Run

Requires Linux, Python 3, libEGL, libGLESv2 and a Mesa surfaceless software renderer. No Python packages, display server, credentials or input assets are required. On an eligible disposable Ubuntu runner, install libegl1, libegl-mesa0, libgles2 and libgl1-mesa-dri.

Use a new output directory for each run:

    LIBGL_ALWAYS_SOFTWARE=1 EGL_PLATFORM=surfaceless python3 probe.py A out-a
    python3 verify.py out-a
    LIBGL_ALWAYS_SOFTWARE=1 EGL_PLATFORM=surfaceless python3 probe.py C out-c
    python3 verify.py out-c

A draws an original red square from two GLES triangles on a blue 32x32 framebuffer across three fresh independent processes. A separate oracle calculates every expected RGBA byte from geometry; it checks the raw files, all renderer identity fields, hashes, repetition and four mutated/truncated pixel controls.

C exercises ordinary context lifecycle, invalid shader and invalid API enum followed by valid drawing, deliberate exit of an owned disposable worker after context creation, and fresh-worker rendering recovery. Successful operations explicitly unbind and destroy the context/surface/display. The early-exit case demonstrates process-level recovery only, not hardware GPU reset, device loss, or leak-free kernel/driver behavior.

Each batch produces receipt.json, verification.json, per-worker stderr, and raw RGBA samples. A validation failure is nonzero and the workflow retains partial artifacts. Software rendering is explicit: inspect the observed renderer. No claim about a different system or provider. Public workflow source is pinned by its commit; dependency package versions are observed in job logs, not assumed reproducible forever.

The source is original and licensed under MIT solely for this module; the host Mesa libraries retain their own licenses. Qualification state: candidate; runtime claims depend on exact provider evidence.
