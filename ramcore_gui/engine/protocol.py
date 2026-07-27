"""Wire format between stress worker processes and the GUI.

Workers run in separate processes and must never touch stdout: in a windowed
PyInstaller build ``sys.stdout`` is ``None``, so a stray ``print`` raises. Every
piece of worker output therefore travels as a plain tuple over one
``multiprocessing.Queue``.

Messages are tuples so they pickle cheaply; the first element is the kind.

    (STAT,   source, amount, secs, frames)   throughput accumulated over a window
    (GAUGE,  source, value)                  instantaneous reading, latest wins
    (LOG,    source, level, text)            human-readable line for the log page
    (STATUS, source, state, detail)          lifecycle of one load
"""

from __future__ import annotations

STAT = "stat"
GAUGE = "gauge"
LOG = "log"
STATUS = "status"

# --- load identifiers (also the keys used for metrics throughout the GUI) ---
CPU = "cpu"
GPU_COMPUTE = "gpu_compute"
GPU_3D = "gpu_3d"
GPU_DECODE = "gpu_decode"
RAM = "ram"

#: Display names, kept in one place so pages and logs agree.
SOURCE_LABELS = {
    CPU: "CPU",
    GPU_COMPUTE: "GPU Compute",
    GPU_3D: "GPU 3D",
    GPU_DECODE: "GPU Decode",
    RAM: "Memory",
}

# --- load lifecycle states ---
STARTING = "starting"
RUNNING = "running"
SKIPPED = "skipped"   # dependency missing / no suitable device — not an error
FAILED = "failed"     # tried to run and blew up
DONE = "done"

# --- log levels ---
INFO = "info"
WARN = "warn"
ERROR = "error"


class Sink:
    """Worker-side handle for talking back to the GUI.

    Constructed inside the child process (never pickled) so the queue only ever
    crosses the process boundary as a plain ``Process`` argument.
    """

    __slots__ = ("_q", "source")

    def __init__(self, queue, source: str):
        self._q = queue
        self.source = source

    def _put(self, msg) -> None:
        # A full or closed queue must never take down a worker mid-stress-run.
        try:
            self._q.put(msg)
        except Exception:  # noqa: BLE001
            pass

    def stat(self, amount: float, secs: float, frames: int = 0) -> None:
        self._put((STAT, self.source, float(amount), float(secs), int(frames)))

    def gauge(self, value: float) -> None:
        self._put((GAUGE, self.source, float(value)))

    def log(self, text: str, level: str = INFO) -> None:
        self._put((LOG, self.source, level, str(text)))

    def status(self, state: str, detail: str = "") -> None:
        self._put((STATUS, self.source, state, str(detail)))
