# Graphics venue classification
Original MIT data-only classifier and native software Vulkan enumeration.
This does not operate a guest or any private artifact. It is not a GPU
renderer, driver validator, native hardware qualification, or admission grant.

D1 uses the packaged Khronos vulkaninfo tool on an explicitly selected
Mesa lavapipe ICD on standard Ubuntu. It records summary, stderr, package
versions, and classifier output; a raw independent check must report CPU
and llvmpipe/lavapipe. This proves software API enumeration only.

D2 tests deliberately synthetic summary shapes, missing/duplicate fields,
software, mixed, and hardware-looking advertisements. Every case remains
hardware_qualified=false. A complete-looking device advertisement cannot
establish actual rendering or hardware use.

    python3 test_classify.py receipt.json
    python3 -O test_classify.py receipt-opt.json
    cmp receipt.json receipt-opt.json

The Vulkan enumerator requires public Ubuntu packages vulkan-tools and
mesa-vulkan-drivers; no GPU or credentials. CLI exit 0 means the observed
summary is classified SOFTWARE_ONLY (scope of this software reference);
exit 2 means UNKNOWN/MIXED/HARDWARE_LOOKING_UNVERIFIED, not hardware failure.
No driver installation on an owner host is implied. Actual B hardware
qualification separately needs observed graphics rendering, independently
validated pixels, correlated hardware activity and authorized execution.
