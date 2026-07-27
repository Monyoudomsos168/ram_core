"""Dashboard: run state, system load, and live throughput per load.

The throughput plots are **small multiples** — one card per load, each with its
own scale, because the loads report in different units (Mops/s, GFLOP/s, FPS,
GB). Putting two of those on one pair of axes would be a dual-axis chart, which
is never the right answer. Identity comes from each card's title, so the plots
share a single hue and carry no legend.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QGridLayout, QHBoxLayout, QLabel, QVBoxLayout,
                               QWidget)

from .. import fmt, theme
from ..engine import protocol as P
from ..engine.controller import UNITS
from ..widgets.cards import Card, ChartCard, CoreGrid, Meter, StatusPill
from ..widgets.controls import Banner
from .base import Page

_STATE_COLORS = {
    P.STARTING: (theme.WARNING, "Starting"),
    P.RUNNING: (theme.GOOD, "Running"),
    P.SKIPPED: (theme.TEXT_MUTED, "Skipped"),
    P.FAILED: (theme.CRITICAL, "Failed"),
    P.DONE: (theme.TEXT_2, "Stopped"),
}


class _Legend(QWidget):
    """Dot + name per series. Text stays in text ink; the dot carries identity."""

    def __init__(self, entries: list[tuple[str, str]], parent=None):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(16)
        for name, color in entries:
            item = QHBoxLayout()
            item.setSpacing(6)
            dot = QWidget()
            dot.setFixedSize(8, 8)
            dot.setStyleSheet(f"background: {color}; border-radius: 4px;")
            item.addWidget(dot)
            label = QLabel(name)
            label.setStyleSheet(f"color: {theme.TEXT_2}; font-size: 11px;")
            item.addWidget(label)
            layout.addLayout(item)
        layout.addStretch(1)


class DashboardPage(Page):
    """The page the app opens on."""

    def __init__(self, parent=None):
        super().__init__("Dashboard",
                         "Live view of the current run and what the machine is doing.",
                         parent)

        self._charts: dict[str, ChartCard] = {}
        self._status_pills: dict[str, StatusPill] = {}
        self._sources: list[str] = []
        self._peak_temp = 0.0

        self.content.addWidget(self._build_run_card())
        self.content.addWidget(self._build_system_card())

        self._throughput_title = QLabel("Throughput")
        self._throughput_title.setObjectName("SectionTitle")
        self.content.addWidget(self._throughput_title)

        self._throughput_hint = QLabel(
            "Each load is plotted on its own scale — the units differ, so they "
            "are never combined onto shared axes.")
        self._throughput_hint.setObjectName("SectionHint")
        self._throughput_hint.setWordWrap(True)
        self.content.addWidget(self._throughput_hint)

        grid_holder = QWidget()
        self._grid = QGridLayout(grid_holder)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setSpacing(14)
        self.content.addWidget(grid_holder)
        self.content.addStretch(1)

    # ------------------------------------------------------------ build ---

    def _build_run_card(self) -> Card:
        card = Card("Current run")
        self._run_state = StatusPill("Idle", theme.TEXT_MUTED)
        card.add_header_widget(self._run_state)

        row = QHBoxLayout()
        row.setSpacing(28)

        elapsed_column = QVBoxLayout()
        elapsed_column.setSpacing(0)
        caption = QLabel("Elapsed")
        caption.setObjectName("TileLabel")
        elapsed_column.addWidget(caption)
        # The one hero figure on this view.
        self._elapsed = QLabel("00:00")
        self._elapsed.setObjectName("HeroValue")
        elapsed_column.addWidget(self._elapsed)
        row.addLayout(elapsed_column)

        detail_column = QVBoxLayout()
        detail_column.setSpacing(8)
        detail_column.addStretch(1)
        self._remaining = QLabel("Not running")
        self._remaining.setObjectName("PageSubtitle")
        detail_column.addWidget(self._remaining)
        self._progress = Meter("Progress")
        self._progress.setMinimumHeight(34)
        # Hidden while idle: an empty track still reads as a filled bar, which
        # would suggest a run is under way.
        self._progress.setVisible(False)
        detail_column.addWidget(self._progress)
        row.addLayout(detail_column, 1)
        card.body.addLayout(row)

        self._loads_row = QHBoxLayout()
        self._loads_row.setSpacing(20)
        self._loads_row.setContentsMargins(0, 6, 0, 0)
        card.body.addLayout(self._loads_row)
        return card

    def _build_system_card(self) -> Card:
        card = Card("System load",
                    "Measured by the operating system, independent of the stress engine.")
        card.add_header_widget(_Legend([("CPU", theme.SERIES_1),
                                        ("Memory", theme.SERIES_2)]))

        meters = QHBoxLayout()
        meters.setSpacing(22)
        self._cpu_meter = Meter("CPU utilisation")
        meters.addWidget(self._cpu_meter, 1)
        self._ram_meter = Meter("Memory in use")
        meters.addWidget(self._ram_meter, 1)
        card.body.addLayout(meters)

        # CPU% and memory% share one unit and one 0–100 scale, so they belong
        # on a single pair of axes.
        from ..widgets.chart import LiveChart
        self._system_chart = LiveChart(
            unit="%", colors=[theme.SERIES_1, theme.SERIES_2],
            names=["CPU", "Memory"], fixed_max=100.0)
        self._system_chart.setMinimumHeight(150)
        card.body.addWidget(self._system_chart)

        self._cores = CoreGrid()
        card.body.addWidget(self._cores)

        self._temp_row = QHBoxLayout()
        self._temp_row.setSpacing(22)
        card.body.addLayout(self._temp_row)

        self._temp_note = Banner(
            "No temperature sensor is readable on this machine. Windows exposes "
            "no standard temperature API — install and run LibreHardwareMonitor, "
            "or use an NVIDIA GPU, and RamCore will pick the readings up "
            "automatically. Watch the run yourself in the meantime.",
            theme.TEXT_MUTED, "info")
        card.body.addWidget(self._temp_note)
        return card

    # ------------------------------------------------------------ config ---

    def set_loads(self, sources: list[str]) -> None:
        """Rebuild the throughput grid and the per-load status row."""
        if sources == self._sources:
            return
        self._sources = list(sources)

        while self._grid.count():
            item = self._grid.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        # Stretch factors survive widget removal — clear them so a shrinking
        # config does not inherit rows from a larger one.
        for row in range(self._grid.rowCount()):
            self._grid.setRowStretch(row, 0)
        for column in range(self._grid.columnCount()):
            self._grid.setColumnStretch(column, 0)
        while self._loads_row.count():
            item = self._loads_row.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
            elif item.layout():
                _clear_layout(item.layout())
        self._charts.clear()
        self._status_pills.clear()

        for index, source in enumerate(sources):
            label = P.SOURCE_LABELS[source]
            card = ChartCard(label, UNITS.get(source, ""),
                             subtitle=_SUBTITLES.get(source, ""))
            card.reset("Starts reporting once the run begins")
            self._grid.addWidget(card, index // 2, index % 2)
            # Even rows and columns so a trailing odd card does not stretch.
            self._grid.setRowStretch(index // 2, 1)
            self._grid.setColumnStretch(index % 2, 1)
            self._charts[source] = card

            column = QVBoxLayout()
            column.setSpacing(2)
            name = QLabel(label)
            name.setObjectName("TileLabel")
            column.addWidget(name)
            pill = StatusPill("Ready", theme.TEXT_2)
            column.addWidget(pill)
            self._status_pills[source] = pill
            self._loads_row.addLayout(column)

        self._loads_row.addStretch(1)
        has_loads = bool(sources)
        self._throughput_title.setVisible(has_loads)
        self._throughput_hint.setVisible(has_loads)

    # ------------------------------------------------------------ events ---

    def on_run_started(self) -> None:
        self._peak_temp = 0.0
        self._progress.setVisible(True)
        self._run_state.set_state("Running", theme.GOOD)
        for source, card in self._charts.items():
            card.reset("Waiting for the first sample…")
        for pill in self._status_pills.values():
            pill.set_state("Starting", theme.WARNING)

    def on_run_finished(self, elapsed: float) -> None:
        self._run_state.set_state("Idle", theme.TEXT_MUTED)
        self._remaining.setText(f"Last run: {fmt.duration(elapsed)}")
        self._progress.setVisible(False)

    def on_tick(self, elapsed: float, remaining: float) -> None:
        self._elapsed.setText(fmt.duration(elapsed))
        if remaining >= 0:
            total = elapsed + remaining
            self._remaining.setText(f"{fmt.duration(remaining)} remaining "
                                    f"of {fmt.duration(total)}")
            percent = 100.0 * elapsed / total if total else 0.0
            self._progress.set_value(percent, f"{percent:.0f}%", theme.ACCENT)
        else:
            self._remaining.setText("Running until you stop it")
            self._progress.set_value(100, "No time limit", theme.ACCENT)

    def on_sample(self, metrics: dict) -> None:
        for source, card in self._charts.items():
            data = metrics.get(source)
            if data is not None:
                card.push(data["value"])

    def on_load_status(self, source: str, state: str, detail: str) -> None:
        pill = self._status_pills.get(source)
        if pill is None:
            return
        color, text = _STATE_COLORS.get(state, (theme.TEXT_2, state.title()))
        pill.set_state(text, color)
        card = self._charts.get(source)
        if card is not None and detail:
            card.set_subtitle(detail)
        if card is not None and state == P.SKIPPED:
            card.reset(detail or "Not available on this machine")

    def on_telemetry(self, snapshot: dict) -> None:
        cpu = snapshot.get("cpu_percent", 0.0)
        ram_percent = snapshot.get("ram_percent", 0.0)
        used, total = snapshot.get("ram_used", 0), snapshot.get("ram_total", 0)

        color, word = theme.load_status(cpu)
        self._cpu_meter.set_value(cpu, f"{cpu:.0f}%  ·  {word}", color)
        ram_color, ram_word = theme.load_status(ram_percent)
        self._ram_meter.set_value(
            ram_percent,
            f"{fmt.gigabytes(used)} of {fmt.gigabytes(total)}  ·  {ram_word}",
            ram_color)

        self._system_chart.push(cpu, ram_percent)
        self._cores.set_values(snapshot.get("cpu_per_core", []))
        self._update_temps(snapshot.get("temps", {}))

    def _update_temps(self, temps: dict) -> None:
        has_temps = bool(temps)
        self._temp_note.setVisible(not has_temps)
        _clear_layout(self._temp_row)
        if not has_temps:
            return
        for name, celsius in list(temps.items())[:4]:
            color, word = theme.temperature_status(celsius)
            meter = Meter(name)
            # 100 °C as full scale keeps the bars comparable between sensors.
            meter.set_value(min(100.0, celsius), f"{celsius:.0f} °C  ·  {word}", color)
            self._temp_row.addWidget(meter, 1)


_SUBTITLES = {
    P.CPU: "All worker processes combined",
    P.GPU_COMPUTE: "OpenCL FMA, transcendental and bandwidth kernels",
    P.GPU_3D: "Offscreen instanced cubes with a heavy fragment shader",
    P.GPU_DECODE: "NVDEC hardware video decode",
    P.RAM: "Currently resident allocation",
}


def _clear_layout(layout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        if item.widget():
            item.widget().deleteLater()
        elif item.layout():
            _clear_layout(item.layout())
