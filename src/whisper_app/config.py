"""Load, validate, and persist ``config.toml``."""

from __future__ import annotations

import json
import os
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

if sys.version_info >= (3, 11):
    import tomllib
else:
    import tomli as tomllib  # type: ignore

from .paths import app_root, resolve_path


@dataclass
class GeneralConfig:
    start_minimized: bool = False
    notifications: bool = True
    autostart: bool = False


@dataclass
class HotkeyConfig:
    toggle: str = "ctrl+space"
    cancel: str = "escape"


@dataclass
class ModelConfig:
    repo_id: str = "nvidia/parakeet-tdt-0.6b-v3"
    path: str = "models/parakeet-tdt-0.6b-v3"
    device: str = "auto"  # auto | cuda | cpu
    language: str = "auto"
    dtype: str = "auto"  # auto | float16 | float32 | bfloat16

    def local_dir(self) -> Path:
        return resolve_path(self.path)


@dataclass
class AudioConfig:
    sample_rate: int = 16000
    device: str = ""
    channels: int = 1
    sensitivity: float = 1.0


@dataclass
class PasteConfig:
    delay_ms: int = 80
    auto_paste: bool = True
    preserve_clipboard: bool = False
    backend: str = "auto"  # auto | wtype | ydotool | dotool | xdotool | pynput


@dataclass
class UiConfig:
    show_waveform: bool = True
    show_overlay: bool = True
    show_tray: bool = True
    opacity: float = 1.0


@dataclass
class AdvancedConfig:
    log_level: str = "info"  # info | debug


@dataclass
class AppConfig:
    general: GeneralConfig = field(default_factory=GeneralConfig)
    hotkey: HotkeyConfig = field(default_factory=HotkeyConfig)
    model: ModelConfig = field(default_factory=ModelConfig)
    audio: AudioConfig = field(default_factory=AudioConfig)
    paste: PasteConfig = field(default_factory=PasteConfig)
    ui: UiConfig = field(default_factory=UiConfig)
    advanced: AdvancedConfig = field(default_factory=AdvancedConfig)
    config_path: Path | None = None


def _section(data: dict[str, Any], name: str) -> dict[str, Any]:
    value = data.get(name, {})
    return value if isinstance(value, dict) else {}


def _as_bool(value: Any, default: bool) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in {"true", "yes", "on", "1"}:
            return True
        if normalized in {"false", "no", "off", "0"}:
            return False
        return default
    if isinstance(value, (int, float)):
        return bool(value)
    return default


def _as_int(value: Any, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _as_float(value: Any, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _choice(value: Any, allowed: set[str], default: str) -> str:
    normalized = str(value).strip().lower()
    return normalized if normalized in allowed else default


def load_config(path: Path | None = None) -> AppConfig:
    """Load a config file, falling back to safe defaults for bad values."""
    cfg_path = Path(path).expanduser() if path else (app_root() / "config.toml")
    raw: dict[str, Any] = {}
    if cfg_path.is_file():
        with cfg_path.open("rb") as f:
            raw = tomllib.load(f)

    general = _section(raw, "general")
    hot = _section(raw, "hotkey")
    model = _section(raw, "model")
    audio = _section(raw, "audio")
    paste = _section(raw, "paste")
    ui = _section(raw, "ui")
    advanced = _section(raw, "advanced")

    return AppConfig(
        general=GeneralConfig(
            start_minimized=_as_bool(general.get("start_minimized", False), False),
            notifications=_as_bool(general.get("notifications", True), True),
            autostart=_as_bool(general.get("autostart", False), False),
        ),
        hotkey=HotkeyConfig(
            toggle=str(hot.get("toggle", "ctrl+space")),
            cancel=str(hot.get("cancel", "escape")),
        ),
        model=ModelConfig(
            repo_id=str(model.get("repo_id", "nvidia/parakeet-tdt-0.6b-v3")),
            path=str(model.get("path", "models/parakeet-tdt-0.6b-v3")),
            device=_choice(model.get("device", "auto"), {"auto", "cpu", "cuda"}, "auto"),
            language=str(model.get("language", "auto")).strip().lower() or "auto",
            dtype=_choice(
                model.get("dtype", "auto"),
                {"auto", "float16", "float32", "bfloat16"},
                "auto",
            ),
        ),
        audio=AudioConfig(
            sample_rate=max(8000, _as_int(audio.get("sample_rate", 16000), 16000)),
            device=str(audio.get("device", "") or ""),
            channels=max(1, _as_int(audio.get("channels", 1), 1)),
            sensitivity=_clamp(_as_float(audio.get("sensitivity", 1.0), 1.0), 0.1, 4.0),
        ),
        paste=PasteConfig(
            delay_ms=max(0, _as_int(paste.get("delay_ms", 80), 80)),
            auto_paste=_as_bool(paste.get("auto_paste", True), True),
            preserve_clipboard=_as_bool(paste.get("preserve_clipboard", False), False),
            backend=_choice(
                paste.get("backend", "auto"),
                {"auto", "wtype", "ydotool", "dotool", "xdotool", "pynput"},
                "auto",
            ),
        ),
        ui=UiConfig(
            show_waveform=_as_bool(ui.get("show_waveform", True), True),
            show_overlay=_as_bool(ui.get("show_overlay", True), True),
            show_tray=_as_bool(ui.get("show_tray", True), True),
            opacity=_clamp(_as_float(ui.get("opacity", 1.0), 1.0), 0.4, 1.0),
        ),
        advanced=AdvancedConfig(
            log_level=_choice(advanced.get("log_level", "info"), {"info", "debug"}, "info")
        ),
        config_path=cfg_path if cfg_path.is_file() else None,
    )


def _toml_string(value: str) -> str:
    """Encode a string as a valid TOML basic string."""
    return json.dumps(str(value), ensure_ascii=False)


def save_config(config: AppConfig, path: Path | None = None) -> Path:
    """Write the complete configuration atomically and return its path."""
    target = Path(path or config.config_path or (app_root() / "config.toml")).expanduser()
    target.parent.mkdir(parents=True, exist_ok=True)
    content = f'''# Whisper — configuration
# Generated by ./whisper config

[general]
start_minimized = {str(config.general.start_minimized).lower()}
notifications = {str(config.general.notifications).lower()}
autostart = {str(config.general.autostart).lower()}

[hotkey]
toggle = {_toml_string(config.hotkey.toggle)}
cancel = {_toml_string(config.hotkey.cancel)}

[model]
repo_id = {_toml_string(config.model.repo_id)}
path = {_toml_string(config.model.path)}
device = {_toml_string(config.model.device)}
language = {_toml_string(config.model.language)}
dtype = {_toml_string(config.model.dtype)}

[audio]
sample_rate = {int(config.audio.sample_rate)}
device = {_toml_string(config.audio.device)}
channels = {int(config.audio.channels)}
sensitivity = {float(config.audio.sensitivity):.2f}

[paste]
delay_ms = {int(config.paste.delay_ms)}
auto_paste = {str(config.paste.auto_paste).lower()}
preserve_clipboard = {str(config.paste.preserve_clipboard).lower()}
backend = {_toml_string(config.paste.backend)}

[ui]
show_waveform = {str(config.ui.show_waveform).lower()}
show_overlay = {str(config.ui.show_overlay).lower()}
show_tray = {str(config.ui.show_tray).lower()}
opacity = {float(config.ui.opacity):.2f}

[advanced]
log_level = {_toml_string(config.advanced.log_level)}
'''

    fd, temporary_name = tempfile.mkstemp(
        prefix=f".{target.name}.",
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
        try:
            Path(temporary_name).unlink(missing_ok=True)
        except OSError:
            pass
        raise

    config.config_path = target
    return target
