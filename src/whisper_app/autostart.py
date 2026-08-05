"""Manage the per-user desktop autostart entry on Linux."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path


def autostart_path() -> Path:
    return Path.home() / ".config" / "autostart" / "whisper.desktop"


def _desktop_quote(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def set_autostart(enabled: bool, launcher: Path) -> Path:
    """Enable or disable Whisper autostart and return the desktop-file path."""
    target = autostart_path()
    if not enabled:
        target.unlink(missing_ok=True)
        return target

    target.parent.mkdir(parents=True, exist_ok=True)
    executable = str(launcher.expanduser().resolve())
    content = (
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=Whisper\n"
        "Comment=Offline speech-to-text\n"
        f"Exec={_desktop_quote(executable)}\n"
        f"TryExec={_desktop_quote(executable)}\n"
        "Terminal=false\n"
        "X-GNOME-Autostart-enabled=true\n"
    )

    fd, temporary_name = tempfile.mkstemp(
        prefix=".whisper.",
        dir=str(target.parent),
        text=True,
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as temporary:
            temporary.write(content)
            temporary.flush()
            os.fsync(temporary.fileno())
        os.replace(temporary_name, target)
    except Exception:
        Path(temporary_name).unlink(missing_ok=True)
        raise
    return target
