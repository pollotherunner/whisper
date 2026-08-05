"""Copy text to the clipboard and optionally paste into the focused window."""

from __future__ import annotations

import importlib.util
import logging
import os
import shutil
import subprocess
import time

log = logging.getLogger(__name__)

_BACKENDS = {"auto", "wtype", "ydotool", "dotool", "xdotool", "pynput"}


def _session() -> tuple[bool, bool]:
    session = os.environ.get("XDG_SESSION_TYPE", "").lower()
    wayland = session == "wayland" or bool(os.environ.get("WAYLAND_DISPLAY"))
    x11 = bool(os.environ.get("DISPLAY"))
    return wayland, x11


def _available_pynput() -> bool:
    return importlib.util.find_spec("pynput") is not None


def _helper_candidates(backend: str, wayland: bool, x11: bool) -> tuple[str, ...]:
    if backend != "auto":
        return (backend,)
    candidates: list[str] = []
    if wayland:
        candidates.extend(("wtype", "ydotool", "dotool"))
    if x11:
        candidates.append("xdotool")
    # ydotool can work without a display-server-specific environment variable.
    if "ydotool" not in candidates:
        candidates.append("ydotool")
    # Keep automatic Wayland detection strict. Even with XWayland's DISPLAY,
    # pynput can silently target the wrong server or fail to inject the key.
    if x11 and not wayland and _available_pynput():
        candidates.append("pynput")
    return tuple(candidates)


def diagnose_paste(backend: str = "auto") -> str | None:
    """Return an actionable paste error, or None when a helper is present."""
    backend = (backend or "auto").strip().lower()
    if backend not in _BACKENDS:
        return f"Automatic paste backend is invalid: {backend!r}. Choose auto or a supported helper."

    wayland, x11 = _session()
    if not wayland and not x11:
        return "Automatic paste unavailable: no supported display server was detected."

    candidates = _helper_candidates(backend, wayland, x11)
    if backend == "pynput" and not x11:
        return "Paste backend pynput requires an X11 or XWayland display."
    if backend == "pynput":
        return None if _available_pynput() else "Paste backend pynput is not installed in the virtual environment."
    if any(shutil.which(candidate) for candidate in candidates if candidate != "pynput"):
        return None
    if _available_pynput() and "pynput" in candidates:
        return None

    if wayland and backend == "auto":
        return (
            "Automatic paste unavailable: no Wayland key-injection helper was found.\n"
            "Pop!_OS/Debian: sudo apt install wl-clipboard wtype\n"
            "Alternative: sudo apt install ydotool"
        )
    if wayland and backend in {"wtype", "ydotool", "dotool"}:
        packages = {"wtype": "wtype", "ydotool": "ydotool", "dotool": "dotool"}
        return f"Paste backend {backend} is not installed. Install it, for example: sudo apt install {packages[backend]}"
    if x11:
        return "Automatic paste unavailable: install xdotool (Pop!_OS/Debian: sudo apt install xdotool)."
    return f"Paste helper {backend} was not found."


def paste_text(
    text: str,
    delay_ms: int = 80,
    backend: str = "auto",
    preserve_clipboard: bool = False,
) -> None:
    """Put text in the clipboard and send Ctrl+V using the selected helper."""
    if not text:
        log.info("Nothing to paste (empty transcription)")
        return

    previous = get_clipboard_text() if preserve_clipboard else None
    set_clipboard(text)
    try:
        time.sleep(max(0, delay_ms) / 1000.0)
        send_ctrl_v(backend)
    finally:
        if preserve_clipboard and previous is not None:
            # Give the destination time to read the clipboard before restoring it.
            time.sleep(0.2)
            try:
                set_clipboard(previous)
            except Exception as exc:
                log.warning("Could not restore the previous clipboard: %s", exc)


def set_clipboard(text: str) -> None:
    errors: list[str] = []

    # Qt first when a QApplication exists (works on X11 and Wayland sessions).
    try:
        from PySide6.QtWidgets import QApplication

        app = QApplication.instance()
        if app is not None:
            cb = app.clipboard()
            cb.setText(text)
            # Also set selection clipboard (X11 middle-click / some terminals).
            try:
                from PySide6.QtGui import QClipboard

                if cb.supportsSelection():
                    cb.setText(text, QClipboard.Mode.Selection)
            except Exception:
                pass
            app.processEvents()
            # Wayland clipboard ownership/reads can be asynchronous. Qt has
            # accepted the ownership request even when cb.text() is not yet
            # updated synchronously, so do not reject a valid Qt clipboard on
            # that immediate readback check.
            log.debug("clipboard via Qt (immediate verification=%s)", cb.text() == text)
            return
    except Exception as exc:
        errors.append(f"qt:{exc}")

    session = os.environ.get("XDG_SESSION_TYPE", "").lower()
    if session == "wayland" or os.environ.get("WAYLAND_DISPLAY"):
        if _run_stdin(["wl-copy"], text):
            log.debug("clipboard via wl-copy")
            return
        errors.append("wl-copy")

    if _run_stdin(["xclip", "-selection", "clipboard"], text):
        log.debug("clipboard via xclip")
        return
    errors.append("xclip")

    if _run_stdin(["xsel", "--clipboard", "--input"], text):
        log.debug("clipboard via xsel")
        return
    errors.append("xsel")

    raise RuntimeError(
        "Could not set clipboard. Install one of: wl-clipboard, xclip, xsel "
        f"(Qt clipboard also failed). Tried: {errors}"
    )


def get_clipboard_text() -> str | None:
    """Read the current clipboard, returning None when no reader is available."""
    try:
        from PySide6.QtWidgets import QApplication

        app = QApplication.instance()
        if app is not None:
            app.processEvents()
            return app.clipboard().text()
    except Exception as exc:
        log.debug("Qt clipboard read failed: %s", exc)

    wayland, _ = _session()
    if wayland:
        value = _run_capture(["wl-paste", "--no-newline"])
        if value is not None:
            return value
    value = _run_capture(["xclip", "-selection", "clipboard", "-o"])
    if value is not None:
        return value
    return _run_capture(["xsel", "--clipboard", "--output"])


def send_ctrl_v(backend: str = "auto") -> None:
    backend = (backend or "auto").strip().lower()
    if backend not in _BACKENDS:
        raise RuntimeError(f"Unsupported paste backend: {backend}")

    wayland, x11 = _session()
    candidates = _helper_candidates(backend, wayland, x11)
    errors: list[str] = []
    for candidate in candidates:
        if candidate == "wtype":
            ok = _run(["wtype", "-M", "ctrl", "v", "-m", "ctrl"])
        elif candidate == "ydotool":
            ok = _run(["ydotool", "key", "29:1", "47:1", "47:0", "29:0"])
        elif candidate == "dotool":
            ok = _run_stdin_text(["dotool"], "key ctrl+v\n")
        elif candidate == "xdotool":
            ok = _run(["xdotool", "key", "--clearmodifiers", "ctrl+v"])
        else:
            ok = _send_with_pynput()
        if ok:
            log.debug("paste key via %s", candidate)
            return
        errors.append(candidate)

    raise RuntimeError(
        "Clipboard was set, but could not simulate Ctrl+V. Install a helper for "
        f"your display server. Tried: {errors}"
    )


def _send_with_pynput() -> bool:
    try:
        from pynput.keyboard import Controller, Key

        kb = Controller()
        with kb.pressed(Key.ctrl):
            kb.press("v")
            kb.release("v")
        return True
    except Exception as exc:
        log.debug("pynput paste failed: %s", exc)
        return False


def _run(cmd: list[str]) -> bool:
    if not shutil.which(cmd[0]):
        return False
    try:
        subprocess.run(
            cmd,
            check=True,
            timeout=5,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return True
    except Exception:
        return False


def _run_stdin(cmd: list[str], text: str) -> bool:
    if not shutil.which(cmd[0]):
        return False
    try:
        subprocess.run(
            cmd,
            input=text.encode("utf-8"),
            check=True,
            timeout=5,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return True
    except Exception:
        return False


def _run_stdin_text(cmd: list[str], text: str) -> bool:
    if not shutil.which(cmd[0]):
        return False
    try:
        subprocess.run(
            cmd,
            input=text,
            text=True,
            check=True,
            timeout=5,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return True
    except Exception:
        return False


def _run_capture(cmd: list[str]) -> str | None:
    if not shutil.which(cmd[0]):
        return None
    try:
        result = subprocess.run(
            cmd,
            check=True,
            timeout=5,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
        return result.stdout.decode("utf-8", errors="replace")
    except Exception:
        return None
