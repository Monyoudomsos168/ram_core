"""Stress page: choose which loads run, how hard, and for how long."""

from __future__ import annotations

import os

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QComboBox, QFileDialog, QHBoxLayout, QLabel,
                               QLineEdit, QPushButton, QSizePolicy, QSpinBox,
                               QVBoxLayout, QWidget)

from .. import theme
from ..engine import protocol as P
from ..engine.controller import StressConfig
from ..widgets.cards import Card
from ..widgets.controls import Banner, Field, LoadCard
from .base import Page

#: Preset run lengths in seconds; ``None`` means "until stopped".
_DURATIONS = [
    ("1 minute", 60),
    ("5 minutes", 300),
    ("10 minutes", 600),
    ("30 minutes", 1800),
    ("1 hour", 3600),
    ("No limit — until I press Stop", None),
]

_FB_SIZES = [512, 1024, 2048, 4096, 8192]


class FilePicker(QWidget):
    """A read-only path field with a Browse button."""

    changed = Signal(str)

    def __init__(self, placeholder: str = "", parent=None):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        self.edit = QLineEdit()
        self.edit.setPlaceholderText(placeholder)
        self.edit.setReadOnly(True)
        self.edit.setSizePolicy(QSizePolicy.Policy.Expanding,
                                QSizePolicy.Policy.Fixed)
        layout.addWidget(self.edit, 1)

        browse = QPushButton("Browse…")
        browse.clicked.connect(self._browse)
        layout.addWidget(browse)

    def _browse(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Choose a video file to decode", "",
            "Video files (*.mp4 *.mkv *.mov *.avi *.h264 *.hevc *.ts);;All files (*)")
        if path:
            self.set_path(path)

    def path(self) -> str:
        return self.edit.text()

    def set_path(self, value: str) -> None:
        self.edit.setText(value)
        self.edit.setToolTip(value)
        self.changed.emit(value)


class StressPage(Page):
    """Configuration for the CPU and GPU loads."""

    configChanged = Signal()

    def __init__(self, parent=None):
        super().__init__(
            "Stress test",
            "Pick the loads to run and how hard to drive them. Nothing starts "
            "until you press Start.",
            parent)

        self._cpu_count = os.cpu_count() or 1

        self.content.addWidget(Banner(
            "These loads deliberately drive your hardware to its limits, which "
            "makes the machine hot, loud and slow to respond. Run it on a "
            "machine you own, keep an eye on temperatures, and prefer a time "
            "limit over an unlimited run.",
            theme.WARNING))

        self.content.addWidget(self._build_duration_card())
        self.content.addWidget(self._build_cpu_card())
        self.content.addWidget(self._build_compute_card())
        self.content.addWidget(self._build_3d_card())
        self.content.addWidget(self._build_decode_card())
        self.content.addStretch(1)

    # ------------------------------------------------------------ build ---

    def _build_duration_card(self) -> Card:
        card = Card("Run length",
                    "A time limit is the safest way to run a stress test.")
        self.duration_combo = QComboBox()
        for label, seconds in _DURATIONS:
            self.duration_combo.addItem(label, seconds)
        self.duration_combo.addItem("Custom…", "custom")
        self.duration_combo.setCurrentIndex(1)   # 5 minutes
        self.duration_combo.currentIndexChanged.connect(self._on_duration_changed)
        # Wider than the standard field control: the longest preset is a phrase.
        card.body.addWidget(Field("Duration", self.duration_combo,
                                  "The run stops on its own when the time is up.",
                                  control_width=250))

        self.custom_minutes = QSpinBox()
        self.custom_minutes.setRange(1, 24 * 60)
        self.custom_minutes.setValue(15)
        self.custom_minutes.setSuffix(" min")
        self.custom_minutes.valueChanged.connect(lambda _: self.configChanged.emit())
        self._custom_field = Field("Custom duration", self.custom_minutes)
        self._custom_field.setVisible(False)
        card.body.addWidget(self._custom_field)
        return card

    def _build_cpu_card(self) -> LoadCard:
        self.cpu_card = LoadCard(
            "CPU", "Pins worker processes to a tight arithmetic loop, one per "
                   "logical core by default.", enabled=True)
        self.cpu_workers = QSpinBox()
        self.cpu_workers.setRange(1, max(1, self._cpu_count * 4))
        self.cpu_workers.setValue(self._cpu_count)
        self.cpu_workers.valueChanged.connect(lambda _: self.configChanged.emit())
        self.cpu_card.add_field(Field(
            "Worker processes", self.cpu_workers,
            f"This machine reports {self._cpu_count} logical cores. "
            f"More workers than cores adds scheduling pressure, not throughput."))
        self.cpu_card.toggled.connect(lambda _: self.configChanged.emit())
        return self.cpu_card

    def _build_compute_card(self) -> LoadCard:
        self.compute_card = LoadCard(
            "GPU compute (OpenCL)",
            "Saturates GPU arithmetic units and memory with fused-multiply-add, "
            "transcendental and bandwidth kernels.", enabled=True)
        self.compute_card.add_note(
            "Needs pyopencl and an OpenCL-capable GPU. If none is found the load "
            "is skipped and the rest of the run continues.")
        self.compute_card.toggled.connect(lambda _: self.configChanged.emit())
        return self.compute_card

    def _build_3d_card(self) -> LoadCard:
        self.gpu3d_card = LoadCard(
            "GPU 3D (OpenGL)",
            "Renders thousands of instanced spinning cubes offscreen with a "
            "heavy fragment shader — a real graphics pipeline, no window.",
            enabled=True)

        self.fb_size = QComboBox()
        for size in _FB_SIZES:
            self.fb_size.addItem(f"{size} × {size}", size)
        self.fb_size.setCurrentIndex(_FB_SIZES.index(2048))
        self.fb_size.currentIndexChanged.connect(lambda _: self.configChanged.emit())
        self.gpu3d_card.add_field(Field(
            "Framebuffer", self.fb_size,
            "Bigger means more pixels shaded per frame. If the GPU rejects the "
            "size, the load is skipped."))

        self.instances = QSpinBox()
        self.instances.setRange(64, 262144)
        self.instances.setSingleStep(1024)
        self.instances.setValue(4096)
        self.instances.valueChanged.connect(lambda _: self.configChanged.emit())
        self.gpu3d_card.add_field(Field(
            "Cube instances", self.instances,
            "Drives vertex and draw-call load."))

        self.frag_iters = QSpinBox()
        self.frag_iters.setRange(1, 128)
        self.frag_iters.setValue(24)
        self.frag_iters.valueChanged.connect(lambda _: self.configChanged.emit())
        self.gpu3d_card.add_field(Field(
            "Shader octaves", self.frag_iters,
            "Noise iterations per pixel — the main knob for fragment-shader load."))

        self.gpu3d_card.toggled.connect(lambda _: self.configChanged.emit())
        return self.gpu3d_card

    def _build_decode_card(self) -> LoadCard:
        self.decode_card = LoadCard(
            "GPU video decode (NVDEC)",
            "Loops hardware video decode of a file to saturate the decoder "
            "engine. NVIDIA GPUs only.", enabled=False)

        self.video_picker = FilePicker("Choose a video file…")
        self.video_picker.changed.connect(lambda _: self.configChanged.emit())
        picker_row = QWidget()
        picker_layout = QVBoxLayout(picker_row)
        picker_layout.setContentsMargins(0, 0, 0, 0)
        picker_layout.setSpacing(4)
        picker_label = QLabel("Video file")
        picker_layout.addWidget(picker_label)
        picker_layout.addWidget(self.video_picker)
        hint = QLabel("The file is demuxed and decoded in a loop until the run ends.")
        hint.setObjectName("FieldHint")
        picker_layout.addWidget(hint)
        self.decode_card.add_field(picker_row)

        self.decode_workers = QSpinBox()
        self.decode_workers.setRange(1, 16)
        self.decode_workers.valueChanged.connect(lambda _: self.configChanged.emit())
        self.decode_card.add_field(Field(
            "Parallel sessions", self.decode_workers,
            "Independent decode sessions running at once."))

        self.decode_gpu = QSpinBox()
        self.decode_gpu.setRange(0, 15)
        self.decode_gpu.valueChanged.connect(lambda _: self.configChanged.emit())
        self.decode_card.add_field(Field("GPU index", self.decode_gpu,
                                         "Which GPU to target, when you have several."))

        self.decode_card.add_note(
            "Needs the pynvvideocodec package and an NVIDIA GPU. Without both, "
            "this load is skipped.")
        self.decode_card.toggled.connect(lambda _: self.configChanged.emit())
        return self.decode_card

    # ----------------------------------------------------------- events ---

    def _on_duration_changed(self) -> None:
        self._custom_field.setVisible(self.duration_combo.currentData() == "custom")
        self.configChanged.emit()

    def duration_seconds(self) -> float | None:
        data = self.duration_combo.currentData()
        if data == "custom":
            return float(self.custom_minutes.value() * 60)
        return float(data) if data is not None else None

    # ----------------------------------------------------------- config ---

    def apply_to(self, config: StressConfig) -> None:
        """Write this page's controls into ``config``."""
        config.duration = self.duration_seconds()
        config.cpu_enabled = self.cpu_card.enabled
        config.cpu_workers = self.cpu_workers.value()
        config.gpu_compute_enabled = self.compute_card.enabled
        config.gpu_3d_enabled = self.gpu3d_card.enabled
        config.fb_size = self.fb_size.currentData()
        config.instances = self.instances.value()
        config.frag_iters = self.frag_iters.value()
        config.gpu_decode_enabled = self.decode_card.enabled
        config.video_path = self.video_picker.path()
        config.decode_workers = self.decode_workers.value()
        config.decode_gpu = self.decode_gpu.value()

    def load_from(self, config: StressConfig) -> None:
        """Populate the controls from a saved config."""
        blocked = self.blockSignals(True)
        try:
            if config.duration is None:
                index = self.duration_combo.findData(None)
            else:
                index = self.duration_combo.findData(int(config.duration))
                if index < 0:
                    index = self.duration_combo.findData("custom")
                    self.custom_minutes.setValue(max(1, int(config.duration // 60)))
            if index >= 0:
                self.duration_combo.setCurrentIndex(index)

            self.cpu_card.set_enabled(config.cpu_enabled)
            self.cpu_workers.setValue(config.cpu_workers)
            self.compute_card.set_enabled(config.gpu_compute_enabled)
            self.gpu3d_card.set_enabled(config.gpu_3d_enabled)
            fb_index = self.fb_size.findData(config.fb_size)
            if fb_index >= 0:
                self.fb_size.setCurrentIndex(fb_index)
            self.instances.setValue(config.instances)
            self.frag_iters.setValue(config.frag_iters)
            self.decode_card.set_enabled(config.gpu_decode_enabled)
            if config.video_path:
                self.video_picker.set_path(config.video_path)
            self.decode_workers.setValue(config.decode_workers)
            self.decode_gpu.setValue(config.decode_gpu)
        finally:
            self.blockSignals(blocked)
        self._custom_field.setVisible(self.duration_combo.currentData() == "custom")

    def set_locked(self, locked: bool) -> None:
        """Freeze the controls while a run is in progress."""
        for card in (self.cpu_card, self.compute_card, self.gpu3d_card,
                     self.decode_card):
            card.setEnabled(not locked)
        self.duration_combo.setEnabled(not locked)
        self.custom_minutes.setEnabled(not locked)

    def on_load_status(self, source: str, state: str, detail: str) -> None:
        card = {
            P.CPU: self.cpu_card,
            P.GPU_COMPUTE: self.compute_card,
            P.GPU_3D: self.gpu3d_card,
            P.GPU_DECODE: self.decode_card,
        }.get(source)
        if card is None or not card.enabled:
            return
        mapping = {
            P.STARTING: ("Starting", theme.WARNING),
            P.RUNNING: ("Running", theme.GOOD),
            P.SKIPPED: ("Skipped", theme.TEXT_MUTED),
            P.FAILED: ("Failed", theme.CRITICAL),
            P.DONE: ("Ready", theme.TEXT_2),
        }
        text, color = mapping.get(state, (state.title(), theme.TEXT_2))
        card.set_status(text, color)
