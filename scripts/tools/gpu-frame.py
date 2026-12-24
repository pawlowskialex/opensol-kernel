#!/usr/bin/env python3
"""GPU smoke/timing probe for the DC-1 (no compiler needed on the device).

  gpu-frame.py [samples=60] [idle_ms=0] [layers=8]

Surfaceless EGL + GLES2 via ctypes. Each sample clears a 1200x1600 RGBA
offscreen framebuffer, draws eight alpha-blended fullscreen quads and waits
with glFinish(). Prints the renderer string, p50/p95/max sample times, and
checks a readback pixel so that a run proves the GPU really executed work.
Same workload as dc-1-pmos tools/performance/gpu-frame.c, so numbers compare.
Exit status 1 on any EGL/GL failure or a wrong pixel.
"""
import ctypes as C
import sys
import time

egl = C.CDLL("libEGL.so.1")
gl = C.CDLL("libGLESv2.so.2")
vp, i32, u32 = C.c_void_p, C.c_int32, C.c_uint32

EGL_PLATFORM_SURFACELESS_MESA = 0x31DD
EGL_SURFACE_TYPE, EGL_PBUFFER_BIT = 0x3033, 0x0001
EGL_RENDERABLE_TYPE, EGL_OPENGL_ES2_BIT = 0x3040, 0x0004
EGL_RED_SIZE, EGL_GREEN_SIZE, EGL_BLUE_SIZE = 0x3024, 0x3023, 0x3022
EGL_NONE, EGL_WIDTH, EGL_HEIGHT = 0x3038, 0x3057, 0x3056
EGL_OPENGL_ES_API, EGL_CONTEXT_CLIENT_VERSION = 0x30A0, 0x3098
GL_RENDERER, GL_VERSION = 0x1F01, 0x1F02
GL_TEXTURE_2D, GL_RGBA, GL_UNSIGNED_BYTE = 0x0DE1, 0x1908, 0x1401
GL_TEXTURE_MIN_FILTER, GL_TEXTURE_MAG_FILTER, GL_NEAREST = 0x2801, 0x2800, 0x2600
GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_FRAMEBUFFER_COMPLETE = 0x8D40, 0x8CE0, 0x8CD5
GL_VERTEX_SHADER, GL_FRAGMENT_SHADER = 0x8B31, 0x8B30
GL_COMPILE_STATUS, GL_LINK_STATUS = 0x8B81, 0x8B82
GL_FLOAT, GL_FALSE, GL_TRIANGLE_STRIP = 0x1406, 0, 0x0005
GL_BLEND, GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA = 0x0BE2, 0x0302, 0x0303
GL_COLOR_BUFFER_BIT, GL_NO_ERROR = 0x4000, 0

egl.eglGetProcAddress.restype = vp
for f in ("eglInitialize", "eglChooseConfig", "eglBindAPI", "eglMakeCurrent"):
    getattr(egl, f).restype = u32
for f in ("eglCreateContext", "eglCreatePbufferSurface"):
    getattr(egl, f).restype = vp
egl.eglInitialize.argtypes = [vp, vp, vp]
egl.eglChooseConfig.argtypes = [vp, vp, vp, i32, vp]
egl.eglCreateContext.argtypes = [vp, vp, vp, vp]
egl.eglCreatePbufferSurface.argtypes = [vp, vp, vp]
egl.eglMakeCurrent.argtypes = [vp, vp, vp, vp]
gl.glGetString.restype = C.c_char_p
gl.glCreateShader.restype = u32
gl.glCreateProgram.restype = u32
gl.glCheckFramebufferStatus.restype = u32
gl.glGetError.restype = u32
gl.glClearColor.argtypes = [C.c_float] * 4
gl.glVertexAttribPointer.argtypes = [u32, i32, u32, C.c_ubyte, i32, vp]


def fail(msg):
    print("FAIL:", msg)
    sys.exit(1)


def ints(*v):
    return (i32 * len(v))(*v)


def shader(kind, src):
    sid = gl.glCreateShader(kind)
    s = C.c_char_p(src.encode())
    gl.glShaderSource(sid, 1, C.byref(s), None)
    gl.glCompileShader(sid)
    ok = i32()
    gl.glGetShaderiv(sid, GL_COMPILE_STATUS, C.byref(ok))
    if not ok.value:
        fail("shader compilation")
    return sid


def main():
    samples = int(sys.argv[1]) if len(sys.argv) > 1 else 60
    idle = (int(sys.argv[2]) if len(sys.argv) > 2 else 0) / 1000
    layers = int(sys.argv[3]) if len(sys.argv) > 3 else 8
    getdpy = C.CFUNCTYPE(vp, u32, vp, vp)(egl.eglGetProcAddress(b"eglGetPlatformDisplayEXT"))
    dpy = getdpy(EGL_PLATFORM_SURFACELESS_MESA, None, None)
    if not dpy or not egl.eglInitialize(dpy, None, None):
        fail("surfaceless EGL")
    cfg, n = vp(), i32()
    if not egl.eglChooseConfig(dpy, ints(EGL_SURFACE_TYPE, EGL_PBUFFER_BIT, EGL_RENDERABLE_TYPE,
                                         EGL_OPENGL_ES2_BIT, EGL_RED_SIZE, 8, EGL_GREEN_SIZE, 8,
                                         EGL_BLUE_SIZE, 8, EGL_NONE),
                               C.byref(cfg), 1, C.byref(n)) or n.value != 1:
        fail("no GLES2 config")
    egl.eglBindAPI(EGL_OPENGL_ES_API)
    ctx = egl.eglCreateContext(dpy, cfg, None, ints(EGL_CONTEXT_CLIENT_VERSION, 2, EGL_NONE))
    surf = egl.eglCreatePbufferSurface(dpy, cfg, ints(EGL_WIDTH, 1, EGL_HEIGHT, 1, EGL_NONE))
    if not ctx or not surf or not egl.eglMakeCurrent(dpy, surf, surf, ctx):
        fail("context")
    print("renderer=%s\nversion=%s" % (gl.glGetString(GL_RENDERER).decode(),
                                       gl.glGetString(GL_VERSION).decode()))

    tex, fbo = u32(), u32()
    gl.glGenTextures(1, C.byref(tex))
    gl.glBindTexture(GL_TEXTURE_2D, tex)
    gl.glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST)
    gl.glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST)
    gl.glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, 1200, 1600, 0, GL_RGBA, GL_UNSIGNED_BYTE, None)
    gl.glGenFramebuffers(1, C.byref(fbo))
    gl.glBindFramebuffer(GL_FRAMEBUFFER, fbo)
    gl.glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, tex, 0)
    if gl.glCheckFramebufferStatus(GL_FRAMEBUFFER) != GL_FRAMEBUFFER_COMPLETE:
        fail("framebuffer incomplete")
    prog = gl.glCreateProgram()
    gl.glAttachShader(prog, shader(GL_VERTEX_SHADER,
        "attribute vec2 position; void main() { gl_Position = vec4(position, 0., 1.); }"))
    gl.glAttachShader(prog, shader(GL_FRAGMENT_SHADER,
        "precision mediump float; void main() { gl_FragColor = vec4(.2, .4, .6, .5); }"))
    gl.glBindAttribLocation(prog, 0, b"position")
    gl.glLinkProgram(prog)
    ok = i32()
    gl.glGetProgramiv(prog, GL_LINK_STATUS, C.byref(ok))
    if not ok.value:
        fail("program link")
    gl.glUseProgram(prog)
    verts = (C.c_float * 8)(-1, -1, 1, -1, -1, 1, 1, 1)
    gl.glVertexAttribPointer(0, 2, GL_FLOAT, GL_FALSE, 0, C.cast(verts, vp))
    gl.glEnableVertexAttribArray(0)
    gl.glViewport(0, 0, 1200, 1600)
    gl.glEnable(GL_BLEND)
    gl.glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)
    gl.glClearColor(0, 0, 0, 0)

    def frame():
        gl.glClear(GL_COLOR_BUFFER_BIT)
        for _ in range(layers):
            gl.glDrawArrays(GL_TRIANGLE_STRIP, 0, 4)
        gl.glFinish()
        if gl.glGetError() != GL_NO_ERROR:
            fail("GL error")

    for _ in range(10):
        frame()
    t = []
    for _ in range(samples):
        if idle:
            time.sleep(idle)
        t0 = time.perf_counter()
        frame()
        t.append((time.perf_counter() - t0) * 1000)
    px = (C.c_ubyte * 4)()
    gl.glReadPixels(600, 800, 1, 1, GL_RGBA, GL_UNSIGNED_BYTE, px)
    t.sort()
    print("layers=%d samples=%d idle_ms=%d p50=%.3f p95=%.3f max=%.3f ms" % (
        layers, samples, idle * 1000, t[len(t) // 2], t[min(len(t) - 1, int(len(t) * .95))], t[-1]))
    print("pixel=%s" % list(px))
    if not (45 <= px[0] <= 60 and 95 <= px[1] <= 110 and 145 <= px[2] <= 160):
        fail("readback pixel wrong")
    print("OK")


main()
