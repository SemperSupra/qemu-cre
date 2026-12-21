# SPDX-License-Identifier: MIT
"""Original, target-independent EGL/GLES graphics qualification fixture."""
import ctypes as C
import json
import os
from pathlib import Path
import subprocess
import sys
import hashlib

P, I, U, F, S = C.c_void_p, C.c_int, C.c_uint, C.c_float, C.c_char_p
WIDTH = HEIGHT = 32
def require(ok, message):
    if not ok:
        raise RuntimeError(message)
def bind(lib, name, result, *args):
    f = getattr(lib, name)
    f.restype, f.argtypes = result, list(args)
    return f
def worker(case, output):
    e, g = C.CDLL("libEGL.so.1"), C.CDLL("libGLESv2.so.2")
    proc = bind(e, "eglGetProcAddress", P, S)
    address = proc(b"eglGetPlatformDisplayEXT")
    require(address, "surfaceless display entry unavailable")
    display = C.CFUNCTYPE(P, U, P, P)(address)(0x31DD, None, None)
    init = bind(e, "eglInitialize", U, P, C.POINTER(I), C.POINTER(I))
    major, minor = I(), I()
    require(init(display, C.byref(major), C.byref(minor)), "eglInitialize")
    choose = bind(e, "eglChooseConfig", U, P, C.POINTER(I), C.POINTER(P), I, C.POINTER(I))
    api = bind(e, "eglBindAPI", U, U)
    pbuffer = bind(e, "eglCreatePbufferSurface", P, P, P, C.POINTER(I))
    create = bind(e, "eglCreateContext", P, P, P, P, C.POINTER(I))
    current = bind(e, "eglMakeCurrent", U, P, P, P, P)
    destroy_context = bind(e, "eglDestroyContext", U, P, P)
    destroy_surface = bind(e, "eglDestroySurface", U, P, P)
    terminate = bind(e, "eglTerminate", U, P)
    context = surface = None
    data = {}
    try:
        require(api(0x30A0), "eglBindAPI")
        attrs = (I*15)(0x3033,1,0x3040,4,0x3024,8,0x3023,8,0x3022,8,0x3021,8,0x3031,0,0x3038)
        config, count = P(), I()
        require(choose(display, attrs, C.byref(config), 1, C.byref(count)) and count.value, "eglChooseConfig")
        surface = pbuffer(display, config, (I*5)(0x3057,WIDTH,0x3056,HEIGHT,0x3038))
        context = create(display, config, None, (I*3)(0x3098,2,0x3038))
        require(surface and context and current(display,surface,surface,context), "create/make current")
        if case == "early_exit":
            print(json.dumps({"phase":"context_active","ordinary_process_exit":23}), flush=True)
            os._exit(23)
        gs = bind(g,"glGetString",S,U)
        err = bind(g,"glGetError",U)
        data = {"case":case,"egl_version":f"{major.value}.{minor.value}",
                "renderer":gs(0x1F01).decode(),"vendor":gs(0x1F00).decode(),
                "gl_version":gs(0x1F02).decode()}
        make_shader = bind(g,"glCreateShader",U,U)
        source = bind(g,"glShaderSource",None,U,I,C.POINTER(S),P)
        compile_shader = bind(g,"glCompileShader",None,U)
        shader_status = bind(g,"glGetShaderiv",None,U,U,C.POINTER(I))
        delete_shader = bind(g,"glDeleteShader",None,U)
        def shader(kind, code):
            handle = make_shader(kind)
            s = S(code)
            source(handle,1,C.byref(s),None)
            compile_shader(handle)
            status = I()
            shader_status(handle,0x8B81,C.byref(status))
            return handle,bool(status.value)
        if case == "invalid":
            bad, ok = shader(0x8B31,b"not a valid shader")
            delete_shader(bad)
            require(not ok, "invalid shader accepted")
            bind(g,"glEnable",None,U)(0xFFFFFFFF)
            require(err() == 0x0500 and err() == 0, "invalid enum did not recover")
            data.update(invalid_shader_rejected=True, invalid_enum_reported_and_cleared=True)
        v,vok=shader(0x8B31,b"attribute vec2 pos; void main(){gl_Position=vec4(pos,0.0,1.0);}")
        f,fok=shader(0x8B30,b"precision mediump float; void main(){gl_FragColor=vec4(1.0,0.0,0.0,1.0);}")
        require(vok and fok,"valid shader compilation")
        program = bind(g,"glCreateProgram",U)()
        attach = bind(g,"glAttachShader",None,U,U)
        attach(program,v); attach(program,f)
        bind(g,"glBindAttribLocation",None,U,U,S)(program,0,b"pos")
        bind(g,"glLinkProgram",None,U)(program)
        linked=I(); bind(g,"glGetProgramiv",None,U,U,C.POINTER(I))(program,0x8B82,C.byref(linked))
        require(linked.value,"program link")
        use=bind(g,"glUseProgram",None,U)
        use(program)
        bind(g,"glViewport",None,I,I,I,I)(0,0,WIDTH,HEIGHT)
        bind(g,"glDisable",None,U)(0x0BD0)
        bind(g,"glClearColor",None,F,F,F,F)(0,0,1,1)
        bind(g,"glClear",None,U)(0x4000)
        verts=(F*12)(-.5,-.5,.5,-.5,.5,.5,-.5,-.5,.5,.5,-.5,.5)
        bind(g,"glVertexAttribPointer",None,U,I,U,U,I,P)(0,2,0x1406,0,0,C.cast(verts,P))
        bind(g,"glEnableVertexAttribArray",None,U)(0)
        bind(g,"glDrawArrays",None,U,I,I)(4,0,6)
        bind(g,"glFinish",None)()
        pixel=(C.c_ubyte*(WIDTH*HEIGHT*4))()
        bind(g,"glReadPixels",None,I,I,I,I,U,U,P)(0,0,WIDTH,HEIGHT,0x1908,0x1401,pixel)
        require(err()==0,"draw/readback")
        Path(output).write_bytes(bytes(pixel))
        data["rgba_sha256"]=hashlib.sha256(bytes(pixel)).hexdigest()
        use(0)
        bind(g,"glDeleteProgram",None,U)(program)
        delete_shader(v); delete_shader(f)
    finally:
        if context and surface:
            require(current(display,None,None,None),"unbind")
        if context:
            require(destroy_context(display,context),"destroy context")
        if surface:
            require(destroy_surface(display,surface),"destroy surface")
        require(terminate(display),"terminate EGL")
    data["cleanup"]="context_surface_display_retired"
    print(json.dumps(data,sort_keys=True),flush=True)
def main(batch, output):
    out=Path(output)
    out.mkdir(parents=True,exist_ok=False)
    cases=["normal"]*3 if batch=="A" else ["normal","invalid","early_exit","normal"]
    entries=[]
    for i,case in enumerate(cases):
        sample=out/f"{i:02d}.rgba"
        command=[sys.executable,str(Path(__file__).resolve()),"worker",case,str(sample)]
        p=subprocess.run(command,capture_output=True,text=True,timeout=25)
        (out/f"{i:02d}.stderr").write_text(p.stderr)
        expected=23 if case=="early_exit" else 0
        require(p.returncode==expected,f"worker {i} exit {p.returncode}, expected {expected}: {p.stderr}")
        rec=json.loads(p.stdout)
        entries.append({"case":case,"exit":p.returncode,"worker":rec,"image":sample.name if sample.exists() else None})
    (out/"receipt.json").write_text(json.dumps({"batch":batch,"entries":entries,
        "scope":"original offscreen desktop EGL/GLES; ordinary application lifecycle, not GPU reset or target fidelity"},indent=2,sort_keys=True)+"\n")
    print(f"{batch}: {len(entries)} worker outcomes recorded")
if __name__=="__main__":
    if len(sys.argv)==4 and sys.argv[1]=="worker":
        worker(sys.argv[2],sys.argv[3])
    elif len(sys.argv)==3 and sys.argv[1] in ("A","C"):
        main(sys.argv[1],sys.argv[2])
    else:
        sys.exit("usage: probe.py A|C OUTPUT_DIRECTORY")
