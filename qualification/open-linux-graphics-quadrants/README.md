# Ordinary stock Linux four-quadrant graphics tests

A draft successor to the MIT stock Linux fixture from PR #38 (frozen input 727f75726ec1afee6af3e66e6998105844803cfe). Two separately scheduled ordinary software-backed stock guest jobs, no target inputs, physical GPU, network in the guest or paid runner. No Venus, formal conformance, throughput or device-specific fidelity claim.

- 2D: the guest framebuffer displays red/cyan/blue/yellow quadrants. Host screenshot must match all four nonempty interior regions (RGB). The entire screenshot is retained.
- VirGL: 16x16 RGBA texture, four ordinary scissored clear operations. Read back 256 pixels with an exact oracle and require VirGL guest renderer identity. GL coordinates start at the bottom-left; raw rows use GL order. Software host is requested and actual render-node availability retained.

Run the public workflow on a draft PR against the frozen fixture parent. The existing preparation script is reused; the new C file is copied into its expected checkout path by the job only. Package inventory, kernel/initramfs digests, serial and result are retained. The provider conclusion is not independent validation; inspect original screenshot/readback and renderer scope before scoped acceptance. No promotion or merge from this test.
