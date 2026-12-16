#!/bin/bash
# SPDX-License-Identifier: MIT
set -euo pipefail
top=$PWD
here=$PWD/experiments/arm/ext4-console
export PYTHONDONTWRITEBYTECODE=1
if test "$1" = root; then
    cd work
    base=public.ecr.aws/docker/library/debian@sha256:8aa5a7bf5a1955bddbe7d74fcdd0b91ab30e74362a8b73af672b0481b35b44a0
    echo "$base" > evidence/builder.txt
    timeout 280 docker run --rm --cpus=2 --memory=2g --pids-limit=384 --mount "type=bind,source=$PWD,target=/out" -i "$base" bash -s < "$here/build-root.sh"
    timeout 590 python3 -u "$here/clock-root.py"
else
    for lane in control fixed; do
        for mode in empty route both; do
            d="$top/work/$lane-$mode"
            mkdir -p "$d/evidence"
            cd "$d"
            PATH="$top/bin/$lane:$PATH" timeout 145 python3 -u "$here/irq62.py" "$mode"
            if test "$mode" = both; then
                grep -E '^sdhci_|GPU irq #62 ' evidence/guest/stderr > irq.log
                mv irq.log evidence/guest/stderr
            fi
            mv evidence "$top/work/evidence/$lane-$mode"
        done
    done
    cd "$top/work"
    python3 "$here/clock-signal.py"
fi
