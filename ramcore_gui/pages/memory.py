"""Memory page: the RAM allocation loop, plus a live view of system memory."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QDoubleSpinBox, QHBoxLayout

from .. import fmt, theme
from ..engine.controller import StressConfig
from ..widgets.cards import Card, Meter, StatTile
from ..widgets.chart import LiveChart
from ..widgets.controls import Banner, Field, LoadCard
from .base import Page

GB = 1024 ** 3


class MemoryPage(Page):
    """Configure the allocator and watch memory pressure while it runs."""

    configChanged = Signal()

    def __init__(self, total_ram_bytes: int, parent=None):
        super().__init__(
            "Memory",
            "Repeatedly claims a random amount of RAM, holds it resident, then "
            "releases it.",
            parent)

        self._total_gb = max(1.0, total_ram_bytes / GB)

        self.content.addWidget(Banner(
            f"This machine has {self._total_gb:.1f} GB of RAM. Asking for more "
            f"than is free pushes Windows into the page file, which makes the "
            f"whole system crawl until the allocation is released. RamCore caps "
            f"each cycle to what is actually free, but leave headroom anyway.",
            theme.WARNING))

        self.content.addWidget(self._build_load_card())
        self.content.addWidget(self._build_live_card())
        self.content.addStretch(1)

    # ------------------------------------------------------------ build ---

    def _build_load_card(self) -> LoadCard:
        self.card = LoadCard(
            "Memory load",
            "Each cycle picks a random size in this range, writes to every page "
            "so it becomes resident, holds it, then frees it.",
            enabled=False)

        default_max = min(19.0, round(self._total_gb * 0.6, 1))
        default_min = min(5.0, max(0.5, round(default_max / 3, 1)))

        self.min_gb = QDoubleSpinBox()
        self.min_gb.setRange(0.1, self._total_gb)
        self.min_gb.setSingleStep(0.5)
        self.min_gb.setDecimals(1)
        self.min_gb.setSuffix(" GB")
        self.min_gb.setValue(default_min)
        self.min_gb.valueChanged.connect(self._on_range_changed)
        self.card.add_field(Field("Minimum per cycle", self.min_gb))

        self.max_gb = QDoubleSpinBox()
        self.max_gb.setRange(0.1, self._total_gb)
        self.max_gb.setSingleStep(0.5)
        self.max_gb.setDecimals(1)
        self.max_gb.setSuffix(" GB")
        self.max_gb.setValue(default_max)
        self.max_gb.valueChanged.connect(self._on_range_changed)
        self._max_field = Field("Maximum per cycle", self.max_gb)
        self.card.add_field(self._max_field)

        self.hold = QDoubleSpinBox()
        self.hold.setRange(0.0, 600.0)
        self.hold.setSingleStep(1.0)
        self.hold.setDecimals(0)
        self.hold.setSuffix(" s")
        self.hold.setValue(5)
        self.hold.valueChanged.connect(lambda _: self.configChanged.emit())
        self.card.add_field(Field(
            "Hold each allocation", self.hold,
            "How long to keep the memory resident before releasing it."))

        self.card.toggled.connect(lambda _: self.configChanged.emit())
        self._on_range_changed()
        return self.card

    def _build_live_card(self) -> Card:
        card = Card("System memory", "Reported by Windows, for the whole machine.")

        tiles = QHBoxLayout()
        tiles.setSpacing(14)
        self.used_tile = StatTile("In use", "GB")
        tiles.addWidget(self.used_tile)
        self.free_tile = StatTile("Available", "GB")
        tiles.addWidget(self.free_tile)
        self.held_tile = StatTile("Held by RamCore", "GB")
        tiles.addWidget(self.held_tile)
        self.swap_tile = StatTile("Page file in use", "GB")
        tiles.addWidget(self.swap_tile)
        card.body.addLayout(tiles)

        self.meter = Meter("Memory in use")
        card.body.addWidget(self.meter)

        self.chart = LiveChart(unit="%", colors=[theme.SERIES_2], fixed_max=100.0)
        self.chart.setMinimumHeight(150)
        card.body.addWidget(self.chart)
        return card

    # ----------------------------------------------------------- events ---

    def _on_range_changed(self) -> None:
        # Keep the range coherent without fighting the user mid-edit.
        if self.min_gb.value() > self.max_gb.value():
            self._max_field.set_hint(
                "Maximum is below the minimum — RamCore will swap them.")
        else:
            self._max_field.set_hint(
                f"Capped to free memory at run time "
                f"(this machine has {self._total_gb:.1f} GB total).")
        self.configChanged.emit()

    def on_telemetry(self, snapshot: dict) -> None:
        used = snapshot.get("ram_used", 0)
        total = snapshot.get("ram_total", 0)
        percent = snapshot.get("ram_percent", 0.0)

        # One decimal across the whole tile row — mixed precision between
        # neighbouring tiles reads as inconsistency, not extra detail.
        self.used_tile.set_value(f"{used / GB:.1f}")
        self.free_tile.set_value(f"{max(0.0, (total - used) / GB):.1f}")
        swap_total = snapshot.get("swap_total", 0)
        if swap_total:
            self.swap_tile.set_value(f"{snapshot.get('swap_used', 0) / GB:.1f}")
        else:
            self.swap_tile.set_value("—")

        color, word = theme.load_status(percent)
        self.meter.set_value(
            percent, f"{fmt.gigabytes(used)} of {fmt.gigabytes(total)}  ·  {word}",
            color)
        self.chart.push(percent)

    def on_sample(self, metrics: dict) -> None:
        from ..engine import protocol as P
        data = metrics.get(P.RAM)
        self.held_tile.set_value(f"{data['value']:.1f}" if data else "—")

    def on_run_finished(self) -> None:
        self.held_tile.set_value("—")

    # ----------------------------------------------------------- config ---

    def apply_to(self, config: StressConfig) -> None:
        config.ram_enabled = self.card.enabled
        config.ram_min_gb = self.min_gb.value()
        config.ram_max_gb = self.max_gb.value()
        config.ram_hold = self.hold.value()

    def load_from(self, config: StressConfig) -> None:
        self.card.set_enabled(config.ram_enabled)
        self.min_gb.setValue(min(config.ram_min_gb, self._total_gb))
        self.max_gb.setValue(min(config.ram_max_gb, self._total_gb))
        self.hold.setValue(config.ram_hold)

    def set_locked(self, locked: bool) -> None:
        self.card.setEnabled(not locked)

    def on_load_status(self, state: str, detail: str) -> None:
        mapping = {
            "starting": ("Starting", theme.WARNING),
            "running": ("Running", theme.GOOD),
            "skipped": ("Skipped", theme.TEXT_MUTED),
            "failed": ("Failed", theme.CRITICAL),
            "done": ("Ready", theme.TEXT_2),
        }
        if self.card.enabled:
            text, color = mapping.get(state, (state.title(), theme.TEXT_2))
            self.card.set_status(text, color)
