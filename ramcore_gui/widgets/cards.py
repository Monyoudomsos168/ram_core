"""Cards, stat tiles, meters and status pills."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (QFrame, QGridLayout, QHBoxLayout, QLabel,
                               QSizePolicy, QVBoxLayout, QWidget)

from .. import fmt, theme
from .chart import LiveChart
from .icons import paint_icon


def _blend(color: str, over: str, alpha: float) -> QColor:
    """``color`` at ``alpha`` composited over ``over`` — an opaque tint."""
    top, base = QColor(color), QColor(over)
    return QColor(
        round(top.red() * alpha + base.red() * (1 - alpha)),
        round(top.green() * alpha + base.green() * (1 - alpha)),
        round(top.blue() * alpha + base.blue() * (1 - alpha)),
    )


class Card(QFrame):
    """A titled surface. Content goes into :attr:`body`."""

    def __init__(self, title: str = "", subtitle: str = "", parent=None):
        super().__init__(parent)
        self.setObjectName("Card")

        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, 14, 16, 14)
        outer.setSpacing(10)

        self.header = QHBoxLayout()
        self.header.setSpacing(8)
        text_column = QVBoxLayout()
        text_column.setSpacing(1)

        self.title_label = QLabel(title)
        self.title_label.setObjectName("CardTitle")
        text_column.addWidget(self.title_label)

        self.subtitle_label = QLabel(subtitle)
        self.subtitle_label.setObjectName("CardSubtitle")
        self.subtitle_label.setVisible(bool(subtitle))
        text_column.addWidget(self.subtitle_label)

        self.header.addLayout(text_column)
        self.header.addStretch(1)
        if title:
            outer.addLayout(self.header)

        self.body = QVBoxLayout()
        self.body.setSpacing(10)
        outer.addLayout(self.body)

    def set_subtitle(self, text: str) -> None:
        self.subtitle_label.setText(text)
        self.subtitle_label.setVisible(bool(text))

    def add_header_widget(self, widget: QWidget) -> None:
        self.header.addWidget(widget)


class StatusPill(QWidget):
    """A coloured dot plus a word. The word is what carries the meaning."""

    def __init__(self, text: str = "Idle", color: str = theme.TEXT_2, parent=None):
        super().__init__(parent)
        self._color = color
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(7)

        self._dot = QWidget()
        self._dot.setFixedSize(9, 9)
        self._apply_dot()
        layout.addWidget(self._dot)

        self._label = QLabel(text)
        self._label.setStyleSheet(f"color: {theme.TEXT_2}; font-size: 12px;")
        layout.addWidget(self._label)

    def _apply_dot(self) -> None:
        self._dot.setStyleSheet(
            f"background: {self._color}; border-radius: 4px;")

    def set_state(self, text: str, color: str) -> None:
        self._color = color
        self._apply_dot()
        self._label.setText(text)


class StatTile(QFrame):
    """Label · value · unit, with an optional status word underneath."""

    def __init__(self, label: str, unit: str = "", parent=None):
        super().__init__(parent)
        self.setObjectName("Card")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 13, 16, 13)
        layout.setSpacing(3)

        self._label = QLabel(label)
        self._label.setObjectName("TileLabel")
        layout.addWidget(self._label)

        value_row = QHBoxLayout()
        value_row.setSpacing(5)
        value_row.setAlignment(Qt.AlignmentFlag.AlignBottom)

        self._value = QLabel("—")
        self._value.setObjectName("TileValue")
        value_row.addWidget(self._value)

        self._unit = QLabel(unit)
        self._unit.setObjectName("TileUnit")
        self._unit.setContentsMargins(0, 0, 0, 5)
        value_row.addWidget(self._unit)
        value_row.addStretch(1)
        layout.addLayout(value_row)

        self._status = QLabel("")
        self._status.setObjectName("CardSubtitle")
        self._status.setVisible(False)
        layout.addWidget(self._status)

    def set_value(self, value, unit: str | None = None) -> None:
        self._value.setText(value if isinstance(value, str) else fmt.compact(value))
        if unit is not None:
            self._unit.setText(unit)

    def set_status(self, text: str, color: str = theme.TEXT_MUTED) -> None:
        self._status.setText(text)
        self._status.setStyleSheet(f"color: {color}; font-size: 11px;")
        self._status.setVisible(bool(text))

    def clear(self) -> None:
        self._value.setText("—")
        self._status.setVisible(False)


class Meter(QWidget):
    """Horizontal bar: label, value, and a fill whose colour carries severity.

    The unfilled track is a lighter step of the fill's own hue, so the state
    reads across the whole bar rather than only the filled part.
    """

    def __init__(self, label: str = "", parent=None):
        super().__init__(parent)
        self._label = label
        self._detail = ""
        self._percent = 0.0
        self._color = theme.SERIES_1
        self.setMinimumHeight(38)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_value(self, percent: float, detail: str = "",
                  color: str | None = None) -> None:
        self._percent = max(0.0, min(100.0, percent))
        self._detail = detail
        if color:
            self._color = color
        self.update()

    def set_label(self, text: str) -> None:
        self._label = text
        self.update()

    def paintEvent(self, event) -> None:  # noqa: D102
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        font = QFont(self.font())
        font.setPointSizeF(9.0)
        painter.setFont(font)

        painter.setPen(QColor(theme.TEXT_2))
        painter.drawText(QRectF(0, 0, self.width() * 0.6, 17),
                         int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                         self._label)
        if self._detail:
            painter.setPen(QColor(theme.TEXT_MUTED))
            painter.drawText(QRectF(self.width() * 0.4, 0, self.width() * 0.6, 17),
                             int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter),
                             self._detail)

        track = QRectF(0, 22, self.width(), 7)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(_blend(self._color, theme.SURFACE, 0.18))
        painter.drawRoundedRect(track, 3.5, 3.5)

        if self._percent > 0:
            width = max(7.0, track.width() * self._percent / 100.0)
            painter.setBrush(QColor(self._color))
            painter.drawRoundedRect(QRectF(0, 22, width, 7), 3.5, 3.5)
        painter.end()


class CoreGrid(QWidget):
    """Per-core utilisation as a row of small vertical bars."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._values: list[float] = []
        self.setMinimumHeight(56)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_values(self, values: list[float]) -> None:
        self._values = list(values)
        self.update()

    def paintEvent(self, event) -> None:  # noqa: D102
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        if not self._values:
            painter.setPen(QColor(theme.TEXT_MUTED))
            painter.drawText(self.rect(), int(Qt.AlignmentFlag.AlignCenter),
                             "Waiting for data…")
            painter.end()
            return

        count = len(self._values)
        gap = 3.0
        # Cap the bar width so a low core count does not produce huge slabs
        # that read as blocks of colour rather than a set of readings.
        width = min(18.0, max(2.0, (self.width() - gap * (count - 1)) / count))
        height = self.height() - 14

        font = QFont(self.font())
        font.setPointSizeF(8.0)
        painter.setFont(font)

        for i, value in enumerate(self._values):
            x = i * (width + gap)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(_blend(theme.SERIES_1, theme.SURFACE, 0.18))
            painter.drawRoundedRect(QRectF(x, 0, width, height), 2, 2)

            filled = height * max(0.0, min(100.0, value)) / 100.0
            if filled > 0:
                painter.setBrush(QColor(theme.SERIES_1))
                painter.drawRoundedRect(
                    QRectF(x, height - filled, width, filled), 2, 2)

        painter.setPen(QColor(theme.TEXT_MUTED))
        painter.drawText(QRectF(0, height + 1, self.width(), 13),
                         int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                         f"{count} logical cores")
        painter.end()


class ChartCard(Card):
    """A card whose body is a :class:`LiveChart`, with the current value in the
    header. The title names the series, so a single-series plot needs no legend."""

    def __init__(self, title: str, unit: str, subtitle: str = "",
                 color: str = theme.SERIES_1, fixed_max: float | None = None,
                 parent=None):
        super().__init__(title, subtitle, parent)
        self.unit = unit

        self.value_label = QLabel("—")
        self.value_label.setStyleSheet(
            f"color: {theme.TEXT}; font-size: 19px; font-weight: 600;")
        self.unit_label = QLabel(unit)
        self.unit_label.setObjectName("CardSubtitle")
        self.unit_label.setContentsMargins(0, 0, 0, 3)

        value_row = QHBoxLayout()
        value_row.setSpacing(4)
        value_row.setAlignment(Qt.AlignmentFlag.AlignBottom)
        value_row.addWidget(self.value_label)
        value_row.addWidget(self.unit_label)
        holder = QWidget()
        holder.setLayout(value_row)
        self.add_header_widget(holder)

        self.chart = LiveChart(unit=unit, colors=[color], fixed_max=fixed_max)
        self.body.addWidget(self.chart)

    def push(self, value: float) -> None:
        self.chart.push(value)
        self.value_label.setText(fmt.compact(value))

    def reset(self, note: str = "") -> None:
        self.chart.clear()
        self.value_label.setText("—")
        if note:
            self.chart.set_placeholder(note)


class EmptyState(QWidget):
    """Centred icon + message, for a page with nothing to show yet."""

    def __init__(self, icon: str, title: str, message: str, parent=None):
        super().__init__(parent)
        self._icon = icon
        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.setSpacing(6)

        spacer = QWidget()
        spacer.setFixedHeight(46)
        layout.addWidget(spacer, alignment=Qt.AlignmentFlag.AlignHCenter)

        heading = QLabel(title)
        heading.setStyleSheet(
            f"color: {theme.TEXT}; font-size: 15px; font-weight: 600;")
        heading.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(heading)

        body = QLabel(message)
        body.setObjectName("SectionHint")
        body.setAlignment(Qt.AlignmentFlag.AlignCenter)
        body.setWordWrap(True)
        body.setMaximumWidth(420)
        layout.addWidget(body, alignment=Qt.AlignmentFlag.AlignHCenter)

    def paintEvent(self, event) -> None:  # noqa: D102
        painter = QPainter(self)
        rect = self.rect()
        size = 46
        top = rect.center().y() - 74
        paint_icon(painter, self._icon,
                   QRectF(rect.center().x() - size / 2, top, size, size),
                   theme.TEXT_MUTED, opacity=0.5)
        painter.end()


__all__ = ["Card", "ChartCard", "CoreGrid", "EmptyState", "Meter", "StatTile",
           "StatusPill", "QGridLayout"]
