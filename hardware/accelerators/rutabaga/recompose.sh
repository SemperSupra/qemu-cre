set -euo pipefail
export PATH="$ANDROID_HOME/emulator:$ANDROID_HOME/platform-tools:$ANDROID_HOME/cmdline-tools/latest/bin:$PATH"
test -c /dev/kvm
sudo chown "$USER" /dev/kvm
sudo apt-get update -qq
sudo apt-get install -y --no-install-recommends python3-pil libpulse0 libnss3 libxcomposite1 libxdamage1 libxrandr2 libxi6 libxkbcommon0 libxkbcommon-x11-0 libxcb-cursor0 libgl1 libasound2t64 >/tmp/deps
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
compiler=$(find "$ANDROID_HOME/ndk" -name "$arch"-linux-android34-clang |sort -V|tail -1)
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
test "$(adb shell getprop sys.boot_completed | tr -d '\r')" = 1
set -euo pipefail
d=hardware/accelerators/rutabaga
b=$(find "$ANDROID_HOME/build-tools" -name aapt |sort -V|tail -1)
export PATH="$(dirname "$b"):$PATH"
jar=$(find "$ANDROID_HOME/platforms" -name android.jar |sort -V|tail -1)
mkdir -p tmp/classes tmp/lib/"$abi"
cat >tmp/AndroidManifest.xml <<'EOF'
<manifest xmlns:android="http://schemas.android.com/apk/res/android" package="org.cre.probe">
<uses-sdk android:minSdkVersion="29" android:targetSdkVersion="34"/>
<application android:theme="@android:style/Theme.Material.NoActionBar"><activity android:name=".Main" android:exported="true"/></application></manifest>
EOF
cat >tmp/Main.java <<'EOF'
package org.cre.probe;
import android.view.*;
public class Main extends android.app.Activity implements SurfaceHolder.Callback {
 static {System.loadLibrary("render");}
 native void render(Surface s,int green);
 public void onCreate(android.os.Bundle b){super.onCreate(b); SurfaceView v=new SurfaceView(this);v.getHolder().addCallback(this);setContentView(v);}
 public void surfaceCreated(SurfaceHolder h){}
 public void surfaceDestroyed(SurfaceHolder h){}
 public void surfaceChanged(SurfaceHolder h,int f,int w,int height){render(h.getSurface(),getIntent().getIntExtra("green",0));}
}
EOF
"$compiler" -fPIC -shared "$d/render.c" -o tmp/lib/"$abi"/librender.so -lEGL -lGLESv2 -landroid -llog
cd tmp
readelf -h lib/*/librender.so|grep Machine
javac -source 8 -target 8 -classpath "$jar" -d classes Main.java
d8 --min-api 29 --lib "$jar" --output . classes/org/cre/probe/Main.class
aapt package -f -M AndroidManifest.xml -I "$jar" -F raw.apk
aapt add raw.apk classes.dex lib/*/librender.so
zipalign -f 4 raw.apk aligned.apk
keytool -genkeypair -keystore test.jks -storepass android -keypass android -alias test -dname CN=Test -keyalg RSA -validity 2
apksigner sign --ks test.jks --ks-pass pass:android --out test.apk aligned.apk
adb shell uname -m
adb shell getprop ro.product.cpu.abilist
adb shell getprop ro.dalvik.vm.native.bridge
adb install test.apk
exercise(){
 adb logcat -c
adb shell input keyevent 82
sf=$(adb shell pidof surfaceflinger)
echo "SF $sf"
test -n "$sf"
for color in 0 1 0;do
 adb shell am start -W -S -n org.cre.probe/.Main --ei green "$color"
 sleep 4
 adb logcat -d -s CRE_PIXEL:I |tail -6
 adb exec-out screencap -p >frame.png
 python3 - "$color" <<'PY'
from PIL import Image
import sys
im=Image.open('frame.png').convert('RGB')
target=[(255,0,0),(0,255,0)][int(sys.argv[1])]
hits=sum(im.getpixel((im.width*x//10,im.height*y//10))==target for x in range(2,9) for y in range(2,9))
print("FRAME",sys.argv[1],hits,flush=True)
if hits!=49:raise SystemExit(1)
PY
 test "$sf" = "$(adb shell pidof surfaceflinger)"
done
for i in {1..12};do sleep 5;test "$sf" = "$(adb shell pidof surfaceflinger)";echo "LIVE $i $sf";done
adb logcat -d -s CRE_PIXEL:I > /tmp/cre
grep -F "RESULT ${abi%-v8a} 0 0 0" /tmp/cre
grep -F "RESULT ${abi%-v8a} 1 0 0" /tmp/cre
echo COMPOSE_OK
}
exercise
first=$sf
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

exercise
test "$sf" = "$new"
echo SAME_BOOT_RECOMPOSE_OK
