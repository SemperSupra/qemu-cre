#!/bin/bash
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
cd /fixture
sha256sum -c packages.sha256
apt-get update -qq
apt-get install -y --no-install-recommends ./*.deb
mkdir -p /tmp/proof
cd /tmp/proof
for pkg in qemu-utils qemu-system-common qemu-system-data qemu-system-x86; do
  v=$(dpkg-query -W -f='${Version}' "$pkg")
  echo "$pkg $v" >> versions.txt
  test "$v" = '1:10.0.13+ds-0+deb13u1'
done
qemu-system-x86_64 --version >>versions.txt
qemu-nbd --version >>versions.txt
cp /fixture/{metadata.txt,packages.sha256} .
sha256sum /fixture/{kernel,initrd,trial} /usr/bin/{qemu-system-x86_64,qemu-io,qemu-nbd} > inputs.sha256
export CRE_KERNEL=/fixture/kernel CRE_INITRD=/fixture/initrd CRE_TEST_NBD=1
/fixture/trial -test.v -test.timeout=60s 2>&1 | tee host.log
CRE_TEST_GUEST=1 /fixture/trial -test.v -test.timeout=360s 2>&1 | tee guest.log
for f in host guest; do grep -q '^--- PASS: TestLocalNBD' "$f.log"; done
grep -q 'witness CRE_SDK_GUEST_PASS round=0' guest.log
grep -q 'witness CRE_SDK_GUEST_PASS round=2' guest.log
tar -czf /tmp/proof.tgz versions.txt metadata.txt inputs.sha256 packages.sha256 host.log guest.log
echo "PROOF_DIGEST $(sha256sum /tmp/proof.tgz | cut -d' ' -f1)"
echo "PROOF_BYTES $(base64 -w0 /tmp/proof.tgz)"
