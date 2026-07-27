"""Full system + OpenCL + OpenGL capability report.

Collection runs in a **separate process**. Probing OpenGL means creating a real
GLFW context and calling ``glfw.terminate()`` afterwards; doing that inside the
Qt GUI process risks disturbing Qt's own graphics stack, and a driver that
crashes during probing would take the whole app down with it.

The report is a list of sections, each a list of ``(label, value)`` rows, so
the UI can render it generically.
"""

from __future__ import annotations

import multiprocessing as mp
import os
import platform
import sys

from PySide6.QtCore import QObject, QTimer, Signal

GB = 1024 ** 3


# ------------------------------------------------------------ collection ---
# Everything below _collect runs in the child process. No Qt imports here.

def _system_rows() -> list[tuple[str, str]]:
    import psutil
    virtual = psutil.virtual_memory()
    return [
        ("Operating system", f"{platform.system()} {platform.release()} "
                             f"(build {platform.version()})"),
        ("Machine", platform.machine()),
        ("Computer name", platform.node()),
        ("Python", f"{sys.version.split()[0]} ({platform.python_implementation()})"),
        ("Total memory", f"{virtual.total / GB:.2f} GB"),
    ]


def _cpu_rows() -> list[tuple[str, str]]:
    import psutil
    rows = [
        ("Processor", platform.processor() or "unknown"),
        ("Physical cores", str(psutil.cpu_count(logical=False) or "?")),
        ("Logical cores", str(psutil.cpu_count(logical=True) or os.cpu_count() or "?")),
    ]
    try:
        freq = psutil.cpu_freq()
        if freq:
            rows.append(("Base / max clock",
                         f"{freq.current:.0f} MHz / {freq.max:.0f} MHz"
                         if freq.max else f"{freq.current:.0f} MHz"))
    except Exception:  # noqa: BLE001 — unsupported on some hosts
        pass
    return rows


def _display_adapter_rows() -> list[tuple[str, str]]:
    """Adapters as Windows sees them — works with no OpenCL/OpenGL present."""
    from .winquery import json_rows, powershell
    script = ("Get-CimInstance -ClassName Win32_VideoController | Select-Object "
              "Name,DriverVersion,DriverDate,AdapterRAM,VideoProcessor | "
              "ConvertTo-Json -Compress")
    rows: list[tuple[str, str]] = []
    for i, gpu in enumerate(json_rows(powershell(script))):
        prefix = f"Adapter {i}" if i else "Adapter"
        rows.append((prefix, str(gpu.get("Name") or "unknown")))
        if gpu.get("DriverVersion"):
            rows.append(("  Driver version", str(gpu["DriverVersion"])))
        ram = gpu.get("AdapterRAM")
        if isinstance(ram, (int, float)) and ram > 0:
            rows.append(("  Adapter memory", f"{ram / GB:.2f} GB"))
    return rows


def _opencl_sections() -> list[tuple[str, list[tuple[str, str]]]]:
    try:
        import pyopencl as cl
    except Exception as exc:  # noqa: BLE001
        return [("OpenCL", [("Status", f"unavailable — {exc}")])]

    try:
        platforms = cl.get_platforms()
    except Exception as exc:  # noqa: BLE001
        return [("OpenCL", [("Status", f"no platforms — {exc}")])]
    if not platforms:
        return [("OpenCL", [("Status", "no OpenCL platforms found")])]

    sections = []
    for plat in platforms:
        for dev in plat.get_devices():
            def g(attr, default="?"):
                try:
                    return getattr(dev, attr)
                except Exception:  # noqa: BLE001
                    return default

            exts = [e for e in (g("extensions", "") or "").split() if e]
            rows = [
                ("Platform", f"{plat.name} ({plat.version})"),
                ("Vendor", str(g("vendor"))),
                ("Type", cl.device_type.to_string(dev.type)),
                ("Driver version", str(g("driver_version"))),
                ("OpenCL C version", str(g("opencl_c_version"))),
                ("Compute units", str(g("max_compute_units"))),
                ("Max clock", f"{g('max_clock_frequency')} MHz"),
                ("Max work-group size", str(g("max_work_group_size"))),
                ("Global memory", f"{g('global_mem_size', 0) / (1024 ** 2):,.0f} MiB"),
                ("Local memory", f"{g('local_mem_size', 0) / 1024:,.0f} KiB"),
                ("Max allocation", f"{g('max_mem_alloc_size', 0) / (1024 ** 2):,.0f} MiB"),
                ("Address bits", str(g("address_bits"))),
                ("Extensions", f"{len(exts)} supported"),
            ]
            if exts:
                rows.append(("  Names", ", ".join(exts)))
            sections.append((f"OpenCL — {dev.name}", rows))
    return sections


def _opengl_section() -> tuple[str, list[tuple[str, str]]]:
    try:
        import glfw
        from OpenGL import GL
    except Exception as exc:  # noqa: BLE001
        return ("OpenGL", [("Status", f"unavailable — {exc}")])

    if not glfw.init():
        return ("OpenGL", [("Status", "GLFW could not initialise")])

    win = None
    try:
        glfw.window_hint(glfw.VISIBLE, glfw.FALSE)
        glfw.window_hint(glfw.CONTEXT_VERSION_MAJOR, 3)
        glfw.window_hint(glfw.CONTEXT_VERSION_MINOR, 3)
        glfw.window_hint(glfw.OPENGL_PROFILE, glfw.OPENGL_CORE_PROFILE)
        win = glfw.create_window(64, 64, "ramcore-probe", None, None)
        if not win:
            return ("OpenGL", [("Status", "no OpenGL 3.3 core context available")])
        glfw.make_context_current(win)

        def gs(enum):
            value = GL.glGetString(enum)
            return value.decode() if value else "?"

        def gi(enum):
            try:
                return f"{int(GL.glGetIntegerv(enum)):,}"
            except Exception:  # noqa: BLE001
                return "?"

        return ("OpenGL", [
            ("Renderer", gs(GL.GL_RENDERER)),
            ("Vendor", gs(GL.GL_VENDOR)),
            ("Version", gs(GL.GL_VERSION)),
            ("GLSL version", gs(GL.GL_SHADING_LANGUAGE_VERSION)),
            ("Max texture size", gi(GL.GL_MAX_TEXTURE_SIZE)),
            ("Max 3D texture size", gi(GL.GL_MAX_3D_TEXTURE_SIZE)),
            ("Max renderbuffer size", gi(GL.GL_MAX_RENDERBUFFER_SIZE)),
            ("Max vertex attributes", gi(GL.GL_MAX_VERTEX_ATTRIBS)),
            ("Max colour attachments", gi(GL.GL_MAX_COLOR_ATTACHMENTS)),
            ("Extensions", f"{gi(GL.GL_NUM_EXTENSIONS)} supported"),
        ])
    except Exception as exc:  # noqa: BLE001
        return ("OpenGL", [("Status", f"probe failed — {exc}")])
    finally:
        if win is not None:
            try:
                glfw.destroy_window(win)
            except Exception:  # noqa: BLE001
                pass
        glfw.terminate()


def _collect(queue) -> None:
    """Child-process entry point: build the report and hand it back."""
    sections: list[tuple[str, list[tuple[str, str]]]] = []
    try:
        sections.append(("System", _system_rows()))
        sections.append(("Processor", _cpu_rows()))
        adapters = _display_adapter_rows()
        if adapters:
            sections.append(("Display adapters", adapters))
        sections.extend(_opencl_sections())
        sections.append(_opengl_section())
    except Exception as exc:  # noqa: BLE001
        sections.append(("Error", [("Report failed", f"{type(exc).__name__}: {exc}")]))
    try:
        queue.put(sections)
    except Exception:  # noqa: BLE001
        pass


# --------------------------------------------------------------- GUI side ---

class SysInfoLoader(QObject):
    """Runs :func:`_collect` in a child process and reports back on the GUI thread."""

    #: ``[(section_title, [(label, value), …]), …]``
    ready = Signal(list)
    failed = Signal(str)

    #: The GL probe can be slow on a cold driver; be generous before giving up.
    TIMEOUT_SECONDS = 45.0

    def __init__(self, parent=None):
        super().__init__(parent)
        self._proc: mp.Process | None = None
        self._queue = None
        self._deadline = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(150)
        self._timer.timeout.connect(self._poll)

    @property
    def is_loading(self) -> bool:
        return self._proc is not None

    def start(self) -> None:
        if self._proc is not None:
            return
        import time
        self._queue = mp.Queue()
        self._proc = mp.Process(target=_collect, args=(self._queue,), daemon=True)
        self._proc.start()
        self._deadline = time.time() + self.TIMEOUT_SECONDS
        self._timer.start()

    def _poll(self) -> None:
        import time
        if self._queue is None:
            return
        try:
            sections = self._queue.get_nowait()
        except Exception:  # noqa: BLE001 — queue.Empty
            sections = None

        if sections is not None:
            self._cleanup()
            self.ready.emit(sections)
            return

        if self._proc is not None and not self._proc.is_alive():
            self._cleanup()
            self.failed.emit("The capability probe exited before returning a report. "
                             "A graphics driver may have rejected the query.")
            return

        if time.time() > self._deadline:
            self._cleanup()
            self.failed.emit("Timed out while probing graphics capabilities.")

    def _cleanup(self) -> None:
        self._timer.stop()
        if self._proc is not None:
            if self._proc.is_alive():
                self._proc.terminate()
            self._proc.join(timeout=1.0)
            self._proc = None
        if self._queue is not None:
            try:
                self._queue.close()
                self._queue.cancel_join_thread()
            except Exception:  # noqa: BLE001
                pass
            self._queue = None

    def shutdown(self) -> None:
        self._cleanup()
