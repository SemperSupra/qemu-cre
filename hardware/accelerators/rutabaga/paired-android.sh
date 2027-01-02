set -euo pipefail
d=hardware/accelerators/rutabaga
mkdir reference
for n in build.sh guest.c guest.sh caps.c qemu.sh; do
 curl --retry 3 -fsSL "https://raw.githubusercontent.com/SemperSupra/agent-dispatch/81919b58a273bff4cdbfdef0e53d28cf8f14189f/reference/$n" -o "reference/$n"
done
sha256sum -c hardware/accelerators/rutabaga/source.sha256
export PATH="$ANDROID_HOME/cmdline-tools/latest/bin:$PATH"
sdkmanager 'system-images;android-34;default;arm64-v8a' >/tmp/install
img="$ANDROID_HOME/system-images/android-34/default/arm64-v8a"
gzip -dc "$img/kernel-ranchu" >kernel
sha256sum kernel "$img/ramdisk.img" "$img/system.img"
cc=$(find "$ANDROID_HOME/ndk" -name aarch64-linux-android34-clang|sort -V|tail -1)
"$cc" "$d/boundary.c" -landroid -lGLESv2 -lEGL -o probe
sha256sum probe
sudo apt-get update -qq
sudo apt-get install -y gdisk libgles1 >/dev/null
sed -i '/^ *bash reference\/guest.sh/d' reference/build.sh
OPT=O2 bash reference/build.sh
base=$PWD
rc=0
for lane in pbuffer ahb; do
 export lane
 echo "PAIR_BEGIN $lane"
 if bash "$d/paired-boot.sh" "$base"; then
   echo "PAIR_ACQUIRED $lane"
 else
   result=$?
   echo "PAIR_FAILED $lane $result"
   rc=1
 fi
done
cmp out/android-pbuffer/identity-before out/android-ahb/identity-before
echo PAIR_INPUT_IDENTITIES_MATCH
exit "$rc"
