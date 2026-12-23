# Local NBD contract qualification

GPL-2.0-or-later. Contract and unit tests copied unchanged from public commit 71a9c4c9a58066a45e562477f3fdb02075e80985. The opt-in Linux integration test exercises a disposable synthetic raw disk with stock qemu-nbd and qemu-io. Requires Go 1.23+, GCC for race detection, qemu-utils and a writable temporary directory with UNIX sockets.

Run `CRE_TEST_NBD=1 go test -race -v -count=1 contract.go contract_test.go runtime_test.go`. Use -json for automation. Confirm TestLocalNBD actually ran. Check both backing effects, the failed-start branch and final process exits. No guest or physical device is used. This is a qualification fixture, not a production supervisor.

## Optional Linux guest

See .github/workflows/sdk-guest.yml for the two-replica run. Adapted from public EXT-01B at 71a9c4c9a58066a45e562477f3fdb02075e80985. CRE_TEST_GUEST=1 additionally requires CRE_KERNEL and CRE_INITRD from this synthetic Linux fixture. Stock qemu-system-x86_64 uses TCG, no network and one disposable VirtIO disk. Check both guest markers, independent backing effects, failed startup, restart and retirement. This tests orderly persistence only. The workflow builds a temporary initramfs from the runner's installed kernel modules and BusyBox and publishes no binary.
