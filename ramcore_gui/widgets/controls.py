"""Input controls: an animated toggle switch, labelled fields, load cards."""

from __future__ import annotations

from PySide6.QtCore import (Property, QEasingCurve, QPropertyAnimation, QRectF,
                            QSize, Qt, Signal)
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (QAbstractButton, QHBoxLayout, QLabel,
                               QSizePolicy, QVBoxLayout, QWidget)

from .. import theme
from .cards import Card, StatusPill, _blend


class ToggleSwitch(QAbstractButton):
    """A checkbox that reads as a switch, with an animated knob."""

    WIDTH = 42
    HEIGHT = 22

    def __init__(self, checked: bool = False, parent=None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setChecked(checked)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(self.WIDTH, self.HEIGHT)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

        self._position = 1.0 if checked else 0.0
        self._animation = QPropertyAnimation(self, b"position", self)
        self._animation.setDuration(140)
        self._animation.setEasingCurve(QEasingCurve.Type.InOutCubic)
        self.toggled.connect(self._animate)

    def sizeHint(self) -> QSize:  # noqa: D102
        return QSize(self.WIDTH, self.HEIGHT)

    def _get_position(self) -> float:
        return self._position

    def _set_position(self, value: float) -> None:
        self._position = value
        self.update()

    position = Property(float, _get_position, _set_position)

    def _animate(self, checked: bool) -> None:
        self._animation.stop()
        self._animation.setStartValue(self._position)
        self._animation.setEndValue(1.0 if checked else 0.0)
        self._animation.start()

    def paintEvent(self, event) -> None:  # noqa: D102
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        enabled = self.isEnabled()
        off = QColor(theme.SURFACE_HI)
        on = QColor(theme.ACCENT if enabled else theme.BORDER)
        track = QColor(
            round(off.red() + (on.red() - off.red()) * self._position),
            round(off.green() + (on.green() - off.green()) * self._position),
            round(off.blue() + (on.blue() - off.blue()) * self._position),
        )
        radius = self.HEIGHT / 2
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(track)
        painter.drawRoundedRect(QRectF(0, 0, self.WIDTH, self.HEIGHT), radius, radius)

        knob = 8.0
        margin = (self.HEIGHT - knob * 2) / 2
        travel = self.WIDTH - knob * 2 - margin * 2
        x = margin + travel * self._position
        painter.setBrush(QColor("#ffffff" if enabled else theme.TEXT_MUTED))
        painter.drawEllipse(QRectF(x, margin, knob * 2, knob * 2))

        if self.hasFocus():
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QColor(theme.ACCENT))
            painter.drawRoundedRect(QRectF(0.5, 0.5, self.WIDTH - 1, self.HEIGHT - 1),
                                    radius, radius)
        painter.end()


class Field(QWidget):
    """A labelled row: name (+ hint) on the left, control on the right."""

    #: One width for every field control, so the right-hand column lines up.
    CONTROL_WIDTH = 172

    def __init__(self, label: str, control: QWidget, hint: str = "",
                 control_width: int | None = None, parent=None):
        super().__init__(parent)
        self.control = control

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)

        text_column = QVBoxLayout()
        text_column.setSpacing(1)
        self._label = QLabel(label)
        text_column.addWidget(self._label)
        self._hint = QLabel(hint)
        self._hint.setObjectName("FieldHint")
        self._hint.setVisible(bool(hint))
        self._hint.setWordWrap(True)
        text_column.addWidget(self._hint)
        layout.addLayout(text_column, 1)

        control.setFixedWidth(control_width or self.CONTROL_WIDTH)
        control.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        layout.addWidget(control, 0, Qt.AlignmentFlag.AlignRight)

    def set_hint(self, text: str) -> None:
        self._hint.setText(text)
        self._hint.setVisible(bool(text))

    def setEnabled(self, enabled: bool) -> None:  # noqa: D102, N802
        super().setEnabled(enabled)
        color = theme.TEXT if enabled else theme.TEXT_MUTED
        self._label.setStyleSheet(f"color: {color};")


class LoadCard(Card):
    """A stress load: switch + title + status in the header, options below.

    Options grey out when the load is switched off, so the card always shows
    what a load *would* do without implying it is armed.
    """

    toggled = Signal(bool)

    def __init__(self, title: str, description: str, enabled: bool = False,
                 parent=None):
        super().__init__(parent=parent)
        self.setObjectName("Card")

        header = QHBoxLayout()
        header.setSpacing(12)

        text_column = QVBoxLayout()
        text_column.setSpacing(2)
        self._title = QLabel(title)
        self._title.setObjectName("CardTitle")
        text_column.addWidget(self._title)
        self._description = QLabel(description)
        self._description.setObjectName("CardSubtitle")
        self._description.setWordWrap(True)
        text_column.addWidget(self._description)
        header.addLayout(text_column, 1)

        self.status = StatusPill("Off", theme.TEXT_MUTED)
        header.addWidget(self.status, 0, Qt.AlignmentFlag.AlignTop)

        self.switch = ToggleSwitch(enabled)
        self.switch.setToolTip(f"Enable or disable the {title} load")
        header.addWidget(self.switch, 0, Qt.AlignmentFlag.AlignTop)
        self.body.addLayout(header)

        self.options = QVBoxLayout()
        self.options.setSpacing(11)
        self.options.setContentsMargins(0, 4, 0, 0)
        self.body.addLayout(self.options)

        self._fields: list[QWidget] = []
        self.switch.toggled.connect(self._on_toggled)
        self._on_toggled(enabled)

    def add_field(self, field: QWidget) -> None:
        self._fields.append(field)
        self.options.addWidget(field)
        field.setEnabled(self.switch.isChecked())

    def add_note(self, text: str) -> QLabel:
        note = QLabel(text)
        note.setObjectName("SectionHint")
        note.setWordWrap(True)
        self.options.addWidget(note)
        return note

    @property
    def enabled(self) -> bool:
        return self.switch.isChecked()

    def set_enabled(self, value: bool) -> None:
        self.switch.setChecked(value)

    def set_status(self, text: str, color: str) -> None:
        self.status.set_state(text, color)

    def _on_toggled(self, checked: bool) -> None:
        for field in self._fields:
            field.setEnabled(checked)
        if not checked:
            self.status.set_state("Off", theme.TEXT_MUTED)
        elif self.status._label.text() == "Off":
            self.status.set_state("Ready", theme.TEXT_2)
        self.toggled.emit(checked)


class Banner(QWidget):
    """An inline notice — icon + text, tinted by severity."""

    def __init__(self, text: str, color: str = theme.WARNING,
                 icon: str = "warning", parent=None):
        super().__init__(parent)
        from .icons import icon_pixmap

        self._color = color
        self.setAutoFillBackground(False)
        self.setStyleSheet(
            f"background: {_blend(color, theme.SURFACE, 0.10).name()};"
            f"border: 1px solid {_blend(color, theme.SURFACE, 0.35).name()};"
            f"border-radius: 8px;")

        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(10)

        glyph = QLabel()
        glyph.setPixmap(icon_pixmap(icon, color, 17))
        glyph.setFixedSize(17, 17)
        glyph.setStyleSheet("background: transparent; border: none;")
        layout.addWidget(glyph, 0, Qt.AlignmentFlag.AlignTop)

        self.label = QLabel(text)
        self.label.setWordWrap(True)
        self.label.setStyleSheet(
            f"color: {theme.TEXT}; background: transparent; border: none;"
            f"font-size: 12px;")
        layout.addWidget(self.label, 1)

    def set_text(self, text: str) -> None:
        self.label.setText(text)
