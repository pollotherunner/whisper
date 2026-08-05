"""Startup preflight checks with actionable, user-facing results."""

from __future__ import annotations

import os
import shutil
import threading
from dataclasses import dataclass
from typing import Callable

from .config import AppConfig
from .hotkey import diagnose_hotkeys, parse_hotkey
from .paste import diagnose_paste


@dataclass(frozen=True)
class PreflightCheck:
    name: str
    severity: str  # ok | warning | error
    detail: str
    action: str = ""

    @property
    def is_problem(self) -> bool:
        return self.severity != "ok"


def ok(name: str, detail: str) -> PreflightCheck:
    return PreflightCheck(name=name, severity="ok", detail=detail)


def warning(name: str, detail: str, action: str = "") -> PreflightCheck:
    return PreflightCheck(name=name, severity="warning", detail=detail, action=action)


def error(name: str, detail: str, action: str = "") -> PreflightCheck:
    return PreflightCheck(name=name, severity="error", detail=detail, action=action)


def run_preflight(config: AppConfig) -> list[PreflightCheck]:
    """Run all non-destructive startup checks.

    Potentially blocking PortAudio/input inspection is isolated in a daemon
    thread so a broken system audio service cannot freeze the Qt interface.
    """
    checks = [
        _display_check(),
        _clipboard_check(),
        _with_timeout("Microphone", lambda: _audio_check(config), timeout=5.0),
        _with_timeout("Global hotkeys", lambda: _hotkey_check(config), timeout=5.0),
        _paste_check(config),
        _runtime_check(config),
        _model_check(config),
    ]
    return checks


def _display_check() -> PreflightCheck:
    session = os.environ.get("XDG_SESSION_TYPE", "").lower()
    wayland = session == "wayland" or bool(os.environ.get("WAYLAND_DISPLAY"))
    x11 = bool(os.environ.get("DISPLAY"))
    if wayland:
        return ok("Display", "Wayland session detected.")
    if x11:
        return ok("Display", "X11/XWayland display detected.")
    return error(
        "Display",
        "No Wayland or X11 display was detected.",
        "Launch Whisper from inside your graphical desktop session.",
    )


def _clipboard_check() -> PreflightCheck:
    wayland, x11 = _session()
    if not wayland and not x11:
        return error(
            "Clipboard",
            "There is no supported display server for clipboard access.",
            "Start Whisper from a graphical Wayland or X11 session.",
        )

    if wayland:
        writer = shutil.which("wl-copy")
        reader = shutil.which("wl-paste")
        if writer and reader:
            return ok("Clipboard", "Qt and wl-clipboard clipboard paths are available.")
        return warning(
            "Clipboard",
            "Qt clipboard is available as the primary path, but the Wayland fallback is incomplete.",
            "Install the fallback with: sudo apt install wl-clipboard",
        )

    if shutil.which("xclip") or shutil.which("xsel"):
        return ok("Clipboard", "Qt and an X11 clipboard fallback are available.")
    return warning(
        "Clipboard",
        "Qt clipboard is available as the primary path, but no xclip/xsel fallback was found.",
        "Install a fallback with: sudo apt install xclip",
    )


def _audio_check(config: AppConfig) -> PreflightCheck:
    try:
        import sounddevice as sd
    except OSError as exc:
        if "PortAudio" in str(exc):
            return error(
                "Microphone",
                "PortAudio could not be loaded.",
                "Pop!_OS/Debian: sudo apt install libportaudio2 portaudio19-dev",
            )
        return error("Microphone", f"sounddevice could not load PortAudio: {exc}")
    except Exception as exc:
        return error("Microphone", f"sounddevice could not load: {exc}")

    try:
        devices = sd.query_devices()
    except Exception as exc:
        return error("Microphone", f"Could not query input devices: {exc}")

    inputs = []
    for index, device in enumerate(devices):
        try:
            if int(device.get("max_input_channels", 0)) > 0:
                inputs.append((index, device))
        except (AttributeError, TypeError, ValueError):
            continue
    if not inputs:
        return error(
            "Microphone",
            "No input device was found.",
            "Connect or enable a microphone, then restart Whisper.",
        )

    selected = _parse_device(config.audio.device)
    try:
        selected_info = sd.query_devices(selected)
        if int(selected_info.get("max_input_channels", 0)) <= 0:
            return error(
                "Microphone",
                f"Configured device {config.audio.device!r} has no input channels.",
                "Choose another input device in ./whisper config.",
            )
        sd.check_input_settings(
            device=selected,
            channels=config.audio.channels,
            samplerate=config.audio.sample_rate,
        )
    except Exception as exc:
        return error(
            "Microphone",
            f"Configured input settings are not available: {exc}",
            "Choose the system default or another valid device in ./whisper config.",
        )

    device_name = str(selected_info.get("name", "system default"))
    return ok(
        "Microphone",
        f"Input ready: {device_name} · {config.audio.sample_rate} Hz · {config.audio.channels} channel(s).",
    )


def _hotkey_check(config: AppConfig) -> PreflightCheck:
    try:
        parse_hotkey(config.hotkey.toggle)
        parse_hotkey(config.hotkey.cancel)
    except ValueError as exc:
        return error(
            "Global hotkeys",
            f"Configured hotkey is invalid: {exc}",
            "Open ./whisper config and choose a supported shortcut.",
        )
    issue = diagnose_hotkeys()
    if issue:
        return error("Global hotkeys", issue, "Fix the input permission shown above, then restart Whisper.")
    return ok("Global hotkeys", "A global hotkey backend is available.")


def _paste_check(config: AppConfig) -> PreflightCheck:
    if not config.paste.auto_paste:
        return ok("Automatic paste", "Disabled; transcriptions will be copied to the clipboard only.")
    issue = diagnose_paste(config.paste.backend)
    if issue:
        return error("Automatic paste", issue, "Install the helper above or choose another backend in ./whisper config.")
    return ok("Automatic paste", f"Paste backend '{config.paste.backend}' is available.")


def _model_check(config: AppConfig) -> PreflightCheck:
    marker = config.model.local_dir() / "config.json"
    if marker.is_file():
        return ok("Model", f"Local model found at {config.model.local_dir()}.")
    return warning(
        "Model",
        f"The model is not downloaded at {config.model.local_dir()}.",
        "Whisper will download it automatically on this launch, or use ./whisper config.",
    )


def _runtime_check(config: AppConfig) -> PreflightCheck:
    requested_device = config.model.device
    requested_dtype = config.model.dtype
    if requested_device == "cpu" and requested_dtype in {"float16", "bfloat16"}:
        return warning(
            "Runtime device",
            f"{requested_dtype} was selected with CPU; this may fail or be very slow.",
            "Choose dtype auto or float32 in ./whisper config.",
        )
    if requested_device == "cpu":
        return ok("Runtime device", f"CPU requested with dtype {requested_dtype}.")

    try:
        import torch
    except Exception as exc:
        return error("Runtime device", f"PyTorch could not be loaded: {exc}")

    if not torch.cuda.is_available():
        if requested_device == "cuda":
            return warning(
                "Runtime device",
                "GPU was requested but CUDA/ROCm is not available; Whisper will fall back to CPU.",
                "Check the selected PyTorch backend or choose CPU in ./whisper config.",
            )
        return ok("Runtime device", "Automatic selection will use CPU because no GPU is available.")

    if requested_device == "auto":
        return ok("Runtime device", "Automatic selection found a CUDA/ROCm GPU.")

    try:
        probe = torch.zeros(1, device="cuda")
        del probe
        return ok("Runtime device", "The requested CUDA/ROCm GPU passed a basic allocation check.")
    except Exception as exc:
        return warning(
            "Runtime device",
            f"GPU allocation failed; Whisper will retry on CPU: {exc}",
            "Check the GPU driver or choose CPU in ./whisper config.",
        )


def _with_timeout(
    name: str,
    function: Callable[[], PreflightCheck],
    timeout: float,
) -> PreflightCheck:
    result: list[PreflightCheck] = []
    completed = threading.Event()

    def worker() -> None:
        try:
            result.append(function())
        except Exception as exc:
            result.append(error(name, f"Diagnostic check failed: {exc}"))
        finally:
            completed.set()

    threading.Thread(target=worker, name=f"preflight-{name.lower().replace(' ', '-')}", daemon=True).start()
    if not completed.wait(timeout):
        return error(
            name,
            "The system did not answer the diagnostic check in time.",
            "Check the system service/device and restart Whisper.",
        )
    return result[0] if result else error(name, "Diagnostic check returned no result.")


def _session() -> tuple[bool, bool]:
    session = os.environ.get("XDG_SESSION_TYPE", "").lower()
    wayland = session == "wayland" or bool(os.environ.get("WAYLAND_DISPLAY"))
    x11 = bool(os.environ.get("DISPLAY"))
    return wayland, x11


def _parse_device(device: str) -> int | str | None:
    value = str(device or "").strip()
    if not value:
        return None
    return int(value) if value.isdigit() else value
