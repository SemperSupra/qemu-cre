#!/usr/bin/env python3
"""Independent, synthetic integer-array parity smoke. No external inputs."""
import importlib.metadata
import json
import platform
import sys
import mlx.core as mx

def require(ok, label):
    if not ok:
        raise RuntimeError(label)

def count_reference(a, b):
    return sum(tuple(x) != tuple(y) for x, y in zip(a, b))

def count_mlx(a, b, device):
    mx.set_default_device(device)
    require(str(device).lower() in str(mx.default_device()).lower()
            or (device == mx.gpu and "gpu" in str(mx.default_device()).lower())
            or (device == mx.cpu and "cpu" in str(mx.default_device()).lower()),
            "device selection not observed")
    x = mx.array(a, dtype=mx.int32)
    y = mx.array(b, dtype=mx.int32)
    count = mx.sum(mx.any(x != y, axis=1).astype(mx.int32))
    mx.eval(count)
    return int(count.item()), str(mx.default_device())

def main():
    require(platform.machine() == "arm64", "expected Apple ARM64")
    require(importlib.metadata.version("mlx") == "0.32.4", "unexpected MLX")
    reference = [(i % 251, (i * 3) % 251, (i * 5) % 251) for i in range(4096)]
    one = list(reference)
    one[0] = (255, 255, 255)
    two = list(one)
    two[-1] = (255, 255, 255)
    rows = []
    for label, observed, expected in (("equal", reference, 0), ("one", one, 1), ("two", two, 2)):
        known = count_reference(reference, observed)
        cpu, cpu_device = count_mlx(reference, observed, mx.cpu)
        gpu, gpu_device = count_mlx(reference, observed, mx.gpu)
        require(known == expected == cpu == gpu, label + ": mismatch")
        rows.append(dict(case=label, expected=expected, python=known, mlx_cpu=cpu,
                         mlx_gpu=gpu, cpu_device=cpu_device, gpu_device=gpu_device))
    print(json.dumps(dict(schema="synthetic-integer-array-parity-v1",
          platform=platform.platform(), arch=platform.machine(),
          mlx=importlib.metadata.version("mlx"), array_items=4096, cases=rows,
          scope="small synthetic integer array correctness only; no rendering, performance or device fidelity"), sort_keys=True))
    return 0

if __name__ == "__main__":
    sys.exit(main())
