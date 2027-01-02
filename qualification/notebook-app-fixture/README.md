# Ordinary color-grid application qualification

This is a self-contained synthetic 8×8 color image fixture. It uses no private input, target, external assets, network or credentials. Public standard GHA tests the ordinary CPU reference and explicit CUDA availability control, and native browser headless/virtual-headed presentation as separate cells. A green browser cell with WebGL unavailable is only Canvas2D evidence. A reported GPU API, virtual Xvfb window, or PNG output is not physical acceleration, physical display or guest graphics evidence.

## Notebook operator (Colab or Kaggle) — only after native free-tier admission

1. Confirm current account quota, active sessions and provider permission using the existing owner-approved native notebook UI/launcher; no spend, top-up, new credentials or private inputs.
2. Place the exact reviewed `fixture.py` from this commit in the notebook's working directory. Record the source commit SHA and file digest. Do not copy secrets or project data.
3. In a notebook cell run `!python fixture.py compute --backend python --out ordinary_cpu` then `!python -O fixture.py verify --out ordinary_cpu`.
4. Display the emitted PNG with the normal notebook frontend: `from IPython.display import Image, display; display(Image(filename="ordinary_cpu/compute.png"))`. This is headed **notebook output**, not a native desktop.
5. For a separately admitted free GPU session only, run `!python fixture.py compute --backend cuda --out ordinary_cuda`. This uses the already-installed PyTorch CUDA API; it refuses fallback. Exit 2 is a bounded UNAVAILABLE result (preserve receipt); do not install drivers or provision more sessions to force a result. Exit 0 requires `!python -O fixture.py verify --out ordinary_cuda`. Preserve the original output directory, provider-native session identity and accelerator type, quota before/after and terminal/cleanup receipt.
6. Stop the runtime when complete. Do not serve applications, start a remote desktop, bypass the notebook UI, or use the service as a runner farm.

## Native browser comparison — standard Linux GHA only

Pinned Playwright 1.66.1 with the bundled Chromium. Headless mode and virtual-headed Xvfb mode use a local browser document and no external page. Both capture the literal Canvas2D and optional shader-rendered WebGL2 RGBA, PNG and screenshot. `verify` independently checks literal pixel bytes, hashes and expected case names. Record actual renderer as reported; never infer physical GPU or physical monitor. No notebook GUI remoting.

## Evidence contract

Expected image: top-left and bottom-right red, top-right and bottom-left green, alpha 255, 256 exact RGBA byte values. A PASS requires all applicable raw cases and SHA256 receipt checks. UNAVAILABLE is not a pass for the absent API. Do not compare performance, claim hardware, or infer Vulkan/Venus from compute or browser output. Native GPU graphics and external-memory compatibility require separate managed venue qualification. No provider launch is made by this fixture.
