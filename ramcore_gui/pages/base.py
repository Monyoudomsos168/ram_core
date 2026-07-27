"""Shared page scaffold: title, subtitle, and a scrolling content column."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QHBoxLayout, QLabel, QScrollArea, QVBoxLayout,
                               QWidget)


class Page(QWidget):
    """A page with a header and a vertically scrolling body.

    Add content to :attr:`content`; put actions in :attr:`header_actions`.
    """

    def __init__(self, title: str, subtitle: str = "", parent=None):
        super().__init__(parent)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        header = QWidget()
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(28, 24, 28, 14)
        header_layout.setSpacing(12)

        text_column = QVBoxLayout()
        text_column.setSpacing(3)
        self.title_label = QLabel(title)
        self.title_label.setObjectName("PageTitle")
        text_column.addWidget(self.title_label)
        self.subtitle_label = QLabel(subtitle)
        self.subtitle_label.setObjectName("PageSubtitle")
        self.subtitle_label.setVisible(bool(subtitle))
        self.subtitle_label.setWordWrap(True)
        text_column.addWidget(self.subtitle_label)
        header_layout.addLayout(text_column, 1)

        self.header_actions = QHBoxLayout()
        self.header_actions.setSpacing(8)
        header_layout.addLayout(self.header_actions, 0)
        outer.addWidget(header)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        body = QWidget()
        self.content = QVBoxLayout(body)
        self.content.setContentsMargins(28, 0, 28, 26)
        self.content.setSpacing(14)
        scroll.setWidget(body)
        outer.addWidget(scroll, 1)

    def set_subtitle(self, text: str) -> None:
        self.subtitle_label.setText(text)
        self.subtitle_label.setVisible(bool(text))
