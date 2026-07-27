"""The main window: nav rail, run bar, and the stacked pages."""

from __future__ import annotations

import json

import psutil
from PySide6.QtCore import QSettings, Qt
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import (QHBoxLayout, QLabel, QMainWindow, QMessageBox,
                               QPushButton, QStackedWidget, QVBoxLayout,
                               QWidget)

from . import APP_NAME, APP_ORG, fmt, theme
from .dialogs import AboutDialog, SafetyDialog
from .engine import protocol as P
from .engine.controller import StressConfig, StressController
from .engine.sensors import TelemetrySampler
from .pages.dashboard import DashboardPage
from .pages.log import LogPage
from .pages.memory import MemoryPage
from .pages.stress import StressPage
from .pages.system import SystemPage
from .widgets.cards import StatusPill
from .widgets.icons import app_icon, make_icon
from .widgets.navrail import NavRail


class RunBar(QWidget):
    """Persistent header: run state, clock, and the Start/Stop button.

    It lives outside the pages so a run can be started or stopped from
    anywhere in the app — you should never have to navigate to reach Stop.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("RunBar")
        self.setFixedHeight(66)
        # Scoped to #RunBar: an unscoped rule here would be inherited by every
        # child, overriding the app stylesheet and hollowing out the button.
        self.setStyleSheet(
            f"QWidget#RunBar {{ background: {theme.SURFACE};"
            f" border-bottom: 1px solid {theme.BORDER}; }}")

        layout = QHBoxLayout(self)
        layout.setContentsMargins(28, 0, 28, 0)
        layout.setSpacing(20)

        self.state = StatusPill("Idle", theme.TEXT_MUTED)
        layout.addWidget(self.state)

        self.clock = QLabel("")
        self.clock.setStyleSheet(f"color: {theme.TEXT_2}; font-size: 12px;")
        layout.addWidget(self.clock)
        layout.addStretch(1)

        self.summary = QLabel("")
        self.summary.setStyleSheet(f"color: {theme.TEXT_MUTED}; font-size: 12px;")
        layout.addWidget(self.summary)

        self.action = QPushButton("  Start")
        self.action.setObjectName("PrimaryButton")
        self.action.setIcon(make_icon("play", "#ffffff", 15))
        self.action.setCursor(Qt.CursorShape.PointingHandCursor)
        self.action.setMinimumWidth(128)
        layout.addWidget(self.action)

    def set_idle(self, summary: str) -> None:
        self.state.set_state("Idle", theme.TEXT_MUTED)
        self.clock.setText("")
        self.summary.setText(summary)
        self.action.setText("  Start")
        self.action.setObjectName("PrimaryButton")
        self.action.setIcon(make_icon("play", "#ffffff", 15))
        self._restyle()

    def set_running(self) -> None:
        self.state.set_state("Running", theme.GOOD)
        self.action.setText("  Stop")
        self.action.setObjectName("DangerButton")
        self.action.setIcon(make_icon("stop", "#ffffff", 15))
        self._restyle()

    def set_stopping(self) -> None:
        self.state.set_state("Stopping…", theme.WARNING)
        self.action.setEnabled(False)

    def _restyle(self) -> None:
        # Re-apply the sheet so the new objectName takes effect.
        self.action.setEnabled(True)
        self.action.style().unpolish(self.action)
        self.action.style().polish(self.action)


class MainWindow(QMainWindow):
    """Wires the pages, the controller and the telemetry sampler together."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"{APP_NAME} — CPU, GPU and memory stress tester")
        self.setWindowIcon(app_icon())
        self.resize(1280, 860)
        self.setMinimumSize(1000, 680)

        self._settings = QSettings(APP_ORG, APP_NAME)
        self._controller = StressController(self)
        self._sampler = TelemetrySampler(parent=self)

        root = QWidget()
        root.setObjectName("Root")
        root_layout = QHBoxLayout(root)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        self._rail = NavRail()
        root_layout.addWidget(self._rail)

        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(0)

        self.run_bar = RunBar()
        right_layout.addWidget(self.run_bar)

        self._stack = QStackedWidget()
        right_layout.addWidget(self._stack, 1)
        root_layout.addWidget(right, 1)
        self.setCentralWidget(root)

        self._build_pages()
        self._build_rail_footer()
        self._connect()
        self._restore()

        self._sampler.start()
        self._sync_config()

    # ------------------------------------------------------------ build ---

    def _build_pages(self) -> None:
        total_ram = psutil.virtual_memory().total
        self.dashboard = DashboardPage()
        self.stress = StressPage()
        self.memory = MemoryPage(total_ram)
        self.system = SystemPage()
        self.log = LogPage()

        for icon, name, page in (
            ("dashboard", "Dashboard", self.dashboard),
            ("bolt", "Stress test", self.stress),
            ("chip", "Memory", self.memory),
            ("info", "System", self.system),
            ("log", "Log", self.log),
        ):
            self._rail.add_page(icon, name)
            self._stack.addWidget(page)

    def _build_rail_footer(self) -> None:
        self._sensor_label = QLabel("Sensors: probing…")
        self._sensor_label.setObjectName("BrandVersion")
        self._sensor_label.setWordWrap(True)
        self._rail.footer.addWidget(self._sensor_label)

        about = QPushButton("About")
        about.clicked.connect(lambda: AboutDialog(self).exec())
        self._rail.footer.addWidget(about)

    def _connect(self) -> None:
        self._rail.navigated.connect(self._stack.setCurrentIndex)
        self.run_bar.action.clicked.connect(self._on_action)

        self._controller.runStarted.connect(self._on_run_started)
        self._controller.runFinished.connect(self._on_run_finished)
        self._controller.tick.connect(self._on_tick)
        self._controller.sample.connect(self._on_sample)
        self._controller.logged.connect(self._on_logged)
        self._controller.loadStatus.connect(self._on_load_status)

        self._sampler.sample.connect(self._on_telemetry)
        self._sampler.sourcesResolved.connect(self._on_sensors_resolved)

        self.stress.configChanged.connect(self._sync_config)
        self.memory.configChanged.connect(self._sync_config)

    # -------------------------------------------------------- settings ----

    def _restore(self) -> None:
        raw = self._settings.value("config", "")
        if raw:
            try:
                config = StressConfig.from_dict(json.loads(raw))
            except (ValueError, TypeError):
                config = StressConfig()
            self.stress.load_from(config)
            self.memory.load_from(config)

        geometry = self._settings.value("geometry")
        if geometry:
            self.restoreGeometry(geometry)

    def _persist(self) -> None:
        self._settings.setValue("config", json.dumps(self._current_config().to_dict()))
        self._settings.setValue("geometry", self.saveGeometry())

    def _current_config(self) -> StressConfig:
        config = StressConfig()
        self.stress.apply_to(config)
        self.memory.apply_to(config)
        return config

    def _sync_config(self) -> None:
        config = self._current_config()
        sources = config.active_sources()
        self.dashboard.set_loads(sources)

        if not sources:
            summary = "No loads enabled"
        else:
            names = ", ".join(P.SOURCE_LABELS[s] for s in sources)
            length = (fmt.duration(config.duration) if config.duration
                      else "no time limit")
            summary = f"{names}  ·  {length}"
        if not self._controller.is_running:
            self.run_bar.summary.setText(summary)
            self.run_bar.action.setEnabled(bool(sources))
            self.run_bar.action.setToolTip(
                "" if sources else "Enable at least one load on the Stress test "
                                   "or Memory page.")

    # ----------------------------------------------------------- actions ---

    def _on_action(self) -> None:
        if self._controller.is_running:
            self.run_bar.set_stopping()
            self._controller.stop()
            return

        if not self._settings.value("safety_acknowledged", False, type=bool):
            if SafetyDialog(self).exec() != SafetyDialog.DialogCode.Accepted:
                return
            self._settings.setValue("safety_acknowledged", True)

        config = self._current_config()
        if config.gpu_decode_enabled and not config.video_path:
            QMessageBox.information(
                self, "Choose a video file",
                "The GPU video-decode load needs a file to decode. Pick one on "
                "the Stress test page, or switch that load off.")
            return

        self._persist()
        if not self._controller.start(config):
            QMessageBox.information(
                self, "Nothing to run",
                "Enable at least one load on the Stress test or Memory page.")

    def _on_run_started(self) -> None:
        self.run_bar.set_running()
        self.stress.set_locked(True)
        self.memory.set_locked(True)
        self.dashboard.on_run_started()
        self._rail.select(0)
        self._stack.setCurrentIndex(0)

    def _on_run_finished(self, elapsed: float) -> None:
        self.stress.set_locked(False)
        self.memory.set_locked(False)
        self.dashboard.on_run_finished(elapsed)
        self.memory.on_run_finished()
        self.run_bar.set_idle(f"Last run: {fmt.duration(elapsed)}")
        self._sync_config()

    def _on_tick(self, elapsed: float, remaining: float) -> None:
        self.dashboard.on_tick(elapsed, remaining)
        if remaining >= 0:
            self.run_bar.clock.setText(
                f"{fmt.duration(elapsed)} elapsed  ·  {fmt.duration(remaining)} left")
        else:
            self.run_bar.clock.setText(f"{fmt.duration(elapsed)} elapsed")

    def _on_sample(self, metrics: dict) -> None:
        self.dashboard.on_sample(metrics)
        self.memory.on_sample(metrics)

    def _on_logged(self, source: str, level: str, text: str) -> None:
        self.log.append(source, level, text)

    def _on_load_status(self, source: str, state: str, detail: str) -> None:
        self.dashboard.on_load_status(source, state, detail)
        if source == P.RAM:
            self.memory.on_load_status(state, detail)
        else:
            self.stress.on_load_status(source, state, detail)

    def _on_telemetry(self, snapshot: dict) -> None:
        self.dashboard.on_telemetry(snapshot)
        self.memory.on_telemetry(snapshot)

    def _on_sensors_resolved(self, names: str) -> None:
        self._sensor_label.setText(f"Sensors: {names}" if names
                                   else "Sensors: none detected")
        self._sensor_label.setToolTip(
            "Windows exposes no standard temperature API. RamCore reads "
            "nvidia-smi and LibreHardwareMonitor when they are present."
            if not names else f"Reading temperatures from {names}.")

    # ---------------------------------------------------------- shutdown ---

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: D102, N802
        if self._controller.is_running:
            answer = QMessageBox.question(
                self, "A run is in progress",
                "A stress run is still going. Stop it and close RamCore?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No)
            if answer != QMessageBox.StandardButton.Yes:
                event.ignore()
                return

        self._persist()
        self._controller.shutdown()
        self.system.shutdown()
        self._sampler.stop()
        self._sampler.wait(2000)
        event.accept()
