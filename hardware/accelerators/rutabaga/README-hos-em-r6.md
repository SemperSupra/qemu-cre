# EM-R6 bounded live generation-gate consumer
Build once per allocation using pinned incumbent generic RD03 producer; four fresh
arms plain/Rutabaga x trace off/on, same guest; reverse order in block 2. Guest
records real DRM dumb handle, fb ID, pitch, span and frame/retirement identity
alongside actual KMS operation return witnesses. Host validates generation
sequence, actual identity and span before accepting the frame and before QMP
capture/serial G ACK. On frame 5, inject an explicitly synthetic stale logical
generation into the host gate, expect rejection with same state digest and no
ACK; then accept the real matching identity and capture. This does not submit
a stale GPU command, and does not roll back guest SETCRTC/DIRTYFB already done.
Trace-on adds gate-state digest stream; off has none; both maintain baseline raw
records and actual output/guest lifecycle. Match normalized logical operation
sequence, 30 raw frame hashes, ACK IDs, 6 retirement epochs, stale denial,
and natural host exit within 15 seconds. 90 operations and no live slots per
arm. Full raw frames retained. Live trace scope only receiver state hashing,
not QEMU internal tracing, timing, physical DMA/ranges, actual GPU fence,
migration, native target, reliability or production release.
