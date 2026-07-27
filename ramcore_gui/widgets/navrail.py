"""Left navigation rail."""

from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import (QAbstractButton, QHBoxLayout, QLabel,
                               QSizePolicy, QVBoxLayout, QWidget)

from .. import __version__, theme
from .icons import paint_icon


class NavButton(QAbstractButton):
    """One rail entry: selection bar, icon, label."""

    HEIGHT = 42

    def __init__(self, icon: str, text: str, parent=None):
        super().__init__(parent)
        self._icon = icon
        self.setText(text)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(self.HEIGHT)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def sizeHint(self) -> QSize:  # noqa: D102
        return QSize(180, self.HEIGHT)

    def paintEvent(self, event) -> None:  # noqa: D102
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        selected = self.isChecked()
        hovered = self.underMouse()

        rect = QRectF(8, 3, self.width() - 16, self.height() - 6)
        if selected:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(theme.SURFACE_HI))
            painter.drawRoundedRect(rect, 7, 7)
        elif hovered:
            painter.setBrush(QColor(theme.SURFACE_ALT))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawRoundedRect(rect, 7, 7)

        if selected:
            painter.setBrush(QColor(theme.ACCENT))
            painter.drawRoundedRect(QRectF(8, rect.top() + 8, 3,
                                           rect.height() - 16), 1.5, 1.5)

        ink = theme.TEXT if selected else theme.TEXT_2
        paint_icon(painter, self._icon, QRectF(22, (self.height() - 18) / 2, 18, 18),
                   theme.ACCENT if selected else ink)

        font = QFont(self.font())
        font.setPointSizeF(9.5)
        font.setWeight(QFont.Weight.DemiBold if selected else QFont.Weight.Normal)
        painter.setFont(font)
        painter.setPen(QColor(ink))
        painter.drawText(QRectF(50, 0, self.width() - 58, self.height()),
                         int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                         self.text())
        painter.end()

    def enterEvent(self, event) -> None:  # noqa: D102
        self.update()

    def leaveEvent(self, event) -> None:  # noqa: D102
        self.update()


class NavRail(QWidget):
    """Brand, page buttons, and a footer slot."""

    navigated = Signal(int)

    WIDTH = 196

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("NavRail")
        self.setFixedWidth(self.WIDTH)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 18, 0, 14)
        layout.setSpacing(4)

        brand = QWidget()
        brand_layout = QHBoxLayout(brand)
        brand_layout.setContentsMargins(22, 0, 16, 16)
        brand_layout.setSpacing(10)

        mark = _BrandMark()
        brand_layout.addWidget(mark)

        text_column = QVBoxLayout()
        text_column.setSpacing(0)
        name = QLabel("RamCore")
        name.setObjectName("BrandName")
        text_column.addWidget(name)
        version = QLabel(f"v{__version__}")
        version.setObjectName("BrandVersion")
        text_column.addWidget(version)
        brand_layout.addLayout(text_column)
        brand_layout.addStretch(1)
        layout.addWidget(brand)

        self._buttons: list[NavButton] = []
        self._button_box = QVBoxLayout()
        self._button_box.setSpacing(2)
        self._button_box.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(self._button_box)
        layout.addStretch(1)

        self.footer = QVBoxLayout()
        self.footer.setContentsMargins(16, 0, 16, 0)
        self.footer.setSpacing(6)
        layout.addLayout(self.footer)

    def add_page(self, icon: str, text: str) -> NavButton:
        button = NavButton(icon, text)
        index = len(self._buttons)
        button.clicked.connect(lambda: self.select(index))
        self._buttons.append(button)
        self._button_box.addWidget(button)
        if index == 0:
            button.setChecked(True)
        return button

    def select(self, index: int) -> None:
        for i, button in enumerate(self._buttons):
            button.setChecked(i == index)
        self.navigated.emit(index)


class _BrandMark(QWidget):
    """The bolt-in-a-tile app mark."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(30, 30)

    def paintEvent(self, event) -> None:  # noqa: D102
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(theme.ACCENT))
        painter.drawRoundedRect(QRectF(0, 0, 30, 30), 8, 8)
        paint_icon(painter, "bolt", QRectF(5, 5, 20, 20), "#ffffff")
        painter.end()
