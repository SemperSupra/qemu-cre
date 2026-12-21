set -euo pipefail
export PATH="$ANDROID_HOME/emulator:$ANDROID_HOME/platform-tools:$ANDROID_HOME/cmdline-tools/latest/bin:$PATH"
test -c /dev/kvm
sudo chown "$USER" /dev/kvm
sudo apt-get update -qq
sudo apt-get install -y --no-install-recommends libpulse0 libnss3 libxcomposite1 libxdamage1 libxrandr2 libxi6 libxkbcommon0 libxkbcommon-x11-0 libxcb-cursor0 libgl1 libasound2t64 >/tmp/deps
pkg='system-images;android-34;google_apis;x86_64'
sdkmanager "platform-tools" "emulator" "$pkg" >/tmp/install || { tail -c 800 /tmp/install;exit 1; }
emulator -version || true
export ANDROID_AVD_HOME="$HOME/.android/avd"
mkdir -p "$ANDROID_AVD_HOME"
printf "no\n" | avdmanager create avd -n test34 -k "$pkg" --force
ini=$(find "$HOME" -name test34.ini -print -quit)
test -f "$ini"
export ANDROID_AVD_HOME=$(dirname "$ini")
emulator -list-avds
compiler=$(find "$ANDROID_HOME/ndk" -name x86_64-linux-android34-clang |sort -V|tail -1)
"$compiler" hardware/accelerators/rutabaga/pixels.c -o /tmp/pixels -landroid -lEGL -lGLESv2
emulator -avd test34 -no-window -no-audio -no-snapshot -no-boot-anim -gpu swiftshader -cores 2 -memory 3072 >/tmp/emulator.log 2>&1 &
emu=$!
trap 'kill "$emu" || true' EXIT
for i in {1..5};do sleep 2;kill -0 $emu || { tail -25 /tmp/emulator.log;exit 1; };done
timeout 130 adb wait-for-device || { tail -20 /tmp/emulator.log;exit 1; }
for i in {1..120};do if [[ $(adb shell getprop sys.boot_completed | tr -d '\r') == 1 ]];then break;fi;sleep 2;done
adb shell getprop ro.build.fingerprint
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
before=$(adb shell cat /proc/sys/kernel/random/boot_id)
test -n "$before"
adb reboot
timeout 130 adb wait-for-device
for i in {1..120};do if [[ $(adb shell getprop sys.boot_completed | tr -d '\r') == 1 ]];then break;fi;sleep 2;done
test "$(adb shell getprop sys.boot_completed | tr -d '\r')" = 1
after=$(adb shell cat /proc/sys/kernel/random/boot_id)
test -n "$after" && test "$before" != "$after"
echo REBOOT_CHANGED
adb shell 'ls -l /dev/goldfish_address_space && ls /sys/bus/pci/drivers/goldfish_address_space/'
next=$(adb shell pidof surfaceflinger)
echo "SF $next"
adb shell /data/local/tmp/pixels
sleep 30
test -n "$next" && test "$next" = "$(adb shell pidof surfaceflinger)" || exit 1
echo REBOOT_SF_ENDPOINTS_OK
