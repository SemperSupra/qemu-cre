"""Tiny, original application color-grid fixture. No network, external data or targets."""
import argparse
import base64
import hashlib
import json
import os
import platform
import struct
import sys
import zlib
from pathlib import Path

SZ = 8

def digest(data):
    return hashlib.sha256(data).hexdigest()

def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")

def cpu_pixels():
    return bytes(c for y in range(SZ) for x in range(SZ)
                 for c in ((255,0,0,255) if (x//4+y//4)%2==0 else (0,255,0,255)))

def expected():
    # Independent fixed literal oracle; does not call either producer.
    red, green = bytes([255,0,0,255]), bytes([0,255,0,255])
    return (red*4+green*4)*4 + (green*4+red*4)*4

def png_bytes(raw):
    def chunk(tag, data):
        return struct.pack(">I",len(data))+tag+data+struct.pack(">I",zlib.crc32(tag+data))
    scan = b"".join(b"\0"+raw[i:i+SZ*4] for i in range(0,len(raw),SZ*4))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR",struct.pack(">2I5B",SZ,SZ,8,6,0,0,0))
            +chunk(b"IDAT",zlib.compress(scan))+chunk(b"IEND",b""))

def save_case(out, key, pixels):
    if len(pixels) != 256:
        raise ValueError(f"{key}: length")
    (out / (key+".rgba")).write_bytes(pixels)
    png = png_bytes(pixels)
    (out / (key+".png")).write_bytes(png)
    return dict(case=key, channel_count=len(pixels), mismatches=sum(a!=b for a,b in zip(pixels,expected())),
                rgba_sha256=digest(pixels), png_sha256=digest(png))

def compute(args):
    out=args.out; out.mkdir(parents=True,exist_ok=True)
    metadata=dict(backend=args.backend, architecture=platform.machine(),
                  os=platform.system(), python=platform.python_version(), logical_cpu=os.cpu_count())
    if args.backend == "python":
        raw=cpu_pixels()
    else:
        def blocked(reason):
            write_json(out/"receipt.json",dict(metadata,status="UNAVAILABLE",reason=reason))
            print(json.dumps(dict(metadata,status="UNAVAILABLE",reason=reason)))
            return 2
        try:
            import torch
        except ModuleNotFoundError:
            return blocked("PYTORCH_NOT_INSTALLED")
        metadata.update(torch_version=str(torch.__version__), torch_cuda_build=torch.version.cuda)
        if not torch.cuda.is_available():
            return blocked("CUDA_NOT_AVAILABLE")
        metadata["devices_available"]=torch.cuda.device_count()
        metadata["device_name"]=torch.cuda.get_device_name(0)
        device=torch.device("cuda:0")
        q=torch.arange(SZ,device=device,dtype=torch.int32)
        red=(q[:,None]//4+q[None,:]//4)%2==0
        r=red.to(dtype=torch.uint8)*255
        g=(~red).to(dtype=torch.uint8)*255
        rgba=torch.stack((r,g,torch.zeros_like(r),torch.full_like(r,255)),dim=-1)
        if rgba.device.type!="cuda":
            raise RuntimeError("CUDA placement lost")
        torch.cuda.synchronize(device)
        raw=bytes(rgba.cpu().reshape(-1).tolist())
    result=save_case(out,"compute",raw)
    status="PASS" if result["mismatches"]==0 else "FAIL"
    receipt=dict(metadata,status=status,results=[result])
    write_json(out/"receipt.json",receipt); print(json.dumps(receipt))
    return 0 if status=="PASS" else 1

BROWSER_JS = r"""
() => {
  const size=8;
  const canvas=document.getElementById("cpu");
  const ctx=canvas.getContext("2d");
  if (!ctx) throw Error("Canvas2D unavailable");
  for(let y=0;y<2;y++) for(let x=0;x<2;x++){
    ctx.fillStyle=(x+y)%2===0?"#ff0000":"#00ff00";
    ctx.fillRect(x*4,y*4,4,4);
  }
  const bytes=Array.from(ctx.getImageData(0,0,size,size).data);
  const target=document.getElementById("gl");
  const gl=target.getContext("webgl2",{preserveDrawingBuffer:true,antialias:false});
  if (!gl) return {canvas2d:bytes,webgl2:null,webgl_reason:"CONTEXT_UNAVAILABLE"};
  const compile=(type,source)=>{
    const sh=gl.createShader(type);
    gl.shaderSource(sh,source); gl.compileShader(sh);
    if(!gl.getShaderParameter(sh,gl.COMPILE_STATUS))throw Error(gl.getShaderInfoLog(sh));
    return sh;
  };
  const vs=compile(gl.VERTEX_SHADER,"#version 300 es\nvoid main(){ vec2 p[3]=vec2[3](vec2(-1.,-1.),vec2(3.,-1.),vec2(-1.,3.)); gl_Position=vec4(p[gl_VertexID],0.,1.); }");
  const fs=compile(gl.FRAGMENT_SHADER,"#version 300 es\nprecision highp float; out vec4 c; void main(){ int x=int(gl_FragCoord.x); int y=7-int(gl_FragCoord.y); c=((x/4+y/4)%2==0)?vec4(1.,0.,0.,1.):vec4(0.,1.,0.,1.); }");
  const p=gl.createProgram(); gl.attachShader(p,vs); gl.attachShader(p,fs); gl.linkProgram(p);
  if(!gl.getProgramParameter(p,gl.LINK_STATUS))throw Error(gl.getProgramInfoLog(p));
  gl.useProgram(p); gl.viewport(0,0,size,size); gl.disable(gl.DITHER);
  gl.drawArrays(gl.TRIANGLES,0,3); gl.finish();
  const raw=new Uint8Array(size*size*4); gl.readPixels(0,0,size,size,gl.RGBA,gl.UNSIGNED_BYTE,raw);
  if(gl.getError()!==gl.NO_ERROR)throw Error("webgl command error");
  const top=[]; for(let y=size-1;y>=0;y--)top.push(...raw.slice(y*size*4,(y+1)*size*4));
  const dbg=gl.getExtension("WEBGL_debug_renderer_info");
  return {canvas2d:bytes,webgl2:top,webgl_version:gl.getParameter(gl.VERSION),
          renderer:dbg?gl.getParameter(dbg.UNMASKED_RENDERER_WEBGL):gl.getParameter(gl.RENDERER)};
}
"""

def browser(args):
    from playwright.sync_api import sync_playwright
    out=args.out;out.mkdir(parents=True,exist_ok=True)
    with sync_playwright() as pw:
        browser=pw.chromium.launch(headless=args.mode=="headless")
        try:
            page=browser.new_page(viewport={"width":240,"height":120})
            page.set_content("""<!doctype html><meta charset="utf-8"><title>Color fixture</title>
            <style>canvas{width:96px;height:96px;image-rendering:pixelated}</style>
            <canvas id="cpu" width="8" height="8"></canvas>
            <canvas id="gl" width="8" height="8"></canvas>""")
            data=page.evaluate(BROWSER_JS)
            page.screenshot(path=str(out/"browser.png"))
            results=[save_case(out,"canvas2d",bytes(data["canvas2d"]))]
            if data["webgl2"] is not None:
                results.append(save_case(out,"webgl2",bytes(data["webgl2"])))
            status="PASS" if all(c["mismatches"]==0 for c in results) else "FAIL"
            receipt=dict(mode=args.mode, browser_version=browser.version, status=status,
                         webgl_status="EXERCISED" if data["webgl2"] is not None else "UNAVAILABLE",
                         renderer=data.get("renderer"), webgl_version=data.get("webgl_version"),
                         results=results, screenshot_sha256=digest((out/"browser.png").read_bytes()))
            write_json(out/"receipt.json",receipt);print(json.dumps(receipt))
            return 0 if status=="PASS" else 1
        finally:
            browser.close()

def verify(args):
    receipt=json.loads((args.out/"receipt.json").read_text())
    if receipt["status"]=="UNAVAILABLE":
        if not args.allow_unavailable or receipt.get("reason") not in {"PYTORCH_NOT_INSTALLED","CUDA_NOT_AVAILABLE"}:
            raise ValueError("unexpected unavailable")
        if (args.out/"compute.rgba").exists():raise ValueError("unavailable has output")
        print("INDEPENDENT_REFERENCE UNAVAILABLE as declared")
        return 0
    if receipt["status"]!="PASS":raise ValueError("candidate failed")
    need={"compute"} if "backend" in receipt else {"canvas2d"}
    if receipt.get("webgl_status")=="EXERCISED":need.add("webgl2")
    if len(receipt["results"])!=len(need) or {c["case"] for c in receipt["results"]}!=need:
        raise ValueError("wrong, missing or duplicate cases")
    for result in receipt["results"]:
        raw=(args.out/(result["case"]+".rgba")).read_bytes()
        png=(args.out/(result["case"]+".png")).read_bytes()
        if raw!=expected() or result["channel_count"]!=256 or result["mismatches"]!=0:
            raise ValueError("independent literal pixel mismatch")
        if digest(raw)!=result["rgba_sha256"] or digest(png)!=result["png_sha256"]:
            raise ValueError("digest mismatch")
        if png[:8]!=b"\x89PNG\r\n\x1a\n":raise ValueError("PNG magic")
    if "screenshot_sha256" in receipt and digest((args.out/"browser.png").read_bytes())!=receipt["screenshot_sha256"]:
        raise ValueError("screenshot digest")
    print("INDEPENDENT_REFERENCE PASS",sorted(need))
    return 0

def main():
    parser=argparse.ArgumentParser()
    sub=parser.add_subparsers(dest="action",required=True)
    c=sub.add_parser("compute");c.add_argument("--backend",choices=["python","cuda"],required=True)
    b=sub.add_parser("browser");b.add_argument("--mode",choices=["headless","virtual-headed"],required=True)
    v=sub.add_parser("verify");v.add_argument("--allow-unavailable",action="store_true")
    for p in (c,b,v):p.add_argument("--out",type=Path,required=True)
    args=parser.parse_args()
    return globals()[args.action](args)

if __name__=="__main__":
    sys.exit(main())
