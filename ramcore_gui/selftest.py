"""Headless diagnostic, reachable as ``RamCore.exe --selftest``.

A packaged build is windowed and therefore has no console, so this writes its
report to a file and reports the path. It is the supported way to answer "why
is a load being skipped on my machine?" without reading the GUI log, and it is
how the packaged build's GPU paths get verified at build time.
"""

from __future__ import annotations

import multiprocessing as mp
import os
import pathlib
import sys
import tempfile


def _report_path() -> pathlib.Path:
    return pathlib.Path(tempfile.gettempdir()) / "ramcore-selftest.txt"


def run() -> int:
    """Collect the capability report and write it out. Returns an exit code."""
    from . import APP_NAME, __version__
    from .engine.sysinfo import _collect

    lines: list[str] = [
        f"{APP_NAME} {__version__} self-test",
        f"frozen: {getattr(sys, 'frozen', False)}",
        f"executable: {sys.executable}",
        "",
    ]

    # Mirror the GUI: capability probing runs in a child process so a driver
    # that dies during the probe cannot take the report down with it.
    queue = mp.Queue()
    proc = mp.Process(target=_collect, args=(queue,), daemon=True)
    proc.start()
    try:
        sections = queue.get(timeout=90)
    except Exception as exc:  # noqa: BLE001 — queue.Empty on a hung driver
        sections = [("Error", [("Probe failed", f"{type(exc).__name__}: {exc}")])]
    finally:
        if proc.is_alive():
            proc.terminate()
        proc.join(timeout=5)

    for title, rows in sections:
        lines.append(title)
        lines.append("=" * len(title))
        width = max((len(label) for label, _ in rows), default=0)
        for label, value in rows:
            lines.append(f"{label.ljust(width)}  {value}")
        lines.append("")

    # An explicit verdict per optional load, so the answer is not buried.
    lines.append("Load availability")
    lines.append("=================")
    for label, check in (("GPU compute (OpenCL)", _check_opencl),
                         ("GPU 3D (OpenGL/GLFW)", _check_opengl),
                         ("GPU decode (NVDEC)", _check_nvdec)):
        ok, detail = check()
        lines.append(f"{'OK ' if ok else 'NO '} {label}: {detail}")

    text = "\n".join(lines)
    path = _report_path()
    try:
        path.write_text(text, encoding="utf-8")
    except OSError as exc:
        print(f"Could not write {path}: {exc}", file=sys.stderr or sys.stdout)
        return 1

    # stdout is None in a windowed build; only print when there is a console.
    if sys.stdout is not None:
        print(text)
        print(f"\nWritten to {path}")
    return 0


def _check_opencl() -> tuple[bool, str]:
    try:
        import pyopencl as cl
    except Exception as exc:  # noqa: BLE001
        return False, f"pyopencl unavailable ({exc})"
    try:
        gpus = [d for p in cl.get_platforms() for d in p.get_devices()
                if d.type & cl.device_type.GPU]
    except Exception as exc:  # noqa: BLE001
        return False, f"platform query failed ({exc})"
    if not gpus:
        return False, "no OpenCL GPU device found"
    return True, ", ".join(d.name for d in gpus)


def _check_opengl() -> tuple[bool, str]:
    try:
        import glfw
    except Exception as exc:  # noqa: BLE001
        return False, f"glfw import failed ({exc})"
    library = getattr(getattr(glfw, "library", None), "glfw", None)
    if library is None:
        return False, "glfw3.dll could not be loaded"
    return True, f"glfw3.dll loaded from {getattr(library, '_name', 'unknown path')}"


def _check_nvdec() -> tuple[bool, str]:
    try:
        import PyNvVideoCodec  # noqa: F401
    except Exception:  # noqa: BLE001
        return False, "PyNvVideoCodec not installed (optional, NVIDIA only)"
    return True, "PyNvVideoCodec available"


def main() -> int:
    mp.freeze_support()
    return run()


if __name__ == "__main__":
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    sys.exit(main())
