"""Stress workers, one per subsystem, each run in its own process.

Ported from ``cpucore.py`` / ``ramcore.py`` / ``stress_all.py``. Two things
differ from the CLI originals:

* Output goes through a :class:`~ramcore_gui.engine.protocol.Sink` instead of
  ``print``, because a windowed build has no stdout.
* Every loop also watches a shared ``stop`` event, so the GUI's Stop button
  unwinds workers cleanly (releasing GPU contexts and RAM) instead of killing
  them with ``terminate()``.

Every public worker is a module-level function: Windows uses the *spawn* start
method, so targets must be importable by name in the child.
"""

from __future__ import annotations

import ctypes
import os
import random
import time

from . import protocol as P
from .protocol import Sink

GB = 1024 ** 3
_ALLOC_CHUNK = 256 * 1024 * 1024  # 256 MB per allocation step
_REPORT_EVERY = 0.5               # seconds between throughput messages


def _running(stop, deadline) -> bool:
    """True while the run should continue."""
    if stop.is_set():
        return False
    return deadline is None or time.time() < deadline


def run_worker(queue, source: str, stop, deadline, *args) -> None:
    """Process entry point for every load.

    A single module-level function on purpose. Windows spawns children by
    pickling the target, and a closure (say, one returned by a decorator) is
    not picklable — every worker launch would fail with a PicklingError. So the
    crash guard lives here and dispatches on ``source`` instead.
    """
    sink = Sink(queue, source)
    impl = _IMPLEMENTATIONS.get(source)
    if impl is None:
        sink.status(P.FAILED, f"unknown load {source!r}")
        return
    try:
        impl(sink, stop, deadline, *args)
    except KeyboardInterrupt:
        pass
    except Exception as exc:  # noqa: BLE001
        sink.status(P.FAILED, f"{type(exc).__name__}: {exc}")
        sink.log(f"stopped unexpectedly: {exc}", P.ERROR)
    else:
        sink.status(P.DONE)


# ----------------------------------------------------------------- CPU ------

def cpu_worker(sink: Sink, stop, deadline) -> None:
    """Tight arithmetic loop that keeps one logical core pinned at 100%."""
    sink.status(P.RUNNING)
    x = 0.0
    ops = 0
    reported = time.time()
    while _running(stop, deadline):
        for i in range(1, 100000):
            x += i * i
            x %= 1_000_003
        ops += 100000
        now = time.time()
        if now - reported >= _REPORT_EVERY:
            sink.stat(ops, now - reported)
            ops = 0
            reported = now


# --------------------------------------------------------- GPU compute ------

_CL_SRC = """
__kernel void fma_burn(__global float *buf, const int iters) {
    int gid = get_global_id(0);
    float x = buf[gid];
    float a = x * 0.999f + 0.001f;
    for (int i = 0; i < iters; i++) {
        x = mad(x, a, 1.0f);   x = x - floor(x);
        a = mad(a, 1.000001f, 0.0001f); a = a - floor(a);
    }
    buf[gid] = x;
}
__kernel void trig_burn(__global float *buf, const int iters) {
    int gid = get_global_id(0);
    float x = buf[gid];
    for (int i = 0; i < iters; i++) {
        x = sin(x) * cos(x) + sqrt(fabs(x)) * 0.5f;
        x = x - floor(x);
    }
    buf[gid] = x;
}
__kernel void bw_burn(__global const float *src,
                      __global float *dst, const int stride) {
    int gid = get_global_id(0);
    float s = 0.0f;
    for (int k = 0; k < 8; k++) s += src[(gid + k * stride) & (stride - 1)];
    dst[gid] = s;
}
"""


def gpu_compute_worker(sink: Sink, stop, deadline) -> None:
    """Saturate GPU ALUs and memory via OpenCL: FMA, transcendental, bandwidth."""
    try:
        import numpy as np
        import pyopencl as cl
    except Exception as exc:  # noqa: BLE001
        sink.status(P.SKIPPED, "pyopencl / numpy not installed")
        sink.log(f"skipped — {exc}", P.WARN)
        return

    device = None
    for plat in cl.get_platforms():
        for dev in plat.get_devices():
            if dev.type & cl.device_type.GPU:
                device = dev
                break
        if device:
            break
    if device is None:
        sink.status(P.SKIPPED, "no OpenCL GPU device found")
        sink.log("skipped — no OpenCL-capable GPU found", P.WARN)
        return

    sink.log(f"using {device.name}")
    ctx = cl.Context([device])
    queue = cl.CommandQueue(ctx)
    prog = cl.Program(ctx, _CL_SRC).build()
    # Bind the kernels once. Reaching for prog.<name> inside the loop builds a
    # fresh kernel object every iteration — pyopencl warns about it, and the
    # overhead comes straight out of the load we are trying to apply.
    fma_kernel = cl.Kernel(prog, "fma_burn")
    trig_kernel = cl.Kernel(prog, "trig_burn")
    bw_kernel = cl.Kernel(prog, "bw_burn")

    n = 1 << 22            # 4M work items
    fma_iters = 2000
    trig_iters = 400
    buf_np = np.random.rand(n).astype(np.float32)
    mf = cl.mem_flags
    buf = cl.Buffer(ctx, mf.READ_WRITE | mf.COPY_HOST_PTR, hostbuf=buf_np)
    dst = cl.Buffer(ctx, mf.READ_WRITE, size=buf_np.nbytes)

    sink.status(P.RUNNING, device.name)
    reported = time.time()
    flops = 0.0
    while _running(stop, deadline):
        for _ in range(2):
            fma_kernel(queue, (n,), None, buf, np.int32(fma_iters))
            flops += n * fma_iters * 6.0
        trig_kernel(queue, (n,), None, buf, np.int32(trig_iters))
        flops += n * trig_iters * 8.0
        bw_kernel(queue, (n,), None, buf, dst, np.int32(n))
        queue.finish()
        now = time.time()
        if now - reported >= _REPORT_EVERY:
            sink.stat(flops, now - reported)
            flops = 0.0
            reported = now


# -------------------------------------------------------------- GPU 3D ------

_VERT_SRC = """
#version 330 core
layout(location = 0) in vec3 in_pos;
layout(location = 1) in vec3 in_normal;
uniform float u_time;
uniform int u_grid;      // instances per side
out vec3 v_normal;
out vec3 v_world;

mat3 rot(float a) {
    float c = cos(a), s = sin(a);
    return mat3(c, 0, s,  0, 1, 0,  -s, 0, c);
}
void main() {
    int id = gl_InstanceID;
    int gx = id % u_grid;
    int gy = (id / u_grid) % u_grid;
    float fx = float(gx) / float(u_grid) - 0.5;
    float fy = float(gy) / float(u_grid) - 0.5;
    mat3 r = rot(u_time + float(id) * 0.017);
    vec3 p = r * (in_pos * 0.35);
    vec3 world = p + vec3(fx * 6.0, fy * 6.0, sin(u_time + float(id)) * 0.5);
    v_normal = r * in_normal;
    v_world = world;
    // simple perspective-ish projection into clip space
    vec3 eye = world - vec3(0.0, 0.0, -8.0);
    gl_Position = vec4(eye.xy, eye.z * 0.1, -eye.z * 0.25);
}
"""

# Heavy fragment shader: fbm noise loop => lots of ALU work per pixel.
_FRAG_SRC = """
#version 330 core
in vec3 v_normal;
in vec3 v_world;
uniform float u_time;
uniform int u_frag_iters;
out vec4 frag;

float hash(vec3 p) {
    p = fract(p * 0.3183099 + 0.1);
    p *= 17.0;
    return fract(p.x * p.y * p.z * (p.x + p.y + p.z));
}
float noise(vec3 x) {
    vec3 i = floor(x); vec3 f = fract(x);
    f = f * f * (3.0 - 2.0 * f);
    return mix(mix(mix(hash(i + vec3(0,0,0)), hash(i + vec3(1,0,0)), f.x),
                   mix(hash(i + vec3(0,1,0)), hash(i + vec3(1,1,0)), f.x), f.y),
               mix(mix(hash(i + vec3(0,0,1)), hash(i + vec3(1,0,1)), f.x),
                   mix(hash(i + vec3(0,1,1)), hash(i + vec3(1,1,1)), f.x), f.y), f.z);
}
void main() {
    vec3 n = normalize(v_normal);
    vec3 l = normalize(vec3(0.4, 0.8, 0.5));
    float diff = max(dot(n, l), 0.0);
    float acc = 0.0;
    float amp = 0.5;
    vec3 q = v_world * 3.0 + u_time;
    for (int i = 0; i < u_frag_iters; i++) {
        acc += amp * noise(q);
        q = q * 2.03 + vec3(1.7, 9.2, 3.3);
        amp *= 0.5;
    }
    vec3 col = mix(vec3(0.1, 0.2, 0.4), vec3(1.0, 0.6, 0.2), acc);
    frag = vec4(col * (0.2 + diff), 1.0);
}
"""

# Cube: 36 verts, interleaved position + normal.
_CUBE = [
    # +Z
    -1, -1, 1, 0, 0, 1,   1, -1, 1, 0, 0, 1,   1, 1, 1, 0, 0, 1,
    -1, -1, 1, 0, 0, 1,   1, 1, 1, 0, 0, 1,   -1, 1, 1, 0, 0, 1,
    # -Z
    -1, -1, -1, 0, 0, -1,  -1, 1, -1, 0, 0, -1,   1, 1, -1, 0, 0, -1,
    -1, -1, -1, 0, 0, -1,   1, 1, -1, 0, 0, -1,   1, -1, -1, 0, 0, -1,
    # +X
    1, -1, -1, 1, 0, 0,   1, 1, -1, 1, 0, 0,   1, 1, 1, 1, 0, 0,
    1, -1, -1, 1, 0, 0,   1, 1, 1, 1, 0, 0,   1, -1, 1, 1, 0, 0,
    # -X
    -1, -1, -1, -1, 0, 0,  -1, -1, 1, -1, 0, 0,  -1, 1, 1, -1, 0, 0,
    -1, -1, -1, -1, 0, 0,  -1, 1, 1, -1, 0, 0,  -1, 1, -1, -1, 0, 0,
    # +Y
    -1, 1, -1, 0, 1, 0,  -1, 1, 1, 0, 1, 0,   1, 1, 1, 0, 1, 0,
    -1, 1, -1, 0, 1, 0,   1, 1, 1, 0, 1, 0,   1, 1, -1, 0, 1, 0,
    # -Y
    -1, -1, -1, 0, -1, 0,   1, -1, -1, 0, -1, 0,   1, -1, 1, 0, -1, 0,
    -1, -1, -1, 0, -1, 0,   1, -1, 1, 0, -1, 0,  -1, -1, 1, 0, -1, 0,
]


def gpu_3d_worker(sink: Sink, stop, deadline, fb_size, instances, frag_iters) -> None:
    """Offscreen 3D pipeline: instanced spinning cubes + heavy fragment shader."""
    try:
        import numpy as np
        import glfw
        from OpenGL import GL
    except Exception as exc:  # noqa: BLE001
        sink.status(P.SKIPPED, "glfw / PyOpenGL not installed")
        sink.log(f"skipped — {exc}", P.WARN)
        return

    if not glfw.init():
        sink.status(P.SKIPPED, "GLFW init failed")
        sink.log("skipped — GLFW could not initialise", P.WARN)
        return

    win = None
    try:
        glfw.window_hint(glfw.VISIBLE, glfw.FALSE)
        glfw.window_hint(glfw.CONTEXT_VERSION_MAJOR, 3)
        glfw.window_hint(glfw.CONTEXT_VERSION_MINOR, 3)
        glfw.window_hint(glfw.OPENGL_PROFILE, glfw.OPENGL_CORE_PROFILE)
        win = glfw.create_window(64, 64, "ramcore-3d", None, None)
        if not win:
            sink.status(P.SKIPPED, "no OpenGL 3.3 core context")
            sink.log("skipped — could not create an OpenGL 3.3 context", P.WARN)
            return
        glfw.make_context_current(win)

        renderer = GL.glGetString(GL.GL_RENDERER)
        renderer = renderer.decode() if renderer else "unknown GPU"
        sink.log(f"using {renderer} — {fb_size}x{fb_size}, {instances} instances, "
                 f"{frag_iters} octaves")

        def compile_shader(src, kind):
            s = GL.glCreateShader(kind)
            GL.glShaderSource(s, src)
            GL.glCompileShader(s)
            if not GL.glGetShaderiv(s, GL.GL_COMPILE_STATUS):
                raise RuntimeError(GL.glGetShaderInfoLog(s).decode())
            return s

        prog = GL.glCreateProgram()
        GL.glAttachShader(prog, compile_shader(_VERT_SRC, GL.GL_VERTEX_SHADER))
        GL.glAttachShader(prog, compile_shader(_FRAG_SRC, GL.GL_FRAGMENT_SHADER))
        GL.glLinkProgram(prog)
        if not GL.glGetProgramiv(prog, GL.GL_LINK_STATUS):
            raise RuntimeError(GL.glGetProgramInfoLog(prog).decode())

        cube = np.array(_CUBE, dtype=np.float32)
        vao = GL.glGenVertexArrays(1)
        GL.glBindVertexArray(vao)
        vbo = GL.glGenBuffers(1)
        GL.glBindBuffer(GL.GL_ARRAY_BUFFER, vbo)
        GL.glBufferData(GL.GL_ARRAY_BUFFER, cube.nbytes, cube, GL.GL_STATIC_DRAW)
        stride = 6 * 4
        GL.glEnableVertexAttribArray(0)
        GL.glVertexAttribPointer(0, 3, GL.GL_FLOAT, GL.GL_FALSE, stride,
                                 GL.ctypes.c_void_p(0))
        GL.glEnableVertexAttribArray(1)
        GL.glVertexAttribPointer(1, 3, GL.GL_FLOAT, GL.GL_FALSE, stride,
                                 GL.ctypes.c_void_p(12))

        # Offscreen framebuffer: colour texture + depth renderbuffer.
        fbo = GL.glGenFramebuffers(1)
        GL.glBindFramebuffer(GL.GL_FRAMEBUFFER, fbo)
        tex = GL.glGenTextures(1)
        GL.glBindTexture(GL.GL_TEXTURE_2D, tex)
        GL.glTexImage2D(GL.GL_TEXTURE_2D, 0, GL.GL_RGBA8, fb_size, fb_size, 0,
                        GL.GL_RGBA, GL.GL_UNSIGNED_BYTE, None)
        GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MIN_FILTER, GL.GL_LINEAR)
        GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MAG_FILTER, GL.GL_LINEAR)
        GL.glFramebufferTexture2D(GL.GL_FRAMEBUFFER, GL.GL_COLOR_ATTACHMENT0,
                                  GL.GL_TEXTURE_2D, tex, 0)
        rbo = GL.glGenRenderbuffers(1)
        GL.glBindRenderbuffer(GL.GL_RENDERBUFFER, rbo)
        GL.glRenderbufferStorage(GL.GL_RENDERBUFFER, GL.GL_DEPTH_COMPONENT24,
                                 fb_size, fb_size)
        GL.glFramebufferRenderbuffer(GL.GL_FRAMEBUFFER, GL.GL_DEPTH_ATTACHMENT,
                                     GL.GL_RENDERBUFFER, rbo)
        if GL.glCheckFramebufferStatus(GL.GL_FRAMEBUFFER) != GL.GL_FRAMEBUFFER_COMPLETE:
            sink.status(P.SKIPPED, f"{fb_size}x{fb_size} framebuffer unsupported")
            sink.log(f"skipped — the GPU rejected a {fb_size}x{fb_size} "
                     f"framebuffer; try a smaller size", P.WARN)
            return

        GL.glViewport(0, 0, fb_size, fb_size)
        GL.glEnable(GL.GL_DEPTH_TEST)
        GL.glUseProgram(prog)
        loc_time = GL.glGetUniformLocation(prog, "u_time")
        loc_grid = GL.glGetUniformLocation(prog, "u_grid")
        loc_iters = GL.glGetUniformLocation(prog, "u_frag_iters")
        grid = max(1, int(instances ** 0.5))
        GL.glUniform1i(loc_grid, grid)
        GL.glUniform1i(loc_iters, frag_iters)

        sink.status(P.RUNNING, renderer)
        reported = start = time.time()
        frames = 0
        px_per_frame = float(fb_size) * fb_size
        while _running(stop, deadline):
            GL.glClearColor(0.0, 0.0, 0.05, 1.0)
            GL.glClear(GL.GL_COLOR_BUFFER_BIT | GL.GL_DEPTH_BUFFER_BIT)
            GL.glUniform1f(loc_time, time.time() - start)
            GL.glDrawArraysInstanced(GL.GL_TRIANGLES, 0, 36, grid * grid)
            GL.glFinish()
            frames += 1
            now = time.time()
            if now - reported >= _REPORT_EVERY:
                sink.stat(frames * px_per_frame, now - reported, frames)
                frames = 0
                reported = now
    finally:
        if win is not None:
            try:
                glfw.destroy_window(win)
            except Exception:  # noqa: BLE001
                pass
        glfw.terminate()


# ---------------------------------------------------- GPU decode (NVDEC) ----

def _frame_dims(frame):
    """Best-effort width/height across PyNvVideoCodec versions."""
    for wattr, hattr in (("width", "height"), ("Width", "Height"), ("W", "H")):
        w = getattr(frame, wattr, None)
        h = getattr(frame, hattr, None)
        if w and h:
            return int(w), int(h)
    return 0, 0


def gpu_decode_worker(sink: Sink, stop, deadline, video_path, gpu_id, worker_id) -> None:
    """Saturate the NVDEC hardware decoder by looping demux+decode of a file."""
    try:
        import PyNvVideoCodec as nvc
    except Exception as exc:  # noqa: BLE001
        sink.status(P.SKIPPED, "PyNvVideoCodec not installed")
        sink.log(f"skipped — {exc} (pip install pynvvideocodec, NVIDIA only)", P.WARN)
        return

    if not video_path or not os.path.isfile(video_path):
        sink.status(P.SKIPPED, "no video file selected")
        sink.log(f"skipped — video file not found: {video_path!r}", P.WARN)
        return

    def open_demuxer():
        return nvc.CreateDemuxer(filename=video_path)

    try:
        demuxer = open_demuxer()
    except Exception as exc:  # noqa: BLE001
        sink.status(P.FAILED, f"cannot open {os.path.basename(video_path)}")
        sink.log(f"failed to open '{video_path}': {exc}", P.ERROR)
        return

    try:
        decoder = nvc.CreateDecoder(gpuid=gpu_id,
                                    codec=demuxer.GetNvCodecId(),
                                    cudacontext=0,
                                    cudastream=0,
                                    usedevicememory=True)
    except Exception as exc:  # noqa: BLE001
        sink.status(P.FAILED, "decoder init failed")
        sink.log(f"decoder init failed on GPU {gpu_id}: {exc}", P.ERROR)
        return

    sink.log(f"worker {worker_id}: decoding "
             f"'{os.path.basename(video_path)}' on GPU {gpu_id} (looping)")
    sink.status(P.RUNNING, os.path.basename(video_path))

    reported = time.time()
    frames = 0
    pixels = 0
    w = h = 0
    while _running(stop, deadline):
        decoded_any = False
        for packet in demuxer:
            for frame in decoder.Decode(packet):
                decoded_any = True
                frames += 1
                if not w:
                    w, h = _frame_dims(frame)
                pixels += w * h
                now = time.time()
                if now - reported >= _REPORT_EVERY:
                    sink.stat(pixels, now - reported, frames)
                    frames = 0
                    pixels = 0
                    reported = now
            if not _running(stop, deadline):
                break
        if not _running(stop, deadline):
            break
        if not decoded_any:
            sink.log(f"worker {worker_id}: no frames decoded from "
                     f"'{os.path.basename(video_path)}'; stopping", P.WARN)
            break
        try:
            demuxer = open_demuxer()  # rewind by reopening the container
        except Exception as exc:  # noqa: BLE001
            sink.log(f"worker {worker_id}: failed to rewind: {exc}", P.ERROR)
            break


# -------------------------------------------------------------- Memory ------

def _available_ram_bytes():
    """Physically available RAM on Windows, or None if it cannot be read."""
    class MEMORYSTATUSEX(ctypes.Structure):
        _fields_ = [
            ("dwLength", ctypes.c_ulong),
            ("dwMemoryLoad", ctypes.c_ulong),
            ("ullTotalPhys", ctypes.c_ulonglong),
            ("ullAvailPhys", ctypes.c_ulonglong),
            ("ullTotalPageFile", ctypes.c_ulonglong),
            ("ullAvailPageFile", ctypes.c_ulonglong),
            ("ullTotalVirtual", ctypes.c_ulonglong),
            ("ullAvailVirtual", ctypes.c_ulonglong),
            ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
        ]

    try:
        stat = MEMORYSTATUSEX()
        stat.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat))
        return stat.ullAvailPhys
    except (AttributeError, OSError):
        return None


def ram_worker(sink: Sink, stop, deadline, min_gb, max_gb, hold) -> None:
    """Repeatedly claim a random amount of RAM, hold it resident, release it."""
    if min_gb > max_gb:
        min_gb, max_gb = max_gb, min_gb

    sink.status(P.RUNNING, f"{min_gb:.1f}–{max_gb:.1f} GB, {hold:.0f}s hold")
    cycle = 0
    blocks: list[bytearray] = []
    try:
        while _running(stop, deadline):
            cycle += 1
            target = int(random.uniform(min_gb, max_gb) * GB)

            avail = _available_ram_bytes()
            if avail is not None and target > avail:
                sink.log(f"cycle {cycle}: wanted {target / GB:.2f} GB but only "
                         f"{avail / GB:.2f} GB is free — capping to fit", P.WARN)
                target = int(avail * 0.95)

            sink.log(f"cycle {cycle}: allocating {target / GB:.2f} GB")
            allocated = 0
            try:
                while allocated < target and _running(stop, deadline):
                    size = min(_ALLOC_CHUNK, target - allocated)
                    block = bytearray(size)
                    # Touch every page so the OS actually backs it with RAM.
                    for i in range(0, size, 4096):
                        block[i] = 1
                    blocks.append(block)
                    allocated += size
                    sink.gauge(allocated / GB)
                    sink.stat(size, 0.0)   # bytes committed, for the rate chart
            except MemoryError:
                sink.log(f"cycle {cycle}: MemoryError at {allocated / GB:.2f} GB — "
                         f"backing off", P.WARN)

            if not _running(stop, deadline):
                break

            sink.log(f"cycle {cycle}: holding {allocated / GB:.2f} GB for {hold:.0f}s")
            held_until = time.time() + hold
            while time.time() < held_until and _running(stop, deadline):
                time.sleep(min(0.2, held_until - time.time()))

            blocks.clear()
            sink.gauge(0.0)
            sink.log(f"cycle {cycle}: released")
    finally:
        blocks.clear()
        sink.gauge(0.0)


# Declared last so every implementation above is already defined.
_IMPLEMENTATIONS = {
    P.CPU: cpu_worker,
    P.GPU_COMPUTE: gpu_compute_worker,
    P.GPU_3D: gpu_3d_worker,
    P.GPU_DECODE: gpu_decode_worker,
    P.RAM: ram_worker,
}

