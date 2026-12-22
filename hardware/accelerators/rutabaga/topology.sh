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
"$q" -feature -Vulkan -verbose -show-kernel -accel off -avd test34 -no-window -no-audio -no-snapshot -no-boot-anim -gpu swiftshader -cores "$cores" -memory 3072 -qemu -machine virt -cpu "$cpu" -S -qmp unix:/tmp/cre.sock,server,nowait >/tmp/emulator.log 2>&1 &
emu=$!
finish(){
 kill "$emu" 2>/dev/null || true
 grep -aE '^\[ *[0-9]+\.[0-9]+\]' /tmp/emulator.log >out/serial || true
 grep -aE 'qemu-system-aarch64-headless:|FATAL|argv\[[0-9]+\] = "(-cpu|-machine|virt|max|cortex-a57)"' /tmp/emulator.log |cut -c1-180 >out/host || true
 tail -6 out/serial
}
trap finish EXIT
echo "REQUEST $cpu $cores"
python3 - <<'PY'
import socket,time,json
for _ in range(60):
 s=socket.socket(socket.AF_UNIX)
 try:s.connect('/tmp/cre.sock');break
 except OSError:s.close();time.sleep(1)
else:raise SystemExit('QMP unavailable')
s.settimeout(15)
f=s.makefile('rb')
print(f.readline())
def call(cmd,args={}):
 s.sendall((json.dumps(dict(execute=cmd,arguments=args))+'\n').encode())
 while True:
  obj=json.loads(f.readline())
  if 'event' not in obj:return obj
print(call('qmp_capabilities'))
for cmd in ['query-status','query-pci','query-cpus-fast','query-cpus']:
 obj=call(cmd)
 open('out/'+cmd,'w').write(json.dumps(obj,indent=2))
for item in ['info qtree','info cpus','info pci','info mtree']:
 obj=call('human-monitor-command',{'command-line':item})
 open('out/'+item.split()[1],'w').write(str(obj.get('return',obj)))
print(call('cont'))
time.sleep(25)
PY
grep -iE 'goldfish|virtio-gpu|ranchu|cortex-a57' out/qtree |head -35 || true
grep -q 'dev:' out/qtree
