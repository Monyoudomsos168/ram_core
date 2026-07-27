"""System page: the full OpenCL + OpenGL capability report."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QApplication, QFileDialog, QGridLayout, QLabel,
                               QMessageBox, QPushButton, QWidget)

from .. import theme
from ..engine.sysinfo import SysInfoLoader
from ..widgets.cards import Card, EmptyState
from ..widgets.icons import make_icon
from .base import Page


class SystemPage(Page):
    """Renders the report produced by :class:`SysInfoLoader`."""

    def __init__(self, parent=None):
        super().__init__(
            "System",
            "Everything RamCore can read about this machine's processor and "
            "graphics capabilities.",
            parent)

        self._sections: list[tuple[str, list[tuple[str, str]]]] = []

        self.refresh_button = QPushButton("  Refresh")
        self.refresh_button.setIcon(make_icon("refresh", theme.TEXT, 15))
        self.refresh_button.clicked.connect(self.refresh)
        self.header_actions.addWidget(self.refresh_button)

        self.copy_button = QPushButton("Copy")
        self.copy_button.setToolTip("Copy the whole report to the clipboard")
        self.copy_button.clicked.connect(self._copy)
        self.copy_button.setEnabled(False)
        self.header_actions.addWidget(self.copy_button)

        self.save_button = QPushButton("Save as text…")
        self.save_button.clicked.connect(self._save)
        self.save_button.setEnabled(False)
        self.header_actions.addWidget(self.save_button)

        self._placeholder = EmptyState(
            "info", "No report yet",
            "Probing graphics capabilities creates a real OpenGL context, so it "
            "runs in a separate process and takes a few seconds.")
        self.content.addWidget(self._placeholder)
        self.content.addStretch(1)

        self._loader = SysInfoLoader(self)
        self._loader.ready.connect(self._on_ready)
        self._loader.failed.connect(self._on_failed)

    # ----------------------------------------------------------- loading ---

    def refresh(self) -> None:
        if self._loader.is_loading:
            return
        self.refresh_button.setEnabled(False)
        self.refresh_button.setText("  Probing…")
        self._placeholder.setVisible(True)
        self._loader.start()

    def _on_ready(self, sections: list) -> None:
        self._sections = sections
        self._reset_buttons()
        self.copy_button.setEnabled(True)
        self.save_button.setEnabled(True)
        self._render(sections)

    def _on_failed(self, message: str) -> None:
        self._reset_buttons()
        self._clear_content()
        self._placeholder = EmptyState("warning", "Report unavailable", message)
        self.content.insertWidget(0, self._placeholder)

    def _reset_buttons(self) -> None:
        self.refresh_button.setEnabled(True)
        self.refresh_button.setText("  Refresh")

    # --------------------------------------------------------- rendering ---

    def _clear_content(self) -> None:
        while self.content.count():
            item = self.content.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.content.addStretch(1)

    def _render(self, sections: list) -> None:
        self._clear_content()
        # Insert above the trailing stretch so cards stay top-aligned.
        for index, (title, rows) in enumerate(sections):
            self.content.insertWidget(index, _SectionCard(title, rows))

    # ----------------------------------------------------------- export ---

    def as_text(self) -> str:
        lines = []
        for title, rows in self._sections:
            lines.append(title)
            lines.append("=" * len(title))
            width = max((len(label) for label, _ in rows), default=0)
            for label, value in rows:
                lines.append(f"{label.ljust(width)}  {value}")
            lines.append("")
        return "\n".join(lines)

    def _copy(self) -> None:
        QApplication.clipboard().setText(self.as_text())
        self.copy_button.setText("Copied")
        from PySide6.QtCore import QTimer
        QTimer.singleShot(1400, lambda: self.copy_button.setText("Copy"))

    def _save(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self, "Save system report", "ramcore-system-report.txt",
            "Text files (*.txt);;All files (*)")
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(self.as_text())
        except OSError as exc:
            QMessageBox.warning(self, "Could not save",
                                f"Writing the report failed:\n\n{exc}")

    def shutdown(self) -> None:
        self._loader.shutdown()


class _SectionCard(Card):
    """One report section as a two-column label/value grid."""

    def __init__(self, title: str, rows: list[tuple[str, str]], parent=None):
        super().__init__(title, parent=parent)

        holder = QWidget()
        grid = QGridLayout(holder)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(20)
        grid.setVerticalSpacing(6)
        grid.setColumnStretch(1, 1)
        # A fixed label column keeps values aligned down the whole page rather
        # than jumping per card with the longest label in each.
        grid.setColumnMinimumWidth(0, 190)

        for row, (label, value) in enumerate(rows):
            name = QLabel(label)
            name.setStyleSheet(f"color: {theme.TEXT_2};")
            name.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
            grid.addWidget(name, row, 0)

            content = QLabel(str(value))
            content.setWordWrap(True)
            content.setTextInteractionFlags(
                Qt.TextInteractionFlag.TextSelectableByMouse)
            content.setStyleSheet(f"color: {theme.TEXT};")
            grid.addWidget(content, row, 1)

        self.body.addWidget(holder)
