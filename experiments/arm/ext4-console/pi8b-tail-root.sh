#!/bin/bash
# SPDX-License-Identifier: MIT
# Runs only in the disposable, native Debian builder. No foreign maintainer
# scripts, mounts or host block devices. Only the image and manifest leave it.
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive LC_ALL=C
test -f /.dockerenv && test -d /out/evidence
dpkg --add-architecture armhf
apt-get update -qq
apt-get -y --no-install-recommends install e2fsprogs
mkdir /pkgs /guest
touch /empty
read -r tool version arch < /out/package-reference/candidate.tsv
case "$tool:$version:$arch" in fio:3.39-1:armhf|stress-ng:0.19.02-1:armhf) ;; *) exit 5;; esac
apt-get -o APT::Architecture=armhf -o Dir::State::status=/empty \
  -o Dir::Cache::archives=/pkgs -o Acquire::Retries=2 \
  --download-only -y --no-install-recommends install \
  base-files base-passwd libc-bin bash dash coreutils systemd systemd-sysv \
  udev util-linux login libpam-systemd dbus kmod mount procps hostname "$tool:armhf=$version"
cd /pkgs
sha256sum *.deb > /out/evidence/packages.sha256
cmp /out/package-reference/selected.sha256 /out/evidence/packages.sha256
cp /out/package-reference/candidate.tsv /out/evidence/benchmark-candidate.tsv
cp /out/package-reference/selected.sha256 /out/evidence/benchmark-preflight.sha256
for f in *.deb; do
    case "$(dpkg-deb -f "$f" Architecture)" in armhf|all) ;; *) exit 3;; esac
    dpkg-deb -x "$f" /guest
done
cd /guest
for p in bin sbin lib; do
    if ! test -L "$p"; then
        if test -d "$p"; then cp -a "$p/." "usr/$p/"; mv "$p" "/unmerged-$p"; fi
        ln -s "usr/$p" "$p"
    fi
done
mkdir -p dev proc sys run root tmp var/tmp etc/systemd/system/multi-user.target.wants
chmod 1777 tmp var/tmp
test -x usr/sbin/ldconfig
if test -d var/run && ! test -L var/run; then mv var/run /unused-run; fi
ln -sfn /run var/run
# Debian's merged bin and sbin tree
if ! test -L usr/sbin; then
    cp -an usr/sbin/. usr/bin/
    mv usr/sbin /unmerged-usrsbin
    ln -s bin usr/sbin
fi
test -x usr/sbin/ldconfig
test -x usr/lib/systemd/systemd
test -x usr/lib/systemd/system-generators/systemd-getty-generator
test -x usr/sbin/agetty
test -x usr/bin/dash
ln -sfn dash usr/bin/sh
ln -sfn ../lib/systemd/systemd usr/sbin/init
ln -sfn ../usr/lib/os-release etc/os-release
ln -sfn /usr/lib/systemd/system/multi-user.target etc/systemd/system/default.target
cp usr/share/base-passwd/passwd.master etc/passwd
cp usr/share/base-passwd/group.master etc/group
printf 'crearm\n' > etc/hostname
printf '%s\t%s\n' "$tool" "$version" > etc/cre-bench-tool
case "$PI_TAIL_ORDER" in warm-first|direct-first|cold-first|guest|trace) ;; *) exit 6;; esac
printf '%s\n' "$PI_TAIL_ORDER" > etc/cre-read-order
printf '%s\n' "$PI_TAIL_ORDER" > /out/evidence/read-order.txt
printf '/dev/mmcblk0p2 / ext4 defaults 0 0\n' > etc/fstab
# A fixed synthetic ID avoids interactive first-boot setup.
printf 'a8857990f6d541c69860144aa9a226fd\n' > etc/machine-id
# Preserve argv, environment and exit of the packaged generator. Only
# observe its output directories. Do not populate or remove unit links.
mkdir -p etc/systemd/system-generators
cat > etc/systemd/system-generators/systemd-getty-generator <<'GENERATOR'
#!/bin/sh
echo "CRE_GEN_BEGIN argc=$#" > /dev/console
/usr/lib/systemd/system-generators/systemd-getty-generator "$@"
rc=$?
links=0
for dir in "$@"; do
    for link in "$dir"/getty.target.wants/serial-getty@*.service; do
        if test -L "$link"; then
            links=$((links+1))
            echo "CRE_GEN_LINK ${link##*/}" > /dev/console
        fi
    done
done
echo "CRE_GEN_END rc=$rc links=$links" > /dev/console
exit "$rc"
GENERATOR
chmod 0755 etc/systemd/system-generators/systemd-getty-generator
cat > etc/systemd/system/cre-observe.service <<'UNIT'
[Unit]
Description=Read boot identity and generated serial unit names
After=basic.target
[Service]
Type=oneshot
TimeoutStartSec=1350
StandardOutput=null
ExecStart=/bin/sh /usr/lib/cre-observe
UNIT
ln -s ../cre-observe.service etc/systemd/system/multi-user.target.wants/cre-observe.service
cat > usr/lib/cre-observe <<'OBSERVER'
set -eu
exec > /dev/console
. /usr/lib/os-release
echo "CRE_ROOT id=$ID version=$VERSION_ID machine=$(uname -m)"
read -r active < /sys/class/tty/console/active
echo "CRE_ACTIVE $active"
n=0
for f in /sys/bus/sdio/devices/*; do
    if test -L "$f"; then
        n=$((n+1))
        echo "CRE_FN ${f##*/} $(cat "$f/class") $(cat "$f/vendor") $(cat "$f/device") $(cat "$f/modalias") $(readlink -f "$f")"
    fi
done
echo "CRE_FUNCTIONS $n"
for tty in ttyAMA0 ttyAMA1; do
    c=0
    s=0
    if test -c "/dev/$tty"; then c=1; fi
    if test -f "/sys/class/tty/$tty/dev"; then s=1; fi
    echo "CRE_TTY $tty dev=$c sys=$s"
done
for host in /sys/class/mmc_host/mmc*; do
    if test -L "$host"; then
        echo "CRE_MMC ${host##*/} $(readlink -f "$host")"
    fi
done
for child in /sys/bus/serial/devices/serial*/of_node/compatible; do
    if test -f "$child"; then
        echo "CRE_CHILD $child $(tr '\000' ' ' < "$child")"
    fi
done
for service in /run/systemd/generator*/getty.target.wants/serial-getty@*.service; do
    if test -L "$service"; then echo "CRE_UNIT ${service##*/}"; fi
done
echo CRE_OBSERVED
read -r boot < /proc/sys/kernel/random/boot_id
echo "CRE_BOOT $boot"
echo "CRE_KERNEL $(uname -r)"
printf "CRE_ROOT_BEFORE %s %s\n" "$(findmnt -n -o SOURCE,FSTYPE /)" "$(sha256sum /usr/lib/os-release | cut -d' ' -f1)"
insmod /cre_live.ko
read -r bootargs < /proc/cmdline
case " $bootargs " in
  *" crelate "*)
    test ! -L /sys/bus/sdio/devices/mmc1:1234:1/driver
    echo CRE_FIRST_UNBOUND
    sleep 10
    echo CRE_REPROBE
    rmmod cre_live
    insmod /cre_live.ko
    ;;
esac
printf "CRE_ROOT_AFTER %s %s\n" "$(findmnt -n -o SOURCE,FSTYPE /)" "$(sha256sum /usr/lib/os-release | cut -d' ' -f1)"
read -r after < /proc/sys/kernel/random/boot_id
echo "$after" > /var/lib/cre-live
sync
echo "CRE_AFTER $(cat /var/lib/cre-live)"
if test -L /sys/bus/sdio/devices/mmc1:1234:1/driver; then echo "CRE_BOUND $(readlink -f /sys/bus/sdio/devices/mmc1:1234:1/driver)"; else echo CRE_UNBOUND; fi
# Disposable synthetic guest: capability-first; do not claim absent hardware.
if test "$(cat /etc/cre-read-order)" = guest; then
  echo CRE_GUEST_PROBE_BEGIN
  while IFS= read -r line; do printf 'CRE_GUEST_IRQ_BEFORE %s\n' "$line"; done < /proc/interrupts
  echo CRE_GUEST_MODULE_ADMISSION_BEGIN
  for m in regmap-i2c i2c-bcm2835 lm75 i2c-dev; do
    f="/cre-modules/$m.ko"
    if test -r "$f"; then
      echo "CRE_GUEST_MODULE_INPUT $(sha256sum "$f")"
      if insmod "$f" 2>&1; then echo "CRE_GUEST_INSMOD $m rc=0"; else echo "CRE_GUEST_INSMOD $m rc=$?"; fi
    else echo "CRE_GUEST_MODULE_MISSING $m"; fi
  done
  echo CRE_GUEST_MODULE_ADMISSION_END
  echo CRE_GUEST_KCONFIG_BEGIN
  for k in /proc/config.gz /sys/module/i2c_bcm2835 /sys/module/i2c_dev /sys/bus/platform/drivers/i2c-bcm2835 /lib/modules/"$(uname -r)"; do
    if test -e "$k"; then echo "CRE_GUEST_KCONFIG_PRESENT $k"; else echo "CRE_GUEST_KCONFIG_ABSENT $k"; fi
  done
  for p in /sys/bus/platform/devices/*i2c* /sys/bus/platform/devices/*804000*; do
    test -e "$p" || continue
    echo "CRE_GUEST_PLATFORM $p"
    if test -L "$p/driver"; then echo "CRE_GUEST_PLATFORM_DRIVER $(readlink -f "$p/driver")"; else echo "CRE_GUEST_PLATFORM_UNBOUND $p"; fi
    if test -r "$p/modalias"; then echo "CRE_GUEST_PLATFORM_ALIAS $(cat "$p/modalias")"; fi
  done
  if command -v modprobe >/dev/null; then
    for m in i2c-bcm2835 i2c-dev lm75; do
      if modprobe "$m" 2>&1; then echo "CRE_GUEST_MODPROBE $m rc=0"; else echo "CRE_GUEST_MODPROBE $m rc=$?"; fi
    done
  else echo CRE_GUEST_MODPROBE_UNAVAILABLE; fi
  echo CRE_GUEST_KCONFIG_END
  found=0
  # Registered adapters are bus devices; i2c-adapter compatibility class may not exist.
  for p in /sys/bus/i2c/devices /sys/class/i2c-adapter /sys/class/i2c-dev; do
    if test -d "$p"; then
      echo "CRE_GUEST_I2C_DISCOVERY_PATH $p present"
      for x in "$p"/*; do test ! -e "$x" || echo "CRE_GUEST_I2C_DISCOVERY_ENTRY $x $(readlink -f "$x")"; done
    else echo "CRE_GUEST_I2C_DISCOVERY_PATH $p absent"; fi
  done
  for a in /sys/bus/i2c/devices/i2c-*; do
    test -e "$a" || continue
    echo "CRE_GUEST_I2C_ADAPTER $a $(cat "$a/name")"
    test -w "$a/new_device" || continue
    b=${a##*/i2c-}
    if printf 'tmp105 0x50\n' > "$a/new_device" 2>/dev/null; then
      dev="/sys/bus/i2c/devices/$b-0050"
      if test -L "$dev/driver"; then echo "CRE_GUEST_I2C_DRIVER $(readlink -f "$dev/driver")"; fi
      for f in "$dev"/hwmon/hwmon*/temp1_input; do
        test -r "$f" || continue
        if v1=$(cat "$f") && v2=$(cat "$f"); then
          case "$v1:$v2" in *[!0-9:-]*|:*) ;; *) echo "CRE_GUEST_I2C_READ path=$f first=$v1 second=$v2"; found=$((found+1));; esac
        fi
      done
      printf '0x50\n' > "$a/delete_device" 2>/dev/null || echo CRE_GUEST_I2C_CLEANUP_UNAVAILABLE
    else
      echo "CRE_GUEST_I2C_BIND_UNAVAILABLE $a"
    fi
    if printf "tmp105 0x51\n" > "$a/new_device" 2>/dev/null; then
      neg="/sys/bus/i2c/devices/$b-0051"
      negative=0
      for f in "$neg"/hwmon/hwmon*/temp1_input; do if test -r "$f" && cat "$f" >/dev/null 2>&1; then negative=$((negative+1)); fi; done
      echo "CRE_GUEST_I2C_ABSENT_ADDRESS_READ_COUNT $a count=$negative"
      printf "0x51\n" > "$a/delete_device" 2>/dev/null || echo CRE_GUEST_I2C_NEGATIVE_CLEANUP_UNAVAILABLE
    else echo "CRE_GUEST_I2C_ABSENT_ADDRESS_REJECTED $a"; fi
  done
  echo "CRE_GUEST_I2C_READ_COUNT $found"
  for d in /sys/class/dma/* /sys/bus/platform/drivers/*dma*; do test ! -e "$d" || echo "CRE_GUEST_DMA $d"; done
  while IFS= read -r line; do printf 'CRE_GUEST_IRQ_AFTER %s\n' "$line"; done < /proc/interrupts
  echo CRE_GUEST_PROBE_END
fi

# Admission-only guest smoke; all writes to ordinary disposable ext4 files.
read -r bench version < /etc/cre-bench-tool
echo "CRE_BENCH_BEGIN tool=$bench package=$version"
df -k / 
case "$bench:$version" in
  stress-ng:0.19.02-1)
    stress-ng --version 2>&1
    timeout 45 stress-ng --cpu 1 --timeout 5s --verify --metrics-brief 2>&1
    ;;
  fio:3.39-1)
    fio --version 2>&1
    test ! -e /var/tmp/cre-fio-smoke
    timeout 90 fio --name=cre-smoke --filename=/var/tmp/cre-fio-smoke --size=4m --bs=64k --rw=write --ioengine=sync --direct=0 --fdatasync=1 --verify=crc32c --do_verify=1 --verify_fatal=1 --output-format=json --output=/run/cre-fio-smoke.json 2>&1
    echo CRE_BENCH_JSON_BEGIN
    cat /run/cre-fio-smoke.json
    echo CRE_BENCH_JSON_END
    rm -f /var/tmp/cre-fio-smoke
    ;;
  *) exit 9 ;;
esac
echo "CRE_BENCH_DONE tool=$bench rc=0"
if test "$bench" = stress-ng; then echo "CRE_MEMORY_PROFILE vm=1 bytes=67108864 keep=1 verify=1 timeout_s=5"; else echo "CRE_FILE_PHASE_PROFILE ordinary_file=1 bytes=4194304 verify=crc32c"; fi
/bin/sh /usr/lib/cre-soak "$bench"
echo CRE_FINISHED
OBSERVER
cat > usr/lib/cre-soak <<'SOAK'
set -eu
# No assumed essential utilities in the package-extracted root.
read_mem() {
  while read -r key value unit rest; do
    if test "$key" = MemAvailable:; then
      case "$value" in ""|*[!0-9]*) return 1;; esac
      test "$unit" = kB && test "$value" -gt 0 || return 1
      printf '%s\n' "$value"
      return 0
    fi
  done < "$1"
  return 1
}
irq_snapshot() {
  while read -r irq a b c d controller line edge label; do
    case "$controller:$line:$label" in
      "ARMCTRL-level:50:DMA IRQ"|"ARMCTRL-level:52:DMA IRQ"|"ARMCTRL-level:88:mmc0")
        printf 'CRE_R5_IRQ_%s kind=%s %s %s %s %s %s %s %s %s %s\n' "$1" "$2" "$irq" "$a" "$b" "$c" "$d" "$controller" "$line" "$edge" "$label";;
    esac
  done < /proc/interrupts
}
read_disk() {
  while read -r major minor dev rest; do
    if test "$dev" = mmcblk0; then
      set -- $rest
      test "$#" -ge 11 || return 1
      for field do case "$field" in ""|*[!0-9]*) return 1;; esac; done
      printf '%s %s %s %s\n' "$major" "$minor" "$dev" "$rest"
      return 0
    fi
  done < "$1"
  return 1
}
mode="$1"
case "$mode" in stress-ng) limit=45;; fio) limit=12;; *) exit 2;; esac
d=/run/cre-soak
mkdir "$d"
file=/var/tmp/cre-soak-payload
test ! -e "$file"
pids=""
cleanup() {
  touch "$d/stop"
  for p in $pids; do wait "$p" || :; done
  rm -f "$file"
}
trap cleanup EXIT
worker() {
  w="$1"
  n=0
  while test ! -f "$d/stop" && test "$n" -lt 10000; do
    case "$mode" in
      stress-ng)
        timeout 45 stress-ng --vm 1 --vm-bytes 64M --vm-keep --timeout 5s --verify --metrics-brief > "$d/tool.log" 2>&1 || return 1
        case "$(cat "$d/tool.log")" in *'successful run completed'*) ;; *) return 1;; esac
        ;;
      fio)
        test ! -e "$file" || return 1
        {
          read -r up rest < /proc/uptime
          echo "CRE_PHASE_BEGIN name=write uptime=$up"
          timeout 90 fio --name=cre-cycle --filename="$file" --size=4m --bs=64k --rw=write --ioengine=sync --direct=0 --fdatasync=0 --verify=crc32c --do_verify=0 --verify_fatal=1 --output-format=terse || return 1
          read -r up rest < /proc/uptime
          echo "CRE_PHASE_END name=write uptime=$up"
          echo "CRE_PHASE_BEGIN name=sync uptime=$up"
          timeout 30 sync "$file" || return 1
          read -r up rest < /proc/uptime
          echo "CRE_PHASE_END name=sync uptime=$up"
          case "$(cat /etc/cre-read-order)" in warm-first) reads="warm direct cold";; direct-first) reads="direct cold warm";; cold-first) reads="cold warm direct";; guest) reads="warm direct";; trace) reads="cold warm direct";; *) return 1;; esac
          trdir=/sys/kernel/tracing
          tracing=0
          if test "$(cat /etc/cre-read-order)" = trace && test "$n" = 0; then
            echo CRE_R4_TRACE_CAPABILITY
            if ! test -w "$trdir/tracing_on"; then mount -t tracefs tracefs "$trdir" 2>/dev/null || :; fi
            if test -w "$trdir/tracing_on" && test -w "$trdir/trace_marker"; then
              echo 0 > "$trdir/tracing_on"
              echo nop > "$trdir/current_tracer" || :
              echo 256 > "$trdir/buffer_size_kb" || :
              echo mono > "$trdir/trace_clock" || :
              echo "CRE_R4_TRACE_CLOCK $(cat "$trdir/trace_clock")"
              echo > "$trdir/trace"
              count=0
              for event in block/block_rq_issue block/block_rq_complete mmc/mmc_request_start mmc/mmc_request_done; do
                if test -w "$trdir/events/$event/enable" && echo 1 > "$trdir/events/$event/enable"; then
                  echo "CRE_R4_EVENT_ENABLED $event"; count=$((count+1))
                else echo "CRE_R4_EVENT_ABSENT $event"; fi
              done
              if test "$count" -gt 0; then echo 1 > "$trdir/tracing_on"; tracing=1; else echo CRE_R4_TRACE_NO_EVENTS; fi
            else echo CRE_R4_TRACE_UNAVAILABLE; fi
          fi
          for kind in $reads; do
            case "$kind" in
              warm) timeout 30 cat "$file" >/dev/null || return 1; direct=0; invalidate=0;;
              direct) direct=1; invalidate=1;;
              cold) direct=0; invalidate=1;;
            esac
            read -r up rest < /proc/uptime
            echo "CRE_READ_BEGIN kind=$kind uptime=$up"
            if test "$tracing" = 1; then echo "CRE_R4_BEGIN $kind" > "$trdir/trace_marker"; fi
            irq_snapshot BEFORE "$kind"
            echo "CRE_READ_DISK_BEFORE kind=$kind $(read_disk /proc/diskstats)"
            read -r cpu < /proc/stat
            echo "CRE_R3_CPU_BEFORE kind=$kind $cpu"
            timeout 90 fio --name=cre-cycle --filename="$file" --size=4m --bs=64k --rw=write --ioengine=sync --direct="$direct" --invalidate="$invalidate" --fdatasync=0 --verify=crc32c --verify_only=1 --do_verify=1 --verify_fatal=1 --output-format=terse || return 1
            echo "CRE_READ_DISK_AFTER kind=$kind $(read_disk /proc/diskstats)"
            irq_snapshot AFTER "$kind"
            read -r cpu < /proc/stat
            echo "CRE_R3_CPU_AFTER kind=$kind $cpu"
            read -r up rest < /proc/uptime
            echo "CRE_READ_END kind=$kind uptime=$up"
            if test "$tracing" = 1; then echo "CRE_R4_END $kind" > "$trdir/trace_marker"; fi
          done
          if test "$tracing" = 1; then
            echo 0 > "$trdir/tracing_on"
            echo CRE_R4_TRACE_BEGIN
            head -c 200000 "$trdir/trace"
            echo
            echo CRE_R4_TRACE_END
            for event in block/block_rq_issue block/block_rq_complete mmc/mmc_request_start mmc/mmc_request_done; do if test -w "$trdir/events/$event/enable"; then echo 0 > "$trdir/events/$event/enable"; fi; done
          fi
        } > "$d/tool.log" 2>&1
        rm -f "$file"
        ;;
      *) return 1 ;;
    esac
    n=$((n+1))
    printf 'CRE_CYCLE_BEGIN tool=%s n=%s\n' "$mode" "$n"
    cat "$d/tool.log"
    printf 'CRE_CYCLE_DONE tool=%s n=%s rc=0\n' "$mode" "$n"
    printf '%s\n' "$n" > "$d/c$w.tmp"
    mv "$d/c$w.tmp" "$d/c$w"
  done
}
case "$mode" in
  stress-ng|fio) workers=1 ;;
  *) exit 2 ;;
esac
w=1
while test "$w" -le "$workers"; do
  (worker "$w" || { touch "$d/failed"; exit 1; }) &
  pids="$pids $!"
  w=$((w+1))
done
read -r boot < /proc/sys/kernel/random/boot_id
echo "CRE_SOAK_BEGIN mode=$mode boot=$boot"
i=0
while test "$i" -le "$limit"; do
  test ! -f "$d/failed"
  test -L /sys/bus/sdio/devices/mmc1:1234:1/driver
  read -r up rest < /proc/uptime
  ops=0
  w=1
  while test "$w" -le "$workers"; do
    if test -f "$d/c$w"; then read -r c < "$d/c$w"; ops=$((ops+c)); fi
    w=$((w+1))
  done
  mem=$(read_mem /proc/meminfo) || { echo CRE_SOAK_MEM_INVALID; exit 1; }
  printf 'CRE_SOAK_SAMPLE i=%s uptime=%s ops=%s bound=1 mem_kib=%s\n' "$i" "$up" "$ops" "$mem"
  read -r cpu < /proc/stat
  echo "CRE_SOAK_CPU i=$i $cpu"
  disk=$(read_disk /proc/diskstats) || { echo CRE_SOAK_DISK_INVALID; exit 1; }
  echo "CRE_SOAK_DISK i=$i $disk"
  for x in cpu memory io; do
    if test -r "/proc/pressure/$x"; then
      while read -r line; do echo "CRE_SOAK_PSI i=$i $x $line"; done < "/proc/pressure/$x"
    else
      echo "CRE_SOAK_PSI_UNAVAILABLE i=$i $x"
    fi
  done
  i=$((i+1))
  if test "$i" -le "$limit"; then sleep 20; fi
done
touch "$d/stop"
for p in $pids; do wait "$p"; done
pids=""
test ! -f "$d/failed"
if test "$mode" = filebuf; then timeout 30 sync "$file"; fi
read -r after < /proc/sys/kernel/random/boot_id
test "$boot" = "$after"
echo "CRE_SOAK_END mode=$mode boot=$after"
printf "CRE_SOAK_ROOT %s %s\n" "$(findmnt -n -o SOURCE,FSTYPE /)" "$(sha256sum /usr/lib/os-release | cut -d' ' -f1)"
SOAK
cp /out/cre_live.ko /guest/
if test -d /out/cre-modules; then cp -r /out/cre-modules /guest/cre-modules; fi
# ext4 starts at 4 MiB inside a 512 MiB file. MBR is written by the host.
truncate -s 512M /out/card.raw
mkfs.ext4 -q -F -b 4096 -L crearm -d /guest -U 8e33f49a-d7a0-4bfc-a0d4-67139d7622af \
    -E offset=4194304,lazy_itable_init=0,lazy_journal_init=0 /out/card.raw 130048
chown --reference=/out /out/card.raw
