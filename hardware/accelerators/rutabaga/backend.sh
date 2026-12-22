set -euo pipefail
export PATH="$ANDROID_HOME/emulator:$ANDROID_HOME/platform-tools:$ANDROID_HOME/cmdline-tools/latest/bin:$PATH"
test -c /dev/kvm
sudo chown "$USER" /dev/kvm
sudo apt-get update -qq
sudo apt-get install -y --no-install-recommends libpulse0 libnss3 libxcomposite1 libxdamage1 libxrandr2 libxi6 libxkbcommon0 libxkbcommon-x11-0 libxcb-cursor0 libgl1 libasound2t64 >/tmp/deps
pkg='system-images;android-34;default;arm64-v8a'
sdkmanager "platform-tools" "emulator" "$pkg" >/tmp/install || { tail -c 800 /tmp/install;exit 1; }
emulator -version || true
export ANDROID_AVD_HOME="$HOME/.android/avd"
mkdir -p "$ANDROID_AVD_HOME"
printf "no\n" | avdmanager create avd -n test34 -k "$pkg" --force
ini=$(find "$HOME" -name test34.ini -print -quit)
test -f "$ini"
export ANDROID_AVD_HOME=$(dirname "$ini")
emulator -list-avds
compiler=$(find "$ANDROID_HOME/ndk" -name aarch64-linux-android34-clang |sort -V|tail -1)
"$compiler" hardware/accelerators/rutabaga/pixels.c -o /tmp/pixels -landroid -lEGL -lGLESv2
ls "$ANDROID_HOME/emulator/qemu/linux-x86_64/"
base="$ANDROID_HOME/emulator"
export LD_LIBRARY_PATH="$base/lib64:$base/lib64/qt/lib:$base/lib64/gles_swiftshader"
q="$base/qemu/linux-x86_64/qemu-system-aarch64-headless"
sha256sum "$q" "$ANDROID_HOME/system-images/android-34/default/arm64-v8a/system.img"
timeout 12 "$q" -version || true
grep Virtio "$ANDROID_HOME/system-images/android-34/default/arm64-v8a/advancedFeatures.ini" >out/devices
grep -Ei 'goldfish|virtio-gpu' out/devices|head -16 || head -8 out/devices
"$q" -feature -Vulkan -verbose -show-kernel -accel off -avd test34 -no-window -no-audio -no-snapshot -no-boot-anim -gpu swiftshader -cores 2 -memory 3072 -qemu -machine "$machine" -cpu cortex-a57 >/tmp/emulator.log 2>&1 &
emu=$!
trap 'grep -Ei "PCI bus|virtio-snd|FATAL|kernel panic|goldfish_address|[[:space:]]ERROR|Boot completed|surfaceflinger|hwcomposer|machine type|machine |qemu-system-aarch64-headless:|Kernel command line|Linux version|unrecognized|invalid|unsupported|ranchu | virt |^virt |^ranchu" /tmp/emulator.log |cut -c1-220|tail -50; kill "$emu" || true' EXIT
for i in {1..5};do sleep 2;kill -0 $emu || { grep -Ei "machine|^virt |^ranchu|qemu-system-aarch64-headless:|ERROR" /tmp/emulator.log|cut -c1-160|tail -20;exit 1; };done
for i in {1..100};do kill -0 "$emu" || { grep -Ei "machine|^virt |^ranchu|qemu-system-aarch64-headless:|ERROR" /tmp/emulator.log|cut -c1-160|tail -20;exit 1; };if timeout 3 adb wait-for-device;then break;fi;sleep 1;done
timeout 6 adb wait-for-device
for i in {1..200};do if [[ $(adb shell getprop sys.boot_completed | tr -d '\r') == 1 ]];then break;fi;sleep 2;done
adb shell getprop ro.build.fingerprint
test "$(adb shell uname -m | tr -d '\r')" = aarch64
adb shell 'for x in /sys/bus/pci/devices/*; do echo "$x";  readlink "$x/driver"; done; ls -l /dev/*goldfish*; getprop ro.boot.qemu.gltransport' || true
adb shell dumpsys SurfaceFlinger > /tmp/sf
grep -iE 'GLES:|HWC display' /tmp/sf |head -5 || true
adb push /tmp/pixels /data/local/tmp/pixels
first=$(adb shell pidof surfaceflinger)
echo "SF $first"
adb shell /data/local/tmp/pixels
sleep 30
test -n "$first" && test "$first" = "$(adb shell pidof surfaceflinger)" || exit 1
test "$(adb shell getprop sys.boot_completed | tr -d '\r')" = 1
echo SF_ENDPOINTS_OK
