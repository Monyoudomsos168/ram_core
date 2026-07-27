"""Modal dialogs: the first-run safety notice and About."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QDialog, QHBoxLayout, QLabel,
                               QPushButton, QVBoxLayout)

from . import __version__, theme
from .widgets.icons import icon_pixmap


class SafetyDialog(QDialog):
    """Shown once before the first run.

    A stress tester genuinely can overheat a poorly cooled machine. The user
    should know exactly what they are starting before they start it — and
    ``Start`` stays disabled until they acknowledge it.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Before you start")
        self.setModal(True)
        self.setMinimumWidth(560)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(26, 24, 26, 20)
        layout.setSpacing(16)

        heading_row = QHBoxLayout()
        heading_row.setSpacing(12)
        glyph = QLabel()
        glyph.setPixmap(icon_pixmap("warning", theme.WARNING, 26))
        glyph.setFixedSize(26, 26)
        heading_row.addWidget(glyph, 0, Qt.AlignmentFlag.AlignTop)

        heading = QLabel("RamCore drives your hardware to its limits")
        heading.setStyleSheet(
            f"color: {theme.TEXT}; font-size: 17px; font-weight: 600;")
        heading.setWordWrap(True)
        heading_row.addWidget(heading, 1)
        layout.addLayout(heading_row)

        body = QLabel(
            "This is a stress-testing tool. While a run is in progress:\n\n"
            "•  Your CPU and GPU will sit at 100%, run hot and spin their fans up.\n"
            "•  The machine will feel slow, and may briefly stop responding.\n"
            "•  The memory load can push Windows into the page file.\n\n"
            "On hardware with marginal cooling, a faulty fan or an aggressive "
            "overclock, sustained full load can cause thermal throttling, "
            "shutdowns, crashes, or — in the worst case — damage. Unsaved work "
            "in other applications may be lost if the system becomes unstable.\n\n"
            "Run this only on hardware you own or are authorised to test. Start "
            "with a short time limit, watch the temperatures, and press Stop if "
            "anything looks wrong."
        )
        body.setWordWrap(True)
        body.setStyleSheet(f"color: {theme.TEXT_2}; font-size: 13px;")
        layout.addWidget(body)

        self.acknowledge = QCheckBox(
            "I understand the risks and accept responsibility for this machine.")
        self.acknowledge.toggled.connect(self._on_toggled)
        layout.addWidget(self.acknowledge)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        buttons.addWidget(cancel)

        self._continue = QPushButton("Continue")
        self._continue.setObjectName("PrimaryButton")
        self._continue.setEnabled(False)
        self._continue.clicked.connect(self.accept)
        buttons.addWidget(self._continue)
        layout.addLayout(buttons)

    def _on_toggled(self, checked: bool) -> None:
        self._continue.setEnabled(checked)


class AboutDialog(QDialog):
    """Version, licence note and dependency status."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("About RamCore")
        self.setModal(True)
        self.setMinimumWidth(440)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(26, 24, 26, 20)
        layout.setSpacing(14)

        title = QLabel("RamCore")
        title.setStyleSheet(
            f"color: {theme.TEXT}; font-size: 22px; font-weight: 600;")
        layout.addWidget(title)

        version = QLabel(f"Version {__version__}")
        version.setStyleSheet(f"color: {theme.TEXT_MUTED};")
        layout.addWidget(version)

        body = QLabel(
            "A CPU, GPU and memory stress tester with a live dashboard.\n\n"
            "Optional loads depend on packages that may not be installed: "
            "OpenCL compute needs pyopencl, the 3D load needs glfw and PyOpenGL, "
            "and hardware video decode needs pynvvideocodec on an NVIDIA GPU. "
            "Any load whose dependency is missing is skipped, and the reason is "
            "written to the Log page.\n\n"
            "Provided as-is, with no warranty. You are responsible for the "
            "hardware you run it on."
        )
        body.setWordWrap(True)
        body.setStyleSheet(f"color: {theme.TEXT_2}; font-size: 12px;")
        layout.addWidget(body)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        close = QPushButton("Close")
        close.setObjectName("PrimaryButton")
        close.clicked.connect(self.accept)
        buttons.addWidget(close)
        layout.addLayout(buttons)
