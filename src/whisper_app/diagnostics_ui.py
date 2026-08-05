"""User-facing startup diagnostics window."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from .diagnostics import PreflightCheck


_STYLE = """
QDialog {
    background: #141418;
    color: #ececf0;
}
QLabel {
    color: #dedee6;
}
QLabel#subtitle, QLabel#action, QLabel#footer {
    color: #a7a7b4;
    font-size: 11px;
}
QFrame#check {
    background: #1d1d23;
    border: 1px solid #34343d;
    border-radius: 7px;
}
QLabel#status {
    color: #ffffff;
    font-weight: 600;
}
QLabel#name {
    color: #ffffff;
    font-weight: 600;
}
QPushButton {
    min-height: 30px;
    padding: 3px 14px;
    background: #2b2b34;
    color: #eeeeF2;
    border: 1px solid #444451;
    border-radius: 6px;
}
QPushButton:hover {
    background: #383844;
}
QPushButton#primary {
    background: #f4f4f6;
    border-color: #ffffff;
    color: #141418;
    font-weight: 600;
}
QPushButton#primary:hover {
    background: #ffffff;
}
QScrollArea {
    border: 0;
    background: transparent;
}
"""


class StartupDiagnosticsWindow(QDialog):
    """Compact report shown when startup dependencies need attention."""

    def __init__(self, checks: list[PreflightCheck]) -> None:
        super().__init__()
        self.checks = checks
        self.setWindowTitle("Whisper · Startup check")
        self.setFixedSize(720, 520)
        self.setSizeGripEnabled(False)
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
        self.setStyleSheet(_STYLE)

        problems = sum(check.is_problem for check in checks)
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 14)
        root.setSpacing(9)

        title = QLabel("Whisper startup check")
        title.setStyleSheet("font-size: 19px; font-weight: 600; color: #ffffff;")
        root.addWidget(title)

        subtitle = QLabel(
            f"{problems} item(s) need attention. Whisper can continue loading, "
            "but the affected feature may not work until the action below is completed."
        )
        subtitle.setObjectName("subtitle")
        subtitle.setWordWrap(True)
        root.addWidget(subtitle)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        body = QWidget()
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(2, 2, 2, 2)
        body_layout.setSpacing(7)
        for check in checks:
            body_layout.addWidget(self._check_row(check))
        body_layout.addStretch(1)
        scroll.setWidget(body)
        root.addWidget(scroll, 1)

        footer = QHBoxLayout()
        self.footer = QLabel("You can reopen this report by restarting Whisper.")
        self.footer.setObjectName("footer")
        self.footer.setWordWrap(True)
        footer.addWidget(self.footer, 1)

        copy_button = QPushButton("Copy report")
        copy_button.clicked.connect(self._copy_report)
        footer.addWidget(copy_button)
        close_button = QPushButton("Close")
        close_button.setObjectName("primary")
        close_button.clicked.connect(self.close)
        footer.addWidget(close_button)
        root.addLayout(footer)

    def _check_row(self, check: PreflightCheck) -> QFrame:
        row = QFrame()
        row.setObjectName("check")
        layout = QHBoxLayout(row)
        layout.setContentsMargins(12, 9, 12, 9)
        layout.setSpacing(11)

        status = QLabel(self._status_text(check.severity))
        status.setObjectName("status")
        status.setFixedWidth(78)
        status.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(status)

        content = QVBoxLayout()
        content.setSpacing(3)
        name = QLabel(check.name)
        name.setObjectName("name")
        content.addWidget(name)
        detail = QLabel(check.detail)
        detail.setWordWrap(True)
        detail.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        content.addWidget(detail)
        if check.action:
            action = QLabel(f"Next step: {check.action}")
            action.setObjectName("action")
            action.setWordWrap(True)
            action.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            content.addWidget(action)
        layout.addLayout(content, 1)
        return row

    @staticmethod
    def _status_text(severity: str) -> str:
        return {"ok": "OK", "warning": "ATTENTION", "error": "BLOCKED"}.get(
            severity,
            "CHECK",
        )

    def _copy_report(self) -> None:
        lines = ["Whisper startup check", ""]
        for check in self.checks:
            lines.append(f"[{self._status_text(check.severity)}] {check.name}: {check.detail}")
            if check.action:
                lines.append(f"  Next step: {check.action}")
        clipboard = QApplication.clipboard()
        clipboard.setText("\n".join(lines))
        QApplication.processEvents()
        self.footer.setText("Report copied to the clipboard.")
