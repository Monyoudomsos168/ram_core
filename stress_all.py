"""
Combined CPU + GPU stress tester / capability reader.

Drives the whole chip hard for benchmarking / thermal / load testing, and can
dump every GPU capability it can read:

  * CPU  - all cores via multiprocessing (tight arithmetic loop)
  * GPU compute - OpenCL kernels: fused-multiply-add, transcendental math and
                  memory-bandwidth passes (via pyopencl)
  * GPU 3D      - a real offscreen OpenGL graphics pipeline: thousands of
                  instanced spinning cubes with a heavy fragment shader, drawn
                  into a large framebuffer (via glfw + PyOpenGL, no window)
  * GPU decode  - hardware video decode (NVDEC) via PyNvVideoCodec: repeatedly
                  demuxes + decodes a video file in a tight loop to saturate
                  the decoder engine (NVIDIA GPUs only)
  * Reader      - full OpenCL + OpenGL device/capability report

Live per-second throughput (FPS, MPix/s, GFLOP/s estimate) is printed while it
runs.

Requires: pyopencl, numpy, glfw, PyOpenGL
    pip install pyopencl numpy glfw PyOpenGL
Optional, for the GPU video-decode stress test (NVIDIA only):
    pip install pynvvideocodec

Usage:
    python stress_all.py                 # CPU + GPU compute + GPU 3D, until Ctrl+C
    python stress_all.py -t 30           # everything for 30 seconds
    python stress_all.py -w 4 -t 60      # 4 CPU workers + GPU for 60 seconds
    python stress_all.py --info          # just print the full GPU report and exit
    python stress_all.py --no-cpu        # GPU only
    python stress_all.py --no-gpu        # CPU only
    python stress_all.py --no-gpu-3d     # CPU + OpenCL compute only
    python stress_all.py --no-gpu-compute# CPU + 3D only
    python stress_all.py --fb 4096 --instances 16384   # heavier 3D load
    python stress_all.py --video clip.mp4                    # + NVDEC decode stress
    python stress_all.py --video clip.mp4 --decode-workers 4 # 4 parallel NVDEC sessions
    python stress_all.py --no-cpu --no-gpu-compute --no-gpu-3d --video clip.mp4  # decode only

Press Ctrl+C at any time to stop.

NOTE: An integrated GPU shares the chip/power/thermal budget with the CPU, so
running everything at 100% makes the machine hot and unresponsive. Use -t to
bound it.
"""

import argparse
import multiprocessing as mp
import os
import time


# ----------------------------- CPU -----------------------------

def _cpu_burn(stop_at, stats):
    """Tight arithmetic loop to keep one core at 100%."""
    x = 0.0
    reported = time.time()
    ops = 0
    while stop_at is None or time.time() < stop_at:
        for i in range(1, 100000):
            x += i * i
            x %= 1_000_003
        ops += 100000
        now = time.time()
        if now - reported >= 0.5:
            stats.put(("cpu", ops, now - reported))
            ops = 0
            reported = now
    return x


# --------------------------- GPU reader ------------------------

def _print_opencl_report():
    try:
        import pyopencl as cl
    except Exception as e:  # noqa: BLE001
        print(f"[OpenCL] pyopencl unavailable: {e}")
        return

    plats = cl.get_platforms()
    if not plats:
        print("[OpenCL] No platforms found.")
        return

    print("=" * 70)
    print("OpenCL")
    print("=" * 70)
    for pi, plat in enumerate(plats):
        print(f"Platform {pi}: {plat.name}  ({plat.vendor}, {plat.version})")
        for di, dev in enumerate(plat.get_devices()):
            dtype = cl.device_type.to_string(dev.type)
            def g(attr, default="?"):
                try:
                    return getattr(dev, attr)
                except Exception:  # noqa: BLE001
                    return default
            gmem = g("global_mem_size", 0)
            lmem = g("local_mem_size", 0)
            print(f"  Device {di}: {dev.name}  [{dtype}]")
            print(f"    Vendor / driver     : {g('vendor')} / {g('driver_version')}")
            print(f"    OpenCL C version    : {g('opencl_c_version')}")
            print(f"    Compute units       : {g('max_compute_units')}")
            print(f"    Max clock (MHz)     : {g('max_clock_frequency')}")
            print(f"    Max work-group size : {g('max_work_group_size')}")
            print(f"    Global memory       : {gmem / (1024**2):.0f} MiB")
            print(f"    Local memory        : {lmem / 1024:.0f} KiB")
            print(f"    Max mem alloc       : {g('max_mem_alloc_size', 0) / (1024**2):.0f} MiB")
            print(f"    Address bits        : {g('address_bits')}")
            exts = g("extensions", "") or ""
            ext_list = [e for e in exts.split() if e]
            print(f"    Extensions ({len(ext_list)}): {', '.join(ext_list[:6])}"
                  + (" ..." if len(ext_list) > 6 else ""))
    print()


def _print_opengl_report():
    try:
        import glfw
        from OpenGL import GL
    except Exception as e:  # noqa: BLE001
        print(f"[OpenGL] glfw/PyOpenGL unavailable: {e}")
        return

    if not glfw.init():
        print("[OpenGL] glfw init failed.")
        return
    try:
        glfw.window_hint(glfw.VISIBLE, glfw.FALSE)
        glfw.window_hint(glfw.CONTEXT_VERSION_MAJOR, 3)
        glfw.window_hint(glfw.CONTEXT_VERSION_MINOR, 3)
        glfw.window_hint(glfw.OPENGL_PROFILE, glfw.OPENGL_CORE_PROFILE)
        win = glfw.create_window(64, 64, "report", None, None)
        if not win:
            print("[OpenGL] context creation failed.")
            return
        glfw.make_context_current(win)

        def gs(enum):
            v = GL.glGetString(enum)
            return v.decode() if v else "?"

        def gi(enum):
            try:
                return int(GL.glGetIntegerv(enum))
            except Exception:  # noqa: BLE001
                return "?"

        print("=" * 70)
        print("OpenGL")
        print("=" * 70)
        print(f"  Vendor            : {gs(GL.GL_VENDOR)}")
        print(f"  Renderer          : {gs(GL.GL_RENDERER)}")
        print(f"  Version           : {gs(GL.GL_VERSION)}")
        print(f"  GLSL              : {gs(GL.GL_SHADING_LANGUAGE_VERSION)}")
        print(f"  Max texture size  : {gi(GL.GL_MAX_TEXTURE_SIZE)}")
        print(f"  Max 3D tex size   : {gi(GL.GL_MAX_3D_TEXTURE_SIZE)}")
        print(f"  Max renderbuffer  : {gi(GL.GL_MAX_RENDERBUFFER_SIZE)}")
        print(f"  Max vertex attribs: {gi(GL.GL_MAX_VERTEX_ATTRIBS)}")
        print(f"  Max color attach. : {gi(GL.GL_MAX_COLOR_ATTACHMENTS)}")
        try:
            n = gi(GL.GL_NUM_EXTENSIONS)
            print(f"  Extensions        : {n}")
        except Exception:  # noqa: BLE001
            pass
        print()
        glfw.destroy_window(win)
    finally:
        glfw.terminate()


def print_full_report():
    _print_opencl_report()
    _print_opengl_report()


# ------------------------- GPU compute -------------------------

def _gpu_compute_burn(stop_at, stats):
    """Saturate GPU ALUs and memory with OpenCL: FMA, transcendental, bandwidth."""
    import numpy as np
    import pyopencl as cl

    device = None
    for plat in cl.get_platforms():
        for dev in plat.get_devices():
            if dev.type & cl.device_type.GPU:
                device = dev
                break
        if device:
            break
    if device is None:
        print("[GPU-compute] No OpenCL GPU device found; skipping.")
        return

    print(f"[GPU-compute] Using: {device.name}")
    ctx = cl.Context([device])
    queue = cl.CommandQueue(ctx)

    src = """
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
    prog = cl.Program(ctx, src).build()

    n = 1 << 22            # 4M work items
    fma_iters = 2000
    trig_iters = 400
    buf_np = np.random.rand(n).astype(np.float32)
    mf = cl.mem_flags
    buf = cl.Buffer(ctx, mf.READ_WRITE | mf.COPY_HOST_PTR, hostbuf=buf_np)
    dst = cl.Buffer(ctx, mf.READ_WRITE, size=buf_np.nbytes)

    reported = time.time()
    flops = 0.0
    while stop_at is None or time.time() < stop_at:
        for _ in range(2):
            prog.fma_burn(queue, (n,), None, buf, np.int32(fma_iters))
            flops += n * fma_iters * 6.0
        prog.trig_burn(queue, (n,), None, buf, np.int32(trig_iters))
        flops += n * trig_iters * 8.0
        prog.bw_burn(queue, (n,), None, buf, dst, np.int32(n))
        queue.finish()
        now = time.time()
        if now - reported >= 0.5:
            stats.put(("gpu_compute", flops, now - reported))
            flops = 0.0
            reported = now


# ---------------------------- GPU 3D ---------------------------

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


def _gpu_3d_burn(stop_at, stats, fb_size, instances, frag_iters):
    """Offscreen 3D pipeline: instanced spinning cubes + heavy fragment shader."""
    import numpy as np
    import glfw
    from OpenGL import GL

    if not glfw.init():
        print("[GPU-3d] glfw init failed; skipping.")
        return
    glfw.window_hint(glfw.VISIBLE, glfw.FALSE)
    glfw.window_hint(glfw.CONTEXT_VERSION_MAJOR, 3)
    glfw.window_hint(glfw.CONTEXT_VERSION_MINOR, 3)
    glfw.window_hint(glfw.OPENGL_PROFILE, glfw.OPENGL_CORE_PROFILE)
    win = glfw.create_window(64, 64, "stress3d", None, None)
    if not win:
        glfw.terminate()
        print("[GPU-3d] context creation failed; skipping.")
        return
    glfw.make_context_current(win)
    print(f"[GPU-3d] Using: {GL.glGetString(GL.GL_RENDERER).decode()}  "
          f"(fb={fb_size}x{fb_size}, instances={instances}, frag_iters={frag_iters})")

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

    # Cube: 36 verts, position + normal.
    cube = np.array([
        # +Z
        -1,-1, 1, 0,0,1,  1,-1, 1, 0,0,1,  1, 1, 1, 0,0,1,
        -1,-1, 1, 0,0,1,  1, 1, 1, 0,0,1, -1, 1, 1, 0,0,1,
        # -Z
        -1,-1,-1, 0,0,-1, -1, 1,-1, 0,0,-1,  1, 1,-1, 0,0,-1,
        -1,-1,-1, 0,0,-1,  1, 1,-1, 0,0,-1,  1,-1,-1, 0,0,-1,
        # +X
         1,-1,-1, 1,0,0,   1, 1,-1, 1,0,0,   1, 1, 1, 1,0,0,
         1,-1,-1, 1,0,0,   1, 1, 1, 1,0,0,   1,-1, 1, 1,0,0,
        # -X
        -1,-1,-1,-1,0,0,  -1,-1, 1,-1,0,0,  -1, 1, 1,-1,0,0,
        -1,-1,-1,-1,0,0,  -1, 1, 1,-1,0,0,  -1, 1,-1,-1,0,0,
        # +Y
        -1, 1,-1, 0,1,0,  -1, 1, 1, 0,1,0,   1, 1, 1, 0,1,0,
        -1, 1,-1, 0,1,0,   1, 1, 1, 0,1,0,   1, 1,-1, 0,1,0,
        # -Y
        -1,-1,-1, 0,-1,0,  1,-1,-1, 0,-1,0,  1,-1, 1, 0,-1,0,
        -1,-1,-1, 0,-1,0,  1,-1, 1, 0,-1,0, -1,-1, 1, 0,-1,0,
    ], dtype=np.float32)

    vao = GL.glGenVertexArrays(1)
    GL.glBindVertexArray(vao)
    vbo = GL.glGenBuffers(1)
    GL.glBindBuffer(GL.GL_ARRAY_BUFFER, vbo)
    GL.glBufferData(GL.GL_ARRAY_BUFFER, cube.nbytes, cube, GL.GL_STATIC_DRAW)
    stride = 6 * 4
    GL.glEnableVertexAttribArray(0)
    GL.glVertexAttribPointer(0, 3, GL.GL_FLOAT, GL.GL_FALSE, stride, GL.ctypes.c_void_p(0))
    GL.glEnableVertexAttribArray(1)
    GL.glVertexAttribPointer(1, 3, GL.GL_FLOAT, GL.GL_FALSE, stride, GL.ctypes.c_void_p(12))

    # Offscreen framebuffer with a color texture + depth renderbuffer.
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
    GL.glRenderbufferStorage(GL.GL_RENDERBUFFER, GL.GL_DEPTH_COMPONENT24, fb_size, fb_size)
    GL.glFramebufferRenderbuffer(GL.GL_FRAMEBUFFER, GL.GL_DEPTH_ATTACHMENT,
                                 GL.GL_RENDERBUFFER, rbo)
    if GL.glCheckFramebufferStatus(GL.GL_FRAMEBUFFER) != GL.GL_FRAMEBUFFER_COMPLETE:
        print("[GPU-3d] framebuffer incomplete; skipping.")
        glfw.terminate()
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

    reported = time.time()
    start = reported
    frames = 0
    px_per_frame = float(fb_size) * fb_size
    while stop_at is None or time.time() < stop_at:
        GL.glClearColor(0.0, 0.0, 0.05, 1.0)
        GL.glClear(GL.GL_COLOR_BUFFER_BIT | GL.GL_DEPTH_BUFFER_BIT)
        GL.glUniform1f(loc_time, time.time() - start)
        GL.glDrawArraysInstanced(GL.GL_TRIANGLES, 0, 36, grid * grid)
        GL.glFinish()
        frames += 1
        now = time.time()
        if now - reported >= 0.5:
            stats.put(("gpu_3d", frames * px_per_frame, now - reported, frames))
            frames = 0
            reported = now
    glfw.terminate()


# -------------------------- GPU decode (NVDEC) ------------------

def _frame_dims(frame):
    """Best-effort width/height extraction across PyNvVideoCodec versions."""
    for wattr, hattr in (("width", "height"), ("Width", "Height"),
                         ("W", "H")):
        w = getattr(frame, wattr, None)
        h = getattr(frame, hattr, None)
        if w and h:
            return int(w), int(h)
    return 0, 0


def _gpu_decode_burn(stop_at, stats, video_path, gpu_id, worker_id):
    """Saturate the NVDEC hardware decoder by looping demux+decode of a file."""
    try:
        import PyNvVideoCodec as nvc
    except Exception as e:  # noqa: BLE001
        print(f"[GPU-decode #{worker_id}] PyNvVideoCodec unavailable: {e}")
        return

    def open_demuxer():
        return nvc.CreateDemuxer(filename=video_path)

    try:
        demuxer = open_demuxer()
    except Exception as e:  # noqa: BLE001
        print(f"[GPU-decode #{worker_id}] failed to open '{video_path}': {e}")
        return

    try:
        decoder = nvc.CreateDecoder(gpuid=gpu_id,
                                    codec=demuxer.GetNvCodecId(),
                                    cudacontext=0,
                                    cudastream=0,
                                    usedevicememory=True)
    except Exception as e:  # noqa: BLE001
        print(f"[GPU-decode #{worker_id}] decoder init failed: {e}")
        return

    print(f"[GPU-decode #{worker_id}] Decoding '{os.path.basename(video_path)}' "
          f"on GPU {gpu_id} (looping).")

    reported = time.time()
    frames = 0
    pixels = 0
    w = h = 0
    loops = 0
    while stop_at is None or time.time() < stop_at:
        decoded_any = False
        for packet in demuxer:
            for frame in decoder.Decode(packet):
                decoded_any = True
                frames += 1
                if not w:
                    w, h = _frame_dims(frame)
                pixels += w * h
                now = time.time()
                if now - reported >= 0.5:
                    stats.put(("gpu_decode", pixels, now - reported, frames))
                    frames = 0
                    pixels = 0
                    reported = now
            if stop_at is not None and time.time() >= stop_at:
                break
        if stop_at is not None and time.time() >= stop_at:
            break
        if not decoded_any:
            print(f"[GPU-decode #{worker_id}] no frames decoded from "
                  f"'{video_path}'; stopping.")
            break
        loops += 1
        try:
            demuxer = open_demuxer()  # rewind by reopening the container
        except Exception as e:  # noqa: BLE001
            print(f"[GPU-decode #{worker_id}] failed to rewind: {e}")
            break


# ----------------------------- main ----------------------------

def _stats_loop(procs, stats, stop_at):
    """Drain worker stats and print an aggregated line once per second.

    Each message is (src, amount, secs[, frames]). We sum the raw `amount`
    over a wall-clock window and divide by the real elapsed time, so rates are
    true aggregate throughput across all workers (not a per-worker average).
    """
    acc = {}          # src -> summed amount over the window
    frames = 0
    decode_frames = 0
    last_print = time.time()
    while any(p.is_alive() for p in procs):
        try:
            msg = stats.get(timeout=0.25)
        except Exception:  # noqa: BLE001 (queue.Empty / timeout)
            msg = None
        if msg:
            src, amount = msg[0], msg[1]
            acc[src] = acc.get(src, 0.0) + amount
            if src == "gpu_3d" and len(msg) > 3:
                frames += msg[3]
            elif src == "gpu_decode" and len(msg) > 3:
                decode_frames += msg[3]
        now = time.time()
        elapsed = now - last_print
        if elapsed >= 1.0:
            parts = []
            if acc.get("cpu"):
                parts.append(f"CPU {acc['cpu'] / elapsed / 1e6:6.0f} Mops/s")
            if acc.get("gpu_compute"):
                parts.append(f"GPU-compute {acc['gpu_compute'] / elapsed / 1e9:6.0f} GFLOP/s")
            if acc.get("gpu_3d"):
                mpix = acc["gpu_3d"] / elapsed / 1e6
                parts.append(f"GPU-3d {frames / elapsed:5.1f} FPS / {mpix:6.0f} MPix/s")
            if acc.get("gpu_decode"):
                dfps = decode_frames / elapsed
                dmpix = acc["gpu_decode"] / elapsed / 1e6
                parts.append(f"GPU-decode {dfps:6.0f} FPS / {dmpix:6.0f} MPix/s")
            if parts:
                remain = f"  (t-{max(0, stop_at - now):4.0f}s)" if stop_at else ""
                print("  " + " | ".join(parts) + remain)
            acc.clear()
            frames = 0
            decode_frames = 0
            last_print = now


def main():
    cpu_count = os.cpu_count() or 1

    parser = argparse.ArgumentParser(
        description="Drive CPU + GPU (compute & 3D) to 100%, or report GPU capabilities.")
    parser.add_argument("-w", "--workers", type=int, default=cpu_count,
                        help=f"CPU worker processes (default: {cpu_count})")
    parser.add_argument("-t", "--time", type=float, default=None,
                        help="duration in seconds (default: until Ctrl+C)")
    parser.add_argument("--info", action="store_true",
                        help="print the full OpenCL + OpenGL capability report and exit")
    parser.add_argument("--no-cpu", action="store_true", help="skip CPU load")
    parser.add_argument("--no-gpu", action="store_true", help="skip all GPU load")
    parser.add_argument("--no-gpu-compute", action="store_true",
                        help="skip the OpenCL compute load")
    parser.add_argument("--no-gpu-3d", action="store_true",
                        help="skip the 3D rendering load")
    parser.add_argument("--fb", type=int, default=2048,
                        help="3D framebuffer size NxN (default: 2048)")
    parser.add_argument("--instances", type=int, default=4096,
                        help="3D cube instances (default: 4096)")
    parser.add_argument("--frag-iters", type=int, default=24,
                        help="3D fragment-shader noise octaves (default: 24)")
    parser.add_argument("--video", type=str, default=None,
                        help="video file to loop-decode for the NVDEC stress "
                             "test (requires pip install pynvvideocodec); "
                             "omit to skip this load")
    parser.add_argument("--no-gpu-decode", action="store_true",
                        help="skip the NVDEC video-decode load")
    parser.add_argument("--decode-workers", type=int, default=1,
                        help="parallel NVDEC decode sessions (default: 1)")
    parser.add_argument("--decode-gpu", type=int, default=0,
                        help="GPU id to target for video decode (default: 0)")
    args = parser.parse_args()

    if args.info:
        print_full_report()
        return

    # Always show what we are about to hammer.
    print_full_report()

    stop_at = time.time() + args.time if args.time else None
    stats = mp.Queue()
    procs = []

    if not args.no_cpu:
        workers = max(1, args.workers)
        print(f"Starting {workers} CPU worker(s) on {cpu_count} core(s).")
        procs += [mp.Process(target=_cpu_burn, args=(stop_at, stats))
                  for _ in range(workers)]

    if not args.no_gpu and not args.no_gpu_compute:
        print("Starting GPU compute worker (OpenCL).")
        procs.append(mp.Process(target=_gpu_compute_burn, args=(stop_at, stats)))

    if not args.no_gpu and not args.no_gpu_3d:
        print("Starting GPU 3D worker (OpenGL).")
        procs.append(mp.Process(target=_gpu_3d_burn,
                                args=(stop_at, stats, args.fb, args.instances,
                                      args.frag_iters)))

    if not args.no_gpu and not args.no_gpu_decode and args.video:
        workers = max(1, args.decode_workers)
        print(f"Starting {workers} GPU decode worker(s) (NVDEC) on '{args.video}'.")
        procs += [mp.Process(target=_gpu_decode_burn,
                             args=(stop_at, stats, args.video, args.decode_gpu, i))
                  for i in range(workers)]

    if not procs:
        print("Nothing to do (all loads disabled).")
        return

    if args.time:
        print(f"Running for {args.time}s. Press Ctrl+C to stop early.\n")
    else:
        print("Running until Ctrl+C.\n")

    start = time.time()
    try:
        for p in procs:
            p.start()
        _stats_loop(procs, stats, stop_at)
        for p in procs:
            p.join()
    except KeyboardInterrupt:
        print("\nStopping...")
    finally:
        for p in procs:
            if p.is_alive():
                p.terminate()
        for p in procs:
            p.join()
        print(f"Done. Ran for {time.time() - start:.1f}s.")


if __name__ == "__main__":
    main()
