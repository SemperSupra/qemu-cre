#!/bin/bash
# SPDX-License-Identifier: MIT
# Native disposable Debian builder, ARMHF download-only. No foreign scripts or guest execution.
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive LC_ALL=C
tool="$1"
case "$tool" in stress-ng|fio) ;; *) exit 2;; esac
test -f /.dockerenv && test -d /out
dpkg --add-architecture armhf
apt-get update -qq
mkdir /base
touch /empty
aptcache=(apt-cache -o APT::Architecture=armhf)
"${aptcache[@]}" policy "$tool:armhf" | tee /out/policy.txt
version=$("${aptcache[@]}" policy "$tool:armhf" | awk '/Candidate:/ {print $2; exit}')
test -n "$version" && test "$version" != "(none)"
printf '%s\t%s\tarmhf\n' "$tool" "$version" > /out/candidate.tsv
base_names=(base-files base-passwd libc-bin bash dash coreutils systemd systemd-sysv udev util-linux login libpam-systemd dbus kmod mount procps hostname)
resolve() {
  local where="$1"; shift
  apt-get -o APT::Architecture=armhf -o Dir::State::status=/empty -o "Dir::Cache::archives=$where" -o Acquire::Retries=2 --download-only -y --no-install-recommends install "${base_names[@]}" "$@"
}
resolve /base > /out/base-resolution.log 2>&1
# Derive selected closure in a fresh cache, under the same apt list state.
mkdir /selected
resolve /selected "$tool:armhf=$version" > /out/selected-resolution.log 2>&1
inventory() {
  local where="$1" prefix="$2"
  (
    cd "$where"
    for f in *.deb; do
      n=$(dpkg-deb -f "$f" Package)
      v=$(dpkg-deb -f "$f" Version)
      a=$(dpkg-deb -f "$f" Architecture)
      k=$(dpkg-deb -f "$f" Installed-Size)
      case "$a" in armhf|all) ;; *) exit 3;; esac
      case "$k" in ""|*[!0-9]*) exit 4;; esac
      printf '%s\t%s\t%s\t%s\t%s\n' "$n" "$v" "$a" "$k" "$f"
    done | sort > "/out/$prefix.tsv"
    sha256sum *.deb > "/out/$prefix.sha256"
  )
}
inventory /base base
inventory /selected selected
# Require exact selected candidate metadata without executing any package.
awk -F '\t' -v tool="$tool" -v version="$version" '$1==tool && $2==version && $3=="armhf" {found++} END {exit found!=1}' /out/selected.tsv
cut -f1-3 /out/base.tsv | sort > /out/base.keys
cut -f1-3 /out/selected.tsv | sort > /out/selected.keys
comm -13 /out/base.keys /out/selected.keys > /out/added.keys
comm -23 /out/base.keys /out/selected.keys > /out/removed.keys
awk -F '\t' '{s+=$4} END {print s}' /out/base.tsv > /out/base-installed-kib.txt
awk -F '\t' '{s+=$4} END {print s}' /out/selected.tsv > /out/selected-installed-kib.txt
printf 'download-only; no foreign packages installed, no guest execution\n' > /out/scope.txt
dpkg --print-architecture > /out/builder-arch.txt
chown -R --reference=/out /out
