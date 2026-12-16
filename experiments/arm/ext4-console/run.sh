#!/bin/bash
# SPDX-License-Identifier: MIT
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
case "$1" in
  raspi2b) q=qemu-system-arm ;;
  raspi3b) q=qemu-system-aarch64 ;;
  *) exit 2 ;;
esac
mkdir -p build/evidence
cd build
git rev-parse HEAD > evidence/source.txt
"$q" --version | tee evidence/tools.txt
sha256sum "$(command -v "$q")" >> evidence/tools.txt
# Pull once, record the resolved manifest and use its immutable identity.
docker pull debian:trixie-slim
base=$(docker image inspect debian:trixie-slim --format '{{index .RepoDigests 0}}')
echo "$base" > evidence/builder.txt
timeout 240 docker run --rm --cpus=2 --memory=2g --pids-limit=384 \
    --mount "type=bind,source=$PWD,target=/out" -i "$base" bash -s < "$here/build-root.sh"
export PYTHONDONTWRITEBYTECODE=1
timeout 340 python3 -u "$here/boot.py" "$1"
python3 "$here/verify.py" "$1" evidence
