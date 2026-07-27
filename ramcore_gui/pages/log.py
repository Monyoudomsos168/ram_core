"""Log page: everything the engine reported, filterable and exportable."""

from __future__ import annotations

import time
from html import escape

from PySide6.QtWidgets import (QCheckBox, QFileDialog, QMessageBox,
                               QPlainTextEdit, QPushButton)

from .. import theme
from ..engine import protocol as P
from .base import Page

#: Cap the buffer so a long unlimited run cannot grow without bound.
_MAX_LINES = 5000

_LEVEL_COLORS = {
    P.INFO: theme.TEXT_2,
    P.WARN: theme.WARNING,
    P.ERROR: theme.CRITICAL,
}


class LogPage(Page):
    """A running transcript of the engine's output."""

    def __init__(self, parent=None):
        super().__init__(
            "Log",
            "Messages from the stress engine, including anything that was "
            "skipped and why.",
            parent)

        self._entries: list[tuple[str, str, str, str]] = []

        self.autoscroll = QCheckBox("Auto-scroll")
        self.autoscroll.setChecked(True)
        self.header_actions.addWidget(self.autoscroll)

        self.warnings_only = QCheckBox("Warnings and errors only")
        self.warnings_only.toggled.connect(self._rebuild)
        self.header_actions.addWidget(self.warnings_only)

        save = QPushButton("Save…")
        save.clicked.connect(self._save)
        self.header_actions.addWidget(save)

        clear = QPushButton("Clear")
        clear.clicked.connect(self.clear)
        self.header_actions.addWidget(clear)

        self.view = QPlainTextEdit()
        self.view.setObjectName("LogView")
        self.view.setReadOnly(True)
        self.view.setMaximumBlockCount(_MAX_LINES)
        self.view.setPlaceholderText("Nothing logged yet.")
        self.view.setMinimumHeight(420)
        self.content.addWidget(self.view, 1)

    # ------------------------------------------------------------ input ---

    def append(self, source: str, level: str, text: str) -> None:
        stamp = time.strftime("%H:%M:%S")
        self._entries.append((stamp, source, level, text))
        if len(self._entries) > _MAX_LINES:
            del self._entries[:len(self._entries) - _MAX_LINES]
        if self._passes_filter(level):
            self._append_html(stamp, source, level, text)

    def _passes_filter(self, level: str) -> bool:
        return not self.warnings_only.isChecked() or level in (P.WARN, P.ERROR)

    def _append_html(self, stamp: str, source: str, level: str, text: str) -> None:
        label = P.SOURCE_LABELS.get(source, source)
        prefix = f"[{label}] " if label else ""
        color = _LEVEL_COLORS.get(level, theme.TEXT_2)
        self.view.appendHtml(
            f'<span style="color:{theme.TEXT_MUTED}">{stamp}</span>  '
            f'<span style="color:{color}">{escape(prefix)}</span>'
            f'<span style="color:{theme.TEXT}">{escape(text)}</span>')
        if self.autoscroll.isChecked():
            bar = self.view.verticalScrollBar()
            bar.setValue(bar.maximum())

    def _rebuild(self) -> None:
        self.view.clear()
        for stamp, source, level, text in self._entries:
            if self._passes_filter(level):
                self._append_html(stamp, source, level, text)

    def clear(self) -> None:
        self._entries.clear()
        self.view.clear()

    # ----------------------------------------------------------- export ---

    def as_text(self) -> str:
        lines = []
        for stamp, source, level, text in self._entries:
            label = P.SOURCE_LABELS.get(source, source)
            prefix = f"[{label}] " if label else ""
            marker = "" if level == P.INFO else f"{level.upper()}: "
            lines.append(f"{stamp}  {prefix}{marker}{text}")
        return "\n".join(lines)

    def _save(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self, "Save log", "ramcore-log.txt",
            "Text files (*.txt);;All files (*)")
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(self.as_text())
        except OSError as exc:
            QMessageBox.warning(self, "Could not save",
                                f"Writing the log failed:\n\n{exc}")
