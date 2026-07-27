"""Orchestrates stress worker processes and turns their raw messages into
per-second metrics the GUI can render.

Threading model:

* Worker processes push tuples onto one ``multiprocessing.Queue``.
* ``_Pump`` (a ``QThread``) blocks on that queue and re-emits each message as a
  Qt signal, so nothing blocks the GUI thread.
* The controller accumulates those messages and, once per second, divides the
  accumulated totals by *real elapsed wall time* — giving true aggregate
  throughput across all workers rather than a per-worker average.
"""

from __future__ import annotations

import multiprocessing as mp
import os
import time
from dataclasses import dataclass, field, asdict

from PySide6.QtCore import QObject, QThread, QTimer, Signal

from . import protocol as P
from . import workers

#: How long a graceful stop is given before stragglers are terminated.
STOP_GRACE_SECONDS = 6.0

#: Unit shown for each load's primary metric. The chart title carries the unit,
#: so the value itself never needs a suffix inside the plot.
UNITS = {
    P.CPU: "Mops/s",
    P.GPU_COMPUTE: "GFLOP/s",
    P.GPU_3D: "FPS",
    P.GPU_DECODE: "FPS",
    P.RAM: "GB held",
}


@dataclass
class StressConfig:
    """Everything the Start button needs to know."""

    # CPU
    cpu_enabled: bool = True
    cpu_workers: int = max(1, os.cpu_count() or 1)

    # GPU compute (OpenCL)
    gpu_compute_enabled: bool = True

    # GPU 3D (OpenGL)
    gpu_3d_enabled: bool = True
    fb_size: int = 2048
    instances: int = 4096
    frag_iters: int = 24

    # GPU decode (NVDEC)
    gpu_decode_enabled: bool = False
    video_path: str = ""
    decode_workers: int = 1
    decode_gpu: int = 0

    # Memory
    ram_enabled: bool = False
    ram_min_gb: float = 5.0
    ram_max_gb: float = 19.0
    ram_hold: float = 5.0

    #: Run length in seconds; ``None`` means "until stopped".
    duration: float | None = 300.0

    def active_sources(self) -> list[str]:
        """The loads this config will actually launch, in display order."""
        out = []
        if self.cpu_enabled:
            out.append(P.CPU)
        if self.gpu_compute_enabled:
            out.append(P.GPU_COMPUTE)
        if self.gpu_3d_enabled:
            out.append(P.GPU_3D)
        if self.gpu_decode_enabled and self.video_path:
            out.append(P.GPU_DECODE)
        if self.ram_enabled:
            out.append(P.RAM)
        return out

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "StressConfig":
        """Build from persisted settings, ignoring keys we no longer know."""
        known = {f for f in cls.__dataclass_fields__}
        return cls(**{k: v for k, v in (data or {}).items() if k in known})


@dataclass
class _Window:
    """Totals accumulated for one source since the last emit."""

    amount: float = 0.0
    frames: int = 0
    gauge: float | None = None
    seen: bool = False


class _Pump(QThread):
    """Drains the worker queue and re-emits messages on the GUI thread."""

    message = Signal(object)

    def __init__(self, queue, parent=None):
        super().__init__(parent)
        self._queue = queue
        self._stopping = False

    def stop(self) -> None:
        self._stopping = True

    def run(self) -> None:  # noqa: D102
        while not self._stopping:
            try:
                msg = self._queue.get(timeout=0.15)
            except Exception:  # noqa: BLE001 — queue.Empty, or closed on shutdown
                continue
            self.message.emit(msg)


class StressController(QObject):
    """Starts, monitors and stops a stress run."""

    #: ``{source: {"value": float, "fps": float, "unit": str}}``, once per second.
    sample = Signal(dict)
    #: ``(source, level, text)``
    logged = Signal(str, str, str)
    #: ``(source, state, detail)`` — see :mod:`protocol` for states.
    loadStatus = Signal(str, str, str)
    #: ``(elapsed_seconds, remaining_seconds)``; remaining is -1 when unbounded.
    tick = Signal(float, float)
    runStarted = Signal()
    #: ``elapsed_seconds`` of the finished run.
    runFinished = Signal(float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._procs: list[tuple[str, mp.Process]] = []
        self._queue = None
        self._stop_event = None
        self._pump: _Pump | None = None
        self._acc: dict[str, _Window] = {}
        self._gauges: dict[str, float] = {}
        self._start_time = 0.0
        self._last_emit = 0.0
        self._deadline: float | None = None
        self._stop_requested_at: float | None = None
        self._running = False
        self._config: StressConfig | None = None

        self._rate_timer = QTimer(self)
        self._rate_timer.setInterval(1000)
        self._rate_timer.timeout.connect(self._emit_sample)

        self._watch_timer = QTimer(self)
        self._watch_timer.setInterval(250)
        self._watch_timer.timeout.connect(self._watch)

    # ------------------------------------------------------------- state ---

    @property
    def is_running(self) -> bool:
        return self._running

    @property
    def config(self) -> StressConfig | None:
        return self._config

    # ------------------------------------------------------------- start ---

    def start(self, config: StressConfig) -> bool:
        """Launch every enabled load. Returns False if nothing was enabled."""
        if self._running:
            return False

        sources = config.active_sources()
        if not sources:
            self.logged.emit("", P.WARN, "Nothing to run — no loads are enabled.")
            return False

        self._config = config
        self._queue = mp.Queue()
        self._stop_event = mp.Event()
        self._procs = []
        self._acc = {}
        self._gauges = {}
        self._deadline = (time.time() + config.duration) if config.duration else None

        def spawn(source, *args):
            # One module-level target for every load — see workers.run_worker
            # for why a per-load function object cannot be used here.
            proc = mp.Process(
                target=workers.run_worker,
                args=(self._queue, source, self._stop_event, self._deadline) + args,
                daemon=True,
            )
            self._procs.append((source, proc))

        if config.cpu_enabled:
            for _ in range(max(1, config.cpu_workers)):
                spawn(P.CPU)
        if config.gpu_compute_enabled:
            spawn(P.GPU_COMPUTE)
        if config.gpu_3d_enabled:
            spawn(P.GPU_3D, config.fb_size, config.instances, config.frag_iters)
        if config.gpu_decode_enabled and config.video_path:
            for i in range(max(1, config.decode_workers)):
                spawn(P.GPU_DECODE, config.video_path, config.decode_gpu, i + 1)
        if config.ram_enabled:
            spawn(P.RAM, config.ram_min_gb, config.ram_max_gb, config.ram_hold)

        self._pump = _Pump(self._queue, self)
        self._pump.message.connect(self._on_message)
        self._pump.start()

        self._start_time = self._last_emit = time.time()
        self._stop_requested_at = None
        self._running = True

        for source in sources:
            self.loadStatus.emit(source, P.STARTING, "")
        for _, proc in self._procs:
            proc.start()

        plan = ", ".join(P.SOURCE_LABELS[s] for s in sources)
        length = (f"{config.duration:.0f}s" if config.duration else "until stopped")
        self.logged.emit("", P.INFO,
                         f"Run started — {plan} · {len(self._procs)} process(es) · {length}")

        self._rate_timer.start()
        self._watch_timer.start()
        self.runStarted.emit()
        return True

    # -------------------------------------------------------------- stop ---

    def stop(self) -> None:
        """Ask every worker to unwind. Completion arrives via ``runFinished``."""
        if not self._running or self._stop_requested_at is not None:
            return
        self._stop_requested_at = time.time()
        if self._stop_event is not None:
            self._stop_event.set()
        self.logged.emit("", P.INFO, "Stopping — waiting for workers to release "
                                     "GPU contexts and memory…")

    def shutdown(self) -> None:
        """Hard stop used when the window closes; blocks briefly."""
        if not self._running:
            return
        if self._stop_event is not None:
            self._stop_event.set()
        deadline = time.time() + 3.0
        for _, proc in self._procs:
            remaining = max(0.0, deadline - time.time())
            proc.join(timeout=remaining)
        self._finish(force=True)

    # ----------------------------------------------------------- internal ---

    def _on_message(self, msg) -> None:
        kind = msg[0]
        if kind == P.STAT:
            _, source, amount, _secs, frames = msg
            win = self._acc.setdefault(source, _Window())
            win.amount += amount
            win.frames += frames
            win.seen = True
        elif kind == P.GAUGE:
            _, source, value = msg
            self._gauges[source] = value
            self._acc.setdefault(source, _Window()).seen = True
        elif kind == P.LOG:
            _, source, level, text = msg
            self.logged.emit(source, level, text)
        elif kind == P.STATUS:
            _, source, state, detail = msg
            self.loadStatus.emit(source, state, detail)

    def _emit_sample(self) -> None:
        now = time.time()
        elapsed = now - self._last_emit
        self._last_emit = now
        if elapsed <= 0:
            return

        out: dict[str, dict] = {}
        for source in (self._config.active_sources() if self._config else []):
            win = self._acc.get(source, _Window())
            value, fps = self._to_rate(source, win, elapsed)
            out[source] = {"value": value, "fps": fps, "unit": UNITS.get(source, "")}
        self._acc = {}
        self.sample.emit(out)

    def _to_rate(self, source: str, win: _Window, elapsed: float) -> tuple[float, float]:
        """Convert accumulated raw counts into the load's display unit."""
        fps = win.frames / elapsed
        if source == P.CPU:
            return win.amount / elapsed / 1e6, 0.0          # ops/s -> Mops/s
        if source == P.GPU_COMPUTE:
            return win.amount / elapsed / 1e9, 0.0          # FLOP/s -> GFLOP/s
        if source in (P.GPU_3D, P.GPU_DECODE):
            return fps, win.amount / elapsed / 1e6          # FPS, MPix/s
        if source == P.RAM:
            return self._gauges.get(P.RAM, 0.0), 0.0        # GB currently held
        return win.amount / elapsed, fps

    def _watch(self) -> None:
        now = time.time()
        elapsed = now - self._start_time
        remaining = (max(0.0, self._deadline - now) if self._deadline else -1.0)
        self.tick.emit(elapsed, remaining)

        alive = [p for _, p in self._procs if p.is_alive()]
        if not alive:
            self._finish()
            return

        # Graceful stop overran: terminate whatever is still holding on.
        if (self._stop_requested_at is not None
                and now - self._stop_requested_at > STOP_GRACE_SECONDS):
            for source, proc in self._procs:
                if proc.is_alive():
                    self.logged.emit(source, P.WARN,
                                     "did not stop in time — terminating")
                    proc.terminate()
            self._finish(force=True)

    def _finish(self, force: bool = False) -> None:
        if not self._running:
            return
        self._running = False
        self._rate_timer.stop()
        self._watch_timer.stop()

        for _, proc in self._procs:
            if proc.is_alive():
                if force:
                    proc.terminate()
                proc.join(timeout=1.0)

        if self._pump is not None:
            self._pump.stop()
            self._pump.wait(1000)
            self._pump = None

        if self._queue is not None:
            try:
                self._queue.close()
                self._queue.cancel_join_thread()
            except Exception:  # noqa: BLE001
                pass
            self._queue = None

        elapsed = time.time() - self._start_time
        for source in (self._config.active_sources() if self._config else []):
            self.loadStatus.emit(source, P.DONE, "")
        self.sample.emit({})
        self._procs = []
        self.logged.emit("", P.INFO, f"Run finished after {elapsed:.1f}s.")
        self.runFinished.emit(elapsed)
