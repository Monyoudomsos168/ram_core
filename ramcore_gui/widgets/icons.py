"""Vector icons drawn with QPainter.

Deliberately not a font: Segoe Fluent Icons only exists on Windows 11 and
Segoe MDL2 Assets only on Windows 10, so an icon font would render as tofu on
somebody's machine. These are paths on a 24x24 grid, scaled to fit.
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, QSize
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap

_GRID = 24.0


def _dashboard(path: QPainterPath) -> None:
    path.addRoundedRect(QRectF(3, 3, 8, 8), 2, 2)
    path.addRoundedRect(QRectF(13, 3, 8, 5), 2, 2)
    path.addRoundedRect(QRectF(3, 13, 8, 8), 2, 2)
    path.addRoundedRect(QRectF(13, 10, 8, 11), 2, 2)


def _bolt(path: QPainterPath) -> None:
    path.moveTo(13.5, 2.5)
    path.lineTo(5.5, 13.5)
    path.lineTo(11, 13.5)
    path.lineTo(10.5, 21.5)
    path.lineTo(18.5, 10.5)
    path.lineTo(13, 10.5)
    path.closeSubpath()


def _chip(path: QPainterPath) -> None:
    path.addRoundedRect(QRectF(5, 5, 14, 14), 3, 3)
    path.addRoundedRect(QRectF(9, 9, 6, 6), 1.5, 1.5)
    for offset in (8.5, 15.5):
        path.addRect(QRectF(offset - 0.6, 1.5, 1.2, 3.5))    # top pins
        path.addRect(QRectF(offset - 0.6, 19, 1.2, 3.5))     # bottom pins
        path.addRect(QRectF(1.5, offset - 0.6, 3.5, 1.2))    # left pins
        path.addRect(QRectF(19, offset - 0.6, 3.5, 1.2))     # right pins


def _info(path: QPainterPath) -> None:
    path.addEllipse(QRectF(2.5, 2.5, 19, 19))
    inner = QPainterPath()
    inner.addEllipse(QRectF(5, 5, 14, 14))
    path.addPath(inner)
    path.addEllipse(QRectF(11, 7, 2, 2))
    path.addRoundedRect(QRectF(11, 11, 2, 6), 1, 1)


def _log(path: QPainterPath) -> None:
    for y in (5.0, 9.5, 14.0, 18.5):
        path.addEllipse(QRectF(3.5, y - 0.9, 1.8, 1.8))
        path.addRoundedRect(QRectF(8, y - 0.8, 12.5, 1.7), 0.85, 0.85)


def _play(path: QPainterPath) -> None:
    path.moveTo(7, 4.5)
    path.lineTo(19.5, 12)
    path.lineTo(7, 19.5)
    path.closeSubpath()


def _stop(path: QPainterPath) -> None:
    path.addRoundedRect(QRectF(6, 6, 12, 12), 2, 2)


def _warning(path: QPainterPath) -> None:
    path.moveTo(12, 2.5)
    path.lineTo(22.5, 20.5)
    path.lineTo(1.5, 20.5)
    path.closeSubpath()
    mark = QPainterPath()
    mark.addRoundedRect(QRectF(11, 8.5, 2, 6.5), 1, 1)
    mark.addEllipse(QRectF(11, 16.5, 2, 2))
    path.addPath(mark)


def _refresh(path: QPainterPath) -> None:
    path.arcMoveTo(QRectF(3.5, 3.5, 17, 17), 60)
    path.arcTo(QRectF(3.5, 3.5, 17, 17), 60, 280)
    head = QPainterPath()
    head.moveTo(16.2, 2.0)
    head.lineTo(21.0, 6.2)
    head.lineTo(14.8, 7.6)
    head.closeSubpath()
    path.addPath(head)


_BUILDERS = {
    "dashboard": _dashboard,
    "bolt": _bolt,
    "chip": _chip,
    "info": _info,
    "log": _log,
    "play": _play,
    "stop": _stop,
    "warning": _warning,
    "refresh": _refresh,
}

#: Icons drawn as outlines rather than filled shapes.
_STROKED = {"refresh"}


def paint_icon(painter: QPainter, name: str, rect: QRectF, color: str,
               opacity: float = 1.0) -> None:
    """Draw ``name`` fitted inside ``rect``."""
    builder = _BUILDERS.get(name)
    if builder is None:
        return

    path = QPainterPath()
    path.setFillRule(Qt.FillRule.OddEvenFill)
    builder(path)

    side = min(rect.width(), rect.height())
    scale = side / _GRID

    painter.save()
    painter.setOpacity(opacity)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.translate(rect.center().x() - side / 2, rect.center().y() - side / 2)
    painter.scale(scale, scale)
    if name in _STROKED:
        pen = QPen(QColor(color), 2.0)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(path)
    else:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(color))
        painter.drawPath(path)
    painter.restore()


def make_icon(name: str, color: str, size: int = 20) -> QIcon:
    """A QIcon for use on buttons."""
    pixmap = QPixmap(QSize(size, size))
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    paint_icon(painter, name, QRectF(0, 0, size, size), color)
    painter.end()
    return QIcon(pixmap)


def app_icon(size: int = 256) -> QIcon:
    """The application/taskbar icon: a bolt on a rounded dark tile."""
    from .. import theme

    pixmap = QPixmap(QSize(size, size))
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(theme.SURFACE))
    radius = size * 0.22
    painter.drawRoundedRect(QRectF(0, 0, size, size), radius, radius)

    painter.setBrush(QColor(theme.ACCENT))
    ring = size * 0.055
    painter.drawRoundedRect(QRectF(ring, ring, size - 2 * ring, size - 2 * ring),
                            radius * 0.8, radius * 0.8)
    painter.setBrush(QColor(theme.SURFACE))
    inset = size * 0.105
    painter.drawRoundedRect(QRectF(inset, inset, size - 2 * inset, size - 2 * inset),
                            radius * 0.65, radius * 0.65)

    pad = size * 0.24
    paint_icon(painter, "bolt", QRectF(pad, pad, size - 2 * pad, size - 2 * pad),
               theme.ACCENT)
    painter.end()
    return QIcon(pixmap)


def icon_pixmap(name: str, color: str, size: int) -> QPixmap:
    pixmap = QPixmap(QSize(size, size))
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    paint_icon(painter, name, QRectF(0, 0, size, size), color)
    painter.end()
    return pixmap


__all__ = ["paint_icon", "make_icon", "app_icon", "icon_pixmap", "QPointF"]
