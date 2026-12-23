# HOS EM-R5: actual producer receipt consumer (candidate)
Inputs: exact public HOS runtime-bundle-01 source head
83bd9ce2138c268cbd0adaf12841d55fc6a44b5e, run 51248995702,
artifact 17628446583, 150157 bytes, SHA256
9ff3e83bca11810b8b388e15bd50cb7f26fc6d50c8c7a76cd1f006eb6c8050f5.
Consume restoration A's generic plain and Rutabaga records, not a new producer run;
no target OS/firmware, package or physical GPU involved.

Concept reference: public EM-R4 head 2e44c6686595bcfb681d97b045d448532c6be32d,
qual.py Git blob ea2cadfc5be24853adf19a13fa426edf50afd78d. Reuses the bounded
causal capsule and invalidation concepts; no imported source or admission
of R4 as production dependency.

Strict source/archive/backend identity; exact serial flags for create, map,
addfb, frame, disable, rmfb, destroy; completed KMS SETCRTC/DIRTYFB witness
and matching QMP screendump and independent raw frame color checks. Bind
archive-derived logical slot and generation to buffer span and frame digest.
Each backend: 30 frames, 6 generations of 5 slots, 90 logical operations,
zero live logical slots and exact trace-enabled/disabled consumer state.
9 re-signed/digest, stale generation, inactive slot, duplicate, overflow,
and operation-order adverse controls plus corrupt archived input rejection.
Independent checker reconstructs expected operations by group arithmetic from
original receipts and independently checks every pixel row and trace digest;
normal/-O outputs must match. These controls are consumer-adapter controls,
not evidence of an actual rejected GPU command.

Logical slots/spans are a deterministic abstraction of the producer guest
receipt, not real GPU handles, mapped physical addresses, DMA or actual fence
events. The frame witness is an ordered serial and QMP capture completion,
not a hardware fence. Migration/snapshot support is **UNKNOWN/not exercised**.
Trace comparison is consumer-only, not an instrumented live QEMU equivalence
claim. Natural process retirement witness is consumed, not rerun or diagnosed.
No release eligibility or statistically valid performance inference.

Reproduce with prior pinned public receipt ZIP:
  python3 qualification/hos-em-r5/qual.py producer.zip plain --out receipt.json
  python3 qualification/hos-em-r5/validate.py producer.zip plain receipt.json
Repeat Rutabaga and optimized mode; workflow additionally exercises
outer archive byte corruption. No executable bundle distributed.
