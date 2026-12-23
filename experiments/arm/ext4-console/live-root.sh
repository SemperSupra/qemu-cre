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
apt-get -o APT::Architecture=armhf -o Dir::State::status=/empty \
  -o Dir::Cache::archives=/pkgs -o Acquire::Retries=2 \
  --download-only -y --no-install-recommends install \
  base-files base-passwd libc-bin bash dash coreutils systemd systemd-sysv \
  udev util-linux login libpam-systemd dbus kmod mount procps hostname
cd /pkgs
sha256sum *.deb > /out/evidence/packages.sha256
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
echo CRE_FINISHED
OBSERVER
cp /out/cre_live.ko /guest/
# ext4 starts at 4 MiB inside a 512 MiB file. MBR is written by the host.
truncate -s 512M /out/card.raw
mkfs.ext4 -q -F -b 4096 -L crearm -d /guest -U 8e33f49a-d7a0-4bfc-a0d4-67139d7622af \
    -E offset=4194304,lazy_itable_init=0,lazy_journal_init=0 /out/card.raw 130048
chown --reference=/out /out/card.raw
