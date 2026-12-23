#!/bin/bash
set -euo pipefail
mkdir -p work/evidence
e=$PWD/work/evidence
git rev-parse HEAD > "$e/source.txt"
sudo apt-get update -qq
packages=(gcc-aarch64-linux-gnu binutils-aarch64-linux-gnu bc flex bison libssl-dev libelf-dev cpio rsync make)
pins=()
for pkg in "${packages[@]}"; do
  version=$(apt-cache policy "$pkg" | awk '/Candidate:/ {print $2; exit}')
  test -n "$version" && test "$version" != "(none)"
  pins+=("$pkg=$version")
done
printf '%s\n' "${pins[@]}" > "$e/apt-pins.txt"
sudo apt-get install -y --no-install-recommends "${pins[@]}"
dpkg-query -W -f='${Package}\t${Version}\n' | sort > "$e/dpkg.tsv"
aarch64-linux-gnu-gcc --version > "$e/gcc.txt"
aarch64-linux-gnu-ld --version > "$e/ld.txt"
uname -a > "$e/runner.txt"
export SOURCE_DATE_EPOCH=$(git -C linux show -s --format=%ct HEAD)
export KBUILD_BUILD_TIMESTAMP=$(date -u -d "@$SOURCE_DATE_EPOCH" '+%a %b %d %T UTC %Y')
export KBUILD_BUILD_USER=cre KBUILD_BUILD_HOST=public-gha KBUILD_BUILD_VERSION=1
printf '%s\n' "SOURCE_DATE_EPOCH=$SOURCE_DATE_EPOCH" "KBUILD_BUILD_TIMESTAMP=$KBUILD_BUILD_TIMESTAMP" "KBUILD_BUILD_USER=$KBUILD_BUILD_USER" "KBUILD_BUILD_HOST=$KBUILD_BUILD_HOST" "KBUILD_BUILD_VERSION=$KBUILD_BUILD_VERSION" > "$e/kbuild-env.txt"
bash experiments/arm/ext4-console/module.sh
mkdir work/bundle
cp work/candidate-kernel work/bundle/Image
cp work/cre_live.ko work/bundle/cre_live.ko
cp linux/.config work/bundle/kernel.config
cp linux/Module.symvers linux/scripts/module.lds work/bundle/
cp "$e/kernel-candidate.patch" "$e/release" "$e/module-info.txt" "$e/linux-source" "$e/apt-pins.txt" "$e/dpkg.tsv" "$e/gcc.txt" "$e/ld.txt" "$e/kbuild-env.txt" "$e/source.txt" work/bundle/
sha256sum experiments/arm/ext4-console/module.sh experiments/arm/ext4-console/patch_poll_cap.py experiments/arm/ext4-console/cre_live.c > work/bundle/fixture-sources.sha256
python3 experiments/arm/ext4-console/verify_bundle.py create work/bundle | tee "$e/bundle-validation.json"
