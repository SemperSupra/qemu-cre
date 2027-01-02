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

adb root
timeout 60 adb wait-for-device
test "$(adb shell id -u | tr -d '\r')" = 0
boot=$(adb shell cat /proc/sys/kernel/random/boot_id)
old=$(adb shell pidof surfaceflinger)
test "$old" = "$first"
adb shell setprop ctl.restart surfaceflinger
for i in {1..120};do
 new=$(adb shell pidof surfaceflinger || true)
 if test -n "$new" && test "$new" != "$old" && adb shell service check SurfaceFlinger |grep -q ': found'; then break;fi
 sleep 1
done
test -n "$new" && test "$new" != "$old"
echo "RESTART $old $new"
for i in {1..12};do sleep 5;test "$new" = "$(adb shell pidof surfaceflinger)";adb shell service check SurfaceFlinger |grep ': found';done
test -n "$boot" && test "$boot" = "$(adb shell cat /proc/sys/kernel/random/boot_id)"
adb shell /data/local/tmp/pixels
adb shell dumpsys SurfaceFlinger |grep 'GLES:' >/tmp/renderer
cat /tmp/renderer
echo SF_RESTORE_OK