#!/bin/sh
# SPDX-License-Identifier: MIT
set -eu
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
cd "$(dirname "$0")"
sed -n '/^irq_snapshot()/,/^)/p' pi8b-tail-root.sh | sed 's@/proc/interrupts@"$tmp/ints"@' > "$tmp/sampler"
printf '%s\n' ' 62: 1 2 3 4 ARMCTRL-level 52 Edge DMA IRQ' 'Err: 0' > "$tmp/ints"
. "$tmp/sampler"
d="$tmp/work"
mkdir "$d"
touch "$d/stop"
irq_snapshot BEFORE direct > "$tmp/out"
test "$d" = "$tmp/work"
test -e "$d/stop"
grep -Fx 'CRE_R5_IRQ_BEFORE kind=direct 62: 1 2 3 4 ARMCTRL-level 52 Edge DMA IRQ' "$tmp/out"
