"""A live time-series chart, painted directly with QPainter.

Mark specs follow the project's visualisation rules:

* 2px line, round join/cap; area wash at ~10% opacity — never a saturated block.
* End marker r=5 (≥8px) carrying a 2px ring in the surface colour so it stays
  legible where it crosses the line.
* Gridlines are hairline, solid and one step off the surface — recessive.
* Axis text wears muted *text* ink, never the series colour; identity comes
  from the coloured mark, and from the card title above the plot.
* A crosshair + tooltip on hover, because a chart on screen is interactive.

Charts are used as small multiples (one per load), so each carries a single
series and needs no legend. The two-series overload exists only for the
CPU-vs-memory comparison, which does get a legend from its card header.
"""

from __future__ import annotations

from collections import deque

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (QColor, QFont, QFontMetrics, QLinearGradient,
                           QPainter, QPainterPath, QPen)
from PySide6.QtWidgets import QSizePolicy, QWidget

from .. import fmt, theme

_PAD_LEFT = 44
_PAD_TOP = 12
_PAD_RIGHT = 14
_PAD_BOTTOM = 20
_GRID_LINES = 4


class LiveChart(QWidget):
    """Scrolling line/area chart fed one sample at a time."""

    hovered = Signal(int)   # index under the cursor, or -1

    def __init__(self, unit: str = "", capacity: int = 90,
                 colors: list[str] | None = None,
                 names: list[str] | None = None,
                 fixed_max: float | None = None,
                 parent=None):
        super().__init__(parent)
        self.unit = unit
        self.capacity = capacity
        self.colors = colors or [theme.SERIES_1]
        self.names = names or [""]
        self.fixed_max = fixed_max
        self._series = [deque(maxlen=capacity) for _ in self.colors]
        # Honour a fixed scale straight away: waiting for the first sample
        # would draw a 0–1 axis on what is meant to be a 0–100 percentage plot.
        self._y_max = fixed_max if fixed_max is not None else 1.0
        self._hover_index = -1
        self._placeholder = "Waiting for data…"

        self.setMinimumHeight(132)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMouseTracking(True)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, False)

    # ----------------------------------------------------------- data ------

    def push(self, *values: float) -> None:
        """Append one sample per series."""
        for i, series in enumerate(self._series):
            series.append(float(values[i]) if i < len(values) else 0.0)
        self._rescale()
        self.update()

    def clear(self) -> None:
        for series in self._series:
            series.clear()
        self._y_max = 1.0
        self._hover_index = -1
        self.update()

    def set_placeholder(self, text: str) -> None:
        self._placeholder = text
        self.update()

    @property
    def latest(self) -> float:
        return self._series[0][-1] if self._series[0] else 0.0

    def _rescale(self) -> None:
        if self.fixed_max is not None:
            self._y_max = self.fixed_max
            return
        peak = max((max(s) for s in self._series if s), default=0.0)
        if peak <= 0:
            self._y_max = 1.0
            return
        # Round the *step* to a clean number and derive the maximum from it.
        # Rounding the maximum instead yields ticks like 1.125K, because a
        # clean maximum divided into four parts usually isn't clean itself.
        step = fmt.nice_ceiling(peak / _GRID_LINES)
        self._y_max = step * _GRID_LINES

    # ---------------------------------------------------------- hover ------

    def _plot_rect(self) -> QRectF:
        return QRectF(_PAD_LEFT, _PAD_TOP,
                      max(1.0, self.width() - _PAD_LEFT - _PAD_RIGHT),
                      max(1.0, self.height() - _PAD_TOP - _PAD_BOTTOM))

    def _index_at(self, x: float) -> int:
        count = len(self._series[0])
        if count < 2:
            return -1
        plot = self._plot_rect()
        ratio = (x - plot.left()) / plot.width()
        index = round(ratio * (count - 1))
        return index if 0 <= index < count else -1

    def mouseMoveEvent(self, event) -> None:  # noqa: D102
        index = self._index_at(event.position().x())
        if index != self._hover_index:
            self._hover_index = index
            self.hovered.emit(index)
            self.update()

    def leaveEvent(self, event) -> None:  # noqa: D102
        if self._hover_index != -1:
            self._hover_index = -1
            self.hovered.emit(-1)
            self.update()

    # ---------------------------------------------------------- paint ------

    def paintEvent(self, event) -> None:  # noqa: D102
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        plot = self._plot_rect()

        self._paint_grid(painter, plot)

        if not self._series[0]:
            self._paint_placeholder(painter, plot)
            painter.end()
            return

        for index, series in enumerate(self._series):
            if len(series) >= 1:
                self._paint_series(painter, plot, series, self.colors[index])

        self._paint_time_axis(painter, plot)
        if self._hover_index >= 0:
            self._paint_hover(painter, plot)
        painter.end()

    def _y_for(self, value: float, plot: QRectF) -> float:
        ratio = 0.0 if self._y_max <= 0 else min(1.0, max(0.0, value / self._y_max))
        return plot.bottom() - ratio * plot.height()

    def _x_for(self, index: int, count: int, plot: QRectF) -> float:
        if count <= 1:
            return plot.right()
        return plot.left() + plot.width() * index / (count - 1)

    def _paint_grid(self, painter: QPainter, plot: QRectF) -> None:
        pen = QPen(QColor(theme.GRID), 1.0)
        pen.setCosmetic(True)
        painter.setPen(pen)

        tick_font = QFont(self.font())
        tick_font.setPointSizeF(8.0)
        # Ticks are a column of numbers, so they get tabular figures.
        tick_font.setStyleHint(QFont.StyleHint.SansSerif)
        metrics = QFontMetrics(tick_font)

        for i in range(_GRID_LINES + 1):
            ratio = i / _GRID_LINES
            y = plot.bottom() - ratio * plot.height()
            painter.setPen(pen)
            painter.drawLine(QPointF(plot.left(), y), QPointF(plot.right(), y))

            label = fmt.axis_tick(self._y_max * ratio)
            painter.setFont(tick_font)
            painter.setPen(QColor(theme.TEXT_MUTED))
            painter.drawText(
                QRectF(0, y - metrics.height() / 2, _PAD_LEFT - 8, metrics.height()),
                int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter),
                label)

    def _paint_series(self, painter: QPainter, plot: QRectF,
                      series: deque, color: str) -> None:
        count = len(series)
        points = [QPointF(self._x_for(i, count, plot), self._y_for(v, plot))
                  for i, v in enumerate(series)]

        # Area wash — the series hue at ~10%, fading out toward the baseline.
        if count >= 2:
            area = QPainterPath()
            area.moveTo(points[0].x(), plot.bottom())
            for point in points:
                area.lineTo(point)
            area.lineTo(points[-1].x(), plot.bottom())
            area.closeSubpath()

            gradient = QLinearGradient(0, plot.top(), 0, plot.bottom())
            top = QColor(color)
            top.setAlphaF(0.18)
            bottom = QColor(color)
            bottom.setAlphaF(0.0)
            gradient.setColorAt(0.0, top)
            gradient.setColorAt(1.0, bottom)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(gradient)
            painter.drawPath(area)

            line = QPainterPath()
            line.moveTo(points[0])
            for point in points[1:]:
                line.lineTo(point)
            pen = QPen(QColor(color), 2.0)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(line)

        # End marker: r=5 with a 2px ring in the surface colour.
        end = points[-1]
        painter.setPen(QPen(QColor(theme.SURFACE), 2.0))
        painter.setBrush(QColor(color))
        painter.drawEllipse(end, 5.0, 5.0)

    def _paint_time_axis(self, painter: QPainter, plot: QRectF) -> None:
        font = QFont(self.font())
        font.setPointSizeF(8.0)
        painter.setFont(font)
        painter.setPen(QColor(theme.TEXT_MUTED))
        span = len(self._series[0])
        painter.drawText(
            QRectF(plot.left(), plot.bottom() + 3, plot.width() / 2, _PAD_BOTTOM),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            f"−{span}s")
        painter.drawText(
            QRectF(plot.center().x(), plot.bottom() + 3, plot.width() / 2, _PAD_BOTTOM),
            int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter),
            "now")

    def _paint_placeholder(self, painter: QPainter, plot: QRectF) -> None:
        painter.setPen(QColor(theme.TEXT_MUTED))
        painter.drawText(plot, int(Qt.AlignmentFlag.AlignCenter), self._placeholder)

    def _paint_hover(self, painter: QPainter, plot: QRectF) -> None:
        count = len(self._series[0])
        if self._hover_index >= count:
            return
        x = self._x_for(self._hover_index, count, plot)

        pen = QPen(QColor(theme.BORDER), 1.0)
        pen.setCosmetic(True)
        painter.setPen(pen)
        painter.drawLine(QPointF(x, plot.top()), QPointF(x, plot.bottom()))

        lines = []
        for index, series in enumerate(self._series):
            if self._hover_index < len(series):
                value = series[self._hover_index]
                name = self.names[index] if index < len(self.names) else ""
                prefix = f"{name}  " if name else ""
                lines.append((prefix + fmt.compact(value) +
                              (f" {self.unit}" if self.unit else ""),
                              self.colors[index]))
            painter.setPen(QPen(QColor(theme.SURFACE), 2.0))
            painter.setBrush(QColor(self.colors[index]))
            if self._hover_index < len(series):
                painter.drawEllipse(
                    QPointF(x, self._y_for(series[self._hover_index], plot)), 4.5, 4.5)

        age = count - 1 - self._hover_index
        lines.append((f"−{age}s" if age else "now", theme.TEXT_MUTED))
        self._paint_tooltip(painter, plot, x, lines)

    def _paint_tooltip(self, painter: QPainter, plot: QRectF, x: float,
                       lines: list[tuple[str, str]]) -> None:
        font = QFont(self.font())
        font.setPointSizeF(8.5)
        painter.setFont(font)
        metrics = QFontMetrics(font)

        pad = 7
        swatch = 8
        line_height = metrics.height() + 2
        width = max(metrics.horizontalAdvance(text) for text, _ in lines) + pad * 2 + swatch + 5
        height = line_height * len(lines) + pad * 2 - 2

        left = x + 12
        if left + width > plot.right():
            left = x - 12 - width
        left = max(plot.left(), left)
        top = plot.top() + 6

        box = QRectF(left, top, width, height)
        painter.setPen(QPen(QColor(theme.BORDER), 1.0))
        painter.setBrush(QColor(theme.SURFACE_ALT))
        painter.drawRoundedRect(box, 6, 6)

        y = top + pad
        for text, color in lines:
            if color != theme.TEXT_MUTED:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(color))
                painter.drawEllipse(QRectF(left + pad, y + line_height / 2 - 4,
                                           swatch, swatch))
            # Text stays in text ink; the swatch beside it carries identity.
            painter.setPen(QColor(theme.TEXT if color != theme.TEXT_MUTED
                                  else theme.TEXT_MUTED))
            painter.drawText(QRectF(left + pad + swatch + 5, y, width, line_height),
                             int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                             text)
            y += line_height
