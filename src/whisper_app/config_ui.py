"""Small, dark, tabbed settings window for ``./whisper config``."""

from __future__ import annotations

import logging
import shutil
import threading
from pathlib import Path

from PySide6.QtCore import QTimer, Qt, Signal
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from .autostart import set_autostart
from .config import (
    AdvancedConfig,
    AppConfig,
    AudioConfig,
    GeneralConfig,
    HotkeyConfig,
    ModelConfig,
    PasteConfig,
    UiConfig,
    save_config,
)
from .hotkey import parse_hotkey
from .paths import app_root
from .paste import paste_text

log = logging.getLogger(__name__)

_STYLE = """
QDialog {
    background: #141418;
    color: #ececf0;
}
QLabel {
    color: #d8d8df;
}
QLabel#intro {
    color: #a7a7b4;
    font-size: 12px;
}
QLabel#help, QLabel#status {
    color: #92929f;
    font-size: 11px;
}
QLabel#status {
    color: #bdbdca;
}
QTabWidget::pane {
    border: 1px solid #303038;
    border-radius: 8px;
    background: #19191f;
    top: -1px;
}
QTabBar::tab {
    background: #202027;
    color: #a7a7b4;
    padding: 9px 14px;
    margin-right: 3px;
    border-top-left-radius: 7px;
    border-top-right-radius: 7px;
}
QTabBar::tab:selected {
    background: #34343e;
    color: #ffffff;
}
QGroupBox {
    border: 1px solid #303038;
    border-radius: 8px;
    margin-top: 12px;
    padding: 14px 12px 10px 12px;
    color: #ececf0;
    font-weight: 600;
}
QGroupBox::title {
    subcontrol-origin: margin;
    left: 12px;
    padding: 0 5px;
    color: #cfcfd8;
}
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {
    min-height: 28px;
    background: #23232b;
    color: #eeeeF2;
    border: 1px solid #3b3b47;
    border-radius: 5px;
    padding: 2px 8px;
}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {
    border: 1px solid #f4f4f6;
}
QComboBox QAbstractItemView {
    background: #23232b;
    color: #eeeeF2;
    selection-background-color: #454552;
}
QCheckBox {
    spacing: 8px;
    color: #dedee6;
    min-height: 28px;
}
QCheckBox::indicator {
    width: 16px;
    height: 16px;
    border-radius: 4px;
    border: 1px solid #575764;
    background: #23232b;
}
QCheckBox::indicator:checked {
    background: #f4f4f6;
    border: 1px solid #ffffff;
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
QPushButton:pressed {
    background: #454552;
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
QPushButton:disabled {
    color: #777782;
    background: #24242b;
}
"""


class ConfigWindow(QDialog):
    """Fixed-size settings dialog whose saved values are read on next launch."""

    audio_test_result = Signal(str)
    audio_devices_result = Signal(object)
    model_result = Signal(str)

    def __init__(self, config_path: Path, config: AppConfig) -> None:
        super().__init__()
        self.config_path = Path(config_path).expanduser()
        self.cfg = config
        self.setWindowTitle("Whisper · Settings")
        self.setFixedSize(780, 590)
        self.setSizeGripEnabled(False)
        self.setModal(False)
        self.setStyleSheet(_STYLE)

        self._build_ui()
        self.audio_test_result.connect(self._on_audio_test_result)
        self.audio_devices_result.connect(self._on_audio_devices_result)
        self.model_result.connect(self._on_model_result)
        self._populate_audio_devices()
        self._set_widgets(config)

    # ── layout ──────────────────────────────────────────────────

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 14)
        root.setSpacing(10)

        title = QLabel("Whisper settings")
        title.setStyleSheet("font-size: 19px; font-weight: 600; color: #ffffff;")
        root.addWidget(title)

        intro = QLabel(
            "Configure the parts of Whisper that affect your workflow. "
            "Changes are saved atomically and take effect the next time the app starts."
        )
        intro.setObjectName("intro")
        intro.setWordWrap(True)
        root.addWidget(intro)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._general_tab(), "General")
        self.tabs.addTab(self._hotkeys_tab(), "Hotkeys")
        self.tabs.addTab(self._audio_tab(), "Audio")
        self.tabs.addTab(self._model_tab(), "Model")
        self.tabs.addTab(self._paste_tab(), "Paste")
        self.tabs.addTab(self._appearance_tab(), "Appearance")
        self.tabs.addTab(self._advanced_tab(), "Advanced")
        root.addWidget(self.tabs, 1)

        footer = QHBoxLayout()
        footer.setSpacing(8)
        self.status_label = QLabel("Ready")
        self.status_label.setObjectName("status")
        self.status_label.setWordWrap(True)
        footer.addWidget(self.status_label, 1)

        restore = QPushButton("Restore defaults")
        restore.clicked.connect(self._restore_defaults)
        footer.addWidget(restore)

        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        footer.addWidget(cancel)

        apply_button = QPushButton("Apply")
        apply_button.clicked.connect(lambda: self._save(close=False))
        footer.addWidget(apply_button)

        save_button = QPushButton("Save")
        save_button.setObjectName("primary")
        save_button.clicked.connect(lambda: self._save(close=True))
        footer.addWidget(save_button)
        root.addLayout(footer)

    def _general_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(10)

        group = QGroupBox("Startup")
        form = QFormLayout(group)
        form.setVerticalSpacing(9)
        self.start_minimized = QCheckBox("Keep the floating indicator hidden on launch")
        self.notifications = QCheckBox("Show readiness and error notifications")
        self.autostart = QCheckBox("Start Whisper automatically with my desktop session")
        form.addRow("Launch behavior", self.start_minimized)
        form.addRow("Notifications", self.notifications)
        form.addRow("Autostart", self.autostart)
        layout.addWidget(group)

        help_label = self._help(
            "Autostart creates a per-user desktop entry at ~/.config/autostart/whisper.desktop. "
            "It does not require root access."
        )
        layout.addWidget(help_label)
        layout.addStretch(1)
        return tab

    def _hotkeys_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(10)

        group = QGroupBox("Global shortcuts")
        form = QFormLayout(group)
        form.setVerticalSpacing(10)
        self.toggle_hotkey = QLineEdit()
        self.toggle_hotkey.setPlaceholderText("ctrl+space")
        self.cancel_hotkey = QLineEdit()
        self.cancel_hotkey.setPlaceholderText("escape")
        form.addRow("Toggle recording", self.toggle_hotkey)
        form.addRow("Cancel recording", self.cancel_hotkey)
        layout.addWidget(group)
        layout.addWidget(self._help("Use combinations such as ctrl+space, alt+v, super+shift+r or f8."))
        layout.addStretch(1)
        return tab

    def _audio_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(10)

        group = QGroupBox("Microphone")
        form = QFormLayout(group)
        form.setVerticalSpacing(9)
        self.audio_device = QComboBox()
        self.sample_rate = QComboBox()
        self.sample_rate.setEditable(True)
        self.sample_rate.addItems(["16000", "22050", "44100", "48000"])
        self.channels = QComboBox()
        self.channels.addItems(["1", "2"])
        self.sensitivity = QDoubleSpinBox()
        self.sensitivity.setRange(0.1, 4.0)
        self.sensitivity.setSingleStep(0.1)
        self.sensitivity.setDecimals(1)
        self.sensitivity.setSuffix("×")
        form.addRow("Input device", self.audio_device)
        form.addRow("Sample rate", self.sample_rate)
        form.addRow("Channels", self.channels)
        form.addRow("Waveform sensitivity", self.sensitivity)
        layout.addWidget(group)

        actions = QHBoxLayout()
        self.audio_test_button = QPushButton("Test microphone")
        self.audio_test_button.clicked.connect(self._test_audio)
        actions.addWidget(self.audio_test_button)
        self.audio_status = QLabel("Checking audio support…")
        self.audio_status.setObjectName("status")
        self.audio_status.setWordWrap(True)
        actions.addWidget(self.audio_status, 1)
        layout.addLayout(actions)
        layout.addWidget(self._help("PortAudio and at least one input device are required for recording."))
        layout.addStretch(1)
        return tab

    def _model_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(10)

        group = QGroupBox("Parakeet model")
        form = QFormLayout(group)
        form.setVerticalSpacing(9)
        self.repo_id = QLineEdit()
        self.model_path = QLineEdit()
        browse = QPushButton("Browse…")
        browse.clicked.connect(self._browse_model_path)
        path_row = QWidget()
        path_layout = QHBoxLayout(path_row)
        path_layout.setContentsMargins(0, 0, 0, 0)
        path_layout.setSpacing(6)
        path_layout.addWidget(self.model_path, 1)
        path_layout.addWidget(browse)
        self.model_device = QComboBox()
        self.model_device.addItem("Automatic (GPU if available)", "auto")
        self.model_device.addItem("CPU", "cpu")
        self.model_device.addItem("CUDA / ROCm GPU", "cuda")
        language_info = QLabel("Automatic (Parakeet detects the language)")
        language_info.setObjectName("help")
        self.model_dtype = QComboBox()
        self.model_dtype.addItems(["auto", "float16", "float32", "bfloat16"])
        form.addRow("Hugging Face repository", self.repo_id)
        form.addRow("Local model folder", path_row)
        form.addRow("Runtime device", self.model_device)
        form.addRow("Language", language_info)
        form.addRow("Numeric type", self.model_dtype)
        layout.addWidget(group)

        actions = QHBoxLayout()
        self.download_button = QPushButton("Download / verify model")
        self.download_button.clicked.connect(self._download_model)
        actions.addWidget(self.download_button)
        self.clear_model_button = QPushButton("Clear local model")
        self.clear_model_button.clicked.connect(self._clear_model)
        actions.addWidget(self.clear_model_button)
        self.model_status = QLabel()
        self.model_status.setObjectName("status")
        self.model_status.setWordWrap(True)
        actions.addWidget(self.model_status, 1)
        layout.addLayout(actions)
        layout.addWidget(
            self._help(
                "The model is downloaded only when requested or on the first normal launch. "
                "CPU/GPU runtime choice does not reinstall PyTorch."
            )
        )
        layout.addStretch(1)
        return tab

    def _paste_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(10)

        group = QGroupBox("Transcription output")
        form = QFormLayout(group)
        form.setVerticalSpacing(9)
        self.auto_paste = QCheckBox("Paste text into the previously focused application")
        self.preserve_clipboard = QCheckBox("Restore the previous clipboard contents afterwards")
        self.paste_delay = QSpinBox()
        self.paste_delay.setRange(0, 2000)
        self.paste_delay.setSuffix(" ms")
        self.paste_backend = QComboBox()
        self.paste_backend.addItem("Automatic", "auto")
        self.paste_backend.addItem("Wayland · wtype", "wtype")
        self.paste_backend.addItem("Wayland · ydotool", "ydotool")
        self.paste_backend.addItem("Wayland · dotool", "dotool")
        self.paste_backend.addItem("X11 · xdotool", "xdotool")
        self.paste_backend.addItem("pynput fallback", "pynput")
        form.addRow("Automatic paste", self.auto_paste)
        form.addRow("Clipboard", self.preserve_clipboard)
        form.addRow("Paste delay", self.paste_delay)
        form.addRow("Key helper", self.paste_backend)
        layout.addWidget(group)

        actions = QHBoxLayout()
        self.paste_test_button = QPushButton("Test paste")
        self.paste_test_button.clicked.connect(self._test_paste)
        actions.addWidget(self.paste_test_button)
        actions.addWidget(
            self._help("The test hides this window for half a second, then pastes “Whisper test”."),
            1,
        )
        layout.addLayout(actions)
        layout.addWidget(
            self._help(
                "Automatic mode selects a helper for your display server. "
                "If unavailable, Whisper reports the exact package to install."
            )
        )
        layout.addStretch(1)
        return tab

    def _appearance_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(10)

        group = QGroupBox("Floating indicator")
        form = QFormLayout(group)
        form.setVerticalSpacing(9)
        self.show_overlay = QCheckBox("Show the floating status indicator")
        self.show_waveform = QCheckBox("Show the live waveform while recording")
        self.show_tray = QCheckBox("Show the system tray icon")
        self.opacity = QSpinBox()
        self.opacity.setRange(40, 100)
        self.opacity.setSingleStep(5)
        self.opacity.setSuffix(" %")
        form.addRow("Overlay", self.show_overlay)
        form.addRow("Waveform", self.show_waveform)
        form.addRow("Tray", self.show_tray)
        form.addRow("Opacity", self.opacity)
        layout.addWidget(group)
        layout.addWidget(
            self._help(
                "The overlay uses the same dark visual identity as the runtime indicator. "
                "Its compositor window remains fixed-size."
            )
        )
        layout.addStretch(1)
        return tab

    def _advanced_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(10)

        group = QGroupBox("Diagnostics")
        form = QFormLayout(group)
        form.setVerticalSpacing(9)
        self.log_level = QComboBox()
        self.log_level.addItem("Normal", "info")
        self.log_level.addItem("Debug", "debug")
        self.config_path_label = QLabel()
        self.config_path_label.setWordWrap(True)
        form.addRow("Log level", self.log_level)
        form.addRow("Config file", self.config_path_label)
        layout.addWidget(group)
        layout.addWidget(
            self._help(
                "Debug logging is useful when diagnosing audio, hotkey, model, or paste issues."
            )
        )
        layout.addStretch(1)
        return tab

    @staticmethod
    def _help(text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("help")
        label.setWordWrap(True)
        return label

    # ── widget state ────────────────────────────────────────────

    def _populate_audio_devices(self) -> None:
        self.audio_device.clear()
        self.audio_device.addItem("System default", "")

        self.audio_status.setText("Detecting input devices in the background…")

        def worker() -> None:
            items: list[tuple[str, str]] = []
            error = ""
            try:
                import sounddevice as sd

                devices = sd.query_devices()
                for index, device in enumerate(devices):
                    try:
                        if int(device.get("max_input_channels", 0)) <= 0:
                            continue
                        name = str(device.get("name", f"Input {index}"))
                        items.append((f"{index}: {name}", str(index)))
                    except (AttributeError, TypeError, ValueError):
                        continue
            except Exception as exc:
                error = str(exc)
            self.audio_devices_result.emit((items, error))

        threading.Thread(target=worker, name="config-audio-devices", daemon=True).start()

    def _on_audio_devices_result(self, result: object) -> None:
        items, error = result  # type: ignore[misc]
        configured = self._combo_data(self.audio_device, "")
        self.audio_device.clear()
        self.audio_device.addItem("System default", "")
        for label, value in items:
            self.audio_device.addItem(label, value)
        self._set_combo(self.audio_device, configured)
        if error:
            self.audio_status.setText(f"Audio device list unavailable: {error}")
        else:
            self.audio_status.setText(f"{len(items)} input device(s) available.")

    @staticmethod
    def _set_combo(combo: QComboBox, value: str) -> None:
        value = str(value)
        index = combo.findData(value)
        if index < 0:
            index = combo.findText(value)
        if index < 0 and value:
            combo.addItem(value, value)
            index = combo.count() - 1
        if index >= 0:
            combo.setCurrentIndex(index)
        elif combo.isEditable():
            combo.setCurrentText(value)

    def _set_widgets(self, cfg: AppConfig) -> None:
        self.start_minimized.setChecked(cfg.general.start_minimized)
        self.notifications.setChecked(cfg.general.notifications)
        self.autostart.setChecked(cfg.general.autostart)
        self.toggle_hotkey.setText(cfg.hotkey.toggle)
        self.cancel_hotkey.setText(cfg.hotkey.cancel)

        self._set_combo(self.audio_device, cfg.audio.device)
        self.sample_rate.setCurrentText(str(cfg.audio.sample_rate))
        self.channels.setCurrentText(str(cfg.audio.channels))
        self.sensitivity.setValue(cfg.audio.sensitivity)

        self.repo_id.setText(cfg.model.repo_id)
        self.model_path.setText(cfg.model.path)
        self._set_combo(self.model_device, cfg.model.device)
        self._set_combo(self.model_dtype, cfg.model.dtype)

        self.auto_paste.setChecked(cfg.paste.auto_paste)
        self.preserve_clipboard.setChecked(cfg.paste.preserve_clipboard)
        self.paste_delay.setValue(cfg.paste.delay_ms)
        self._set_combo(self.paste_backend, cfg.paste.backend)

        self.show_overlay.setChecked(cfg.ui.show_overlay)
        self.show_waveform.setChecked(cfg.ui.show_waveform)
        self.show_tray.setChecked(cfg.ui.show_tray)
        self.opacity.setValue(round(cfg.ui.opacity * 100))
        self._set_combo(self.log_level, cfg.advanced.log_level)
        self.config_path_label.setText(str(self.config_path))
        self._update_model_status()

    def _combo_data(self, combo: QComboBox, default: str = "") -> str:
        data = combo.currentData()
        if data is None:
            return combo.currentText().strip() or default
        return str(data).strip()

    def _collect_config(self) -> AppConfig | None:
        toggle = self.toggle_hotkey.text().strip()
        cancel = self.cancel_hotkey.text().strip()
        try:
            parse_hotkey(toggle)
            parse_hotkey(cancel)
        except ValueError as exc:
            QMessageBox.warning(self, "Invalid hotkey", str(exc))
            return None

        repo_id = self.repo_id.text().strip()
        model_path = self.model_path.text().strip()
        if not repo_id or not model_path:
            QMessageBox.warning(self, "Model settings", "Repository and local model folder are required.")
            return None

        try:
            sample_rate = max(8000, int(self.sample_rate.currentText().strip()))
        except ValueError:
            QMessageBox.warning(self, "Audio settings", "Sample rate must be a positive number.")
            return None

        try:
            channels = max(1, int(self.channels.currentText().strip()))
        except ValueError:
            QMessageBox.warning(self, "Audio settings", "Channels must be a positive number.")
            return None

        return AppConfig(
            general=GeneralConfig(
                start_minimized=self.start_minimized.isChecked(),
                notifications=self.notifications.isChecked(),
                autostart=self.autostart.isChecked(),
            ),
            hotkey=HotkeyConfig(toggle=toggle, cancel=cancel),
            model=ModelConfig(
                repo_id=repo_id,
                path=model_path,
                device=self._combo_data(self.model_device, "auto"),
                # Parakeet TDT v3 detects the spoken language automatically;
                # preserve the legacy field without exposing a non-functional choice.
                language=self.cfg.model.language,
                dtype=self._combo_data(self.model_dtype, "auto"),
            ),
            audio=AudioConfig(
                sample_rate=sample_rate,
                device=self._combo_data(self.audio_device, ""),
                channels=channels,
                sensitivity=self.sensitivity.value(),
            ),
            paste=PasteConfig(
                delay_ms=self.paste_delay.value(),
                auto_paste=self.auto_paste.isChecked(),
                preserve_clipboard=self.preserve_clipboard.isChecked(),
                backend=self._combo_data(self.paste_backend, "auto"),
            ),
            ui=UiConfig(
                show_waveform=self.show_waveform.isChecked(),
                show_overlay=self.show_overlay.isChecked(),
                show_tray=self.show_tray.isChecked(),
                opacity=self.opacity.value() / 100.0,
            ),
            advanced=AdvancedConfig(log_level=self._combo_data(self.log_level, "info")),
            config_path=self.config_path,
        )

    def _persist(self, cfg: AppConfig) -> Path:
        path = save_config(cfg, self.config_path)
        set_autostart(cfg.general.autostart, app_root() / "whisper")
        self.cfg = cfg
        self.config_path = path
        self.config_path_label.setText(str(path))
        return path

    def _save(self, close: bool) -> None:
        cfg = self._collect_config()
        if cfg is None:
            return
        try:
            path = self._persist(cfg)
        except Exception as exc:
            log.exception("Could not save configuration")
            QMessageBox.critical(self, "Could not save", str(exc))
            return
        self._set_status(f"Saved to {path}. Restart Whisper to apply the runtime changes.")
        if close:
            self.accept()

    def _restore_defaults(self) -> None:
        answer = QMessageBox.question(
            self,
            "Restore defaults",
            "Reset all settings in this window to their defaults? Nothing is saved until you click Apply or Save.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer == QMessageBox.StandardButton.Yes:
            self._set_widgets(AppConfig(config_path=self.config_path))
            self._set_status("Defaults restored in memory. Click Apply or Save to persist them.")

    def _set_status(self, text: str) -> None:
        self.status_label.setText(text)

    # ── audio diagnostics ───────────────────────────────────────

    @staticmethod
    def _audio_device_arg(value: str) -> str | int | None:
        value = str(value).strip()
        if not value:
            return None
        return int(value) if value.isdigit() else value

    def _test_audio(self) -> None:
        cfg = self._collect_config()
        if cfg is None:
            return
        self.audio_test_button.setEnabled(False)
        self.audio_status.setText("Recording a short microphone sample…")

        def worker() -> None:
            try:
                import numpy as np
                import sounddevice as sd

                frames = max(1, int(cfg.audio.sample_rate * 0.6))
                data = sd.rec(
                    frames,
                    samplerate=cfg.audio.sample_rate,
                    channels=cfg.audio.channels,
                    dtype="float32",
                    device=self._audio_device_arg(cfg.audio.device),
                    blocking=True,
                )
                peak = float(np.max(np.abs(data))) if data.size else 0.0
                self.audio_test_result.emit(f"Microphone OK · peak {peak:.3f}")
            except Exception as exc:
                self.audio_test_result.emit(f"Microphone test failed: {exc}")

        threading.Thread(target=worker, name="config-audio-test", daemon=True).start()

    def _on_audio_test_result(self, message: str) -> None:
        self.audio_test_button.setEnabled(True)
        self.audio_status.setText(message)

    # ── model actions ───────────────────────────────────────────

    def _model_directory(self) -> Path:
        path = Path(self.model_path.text().strip()).expanduser()
        return path if path.is_absolute() else (app_root() / path).resolve()

    def _update_model_status(self) -> None:
        target = self._model_directory()
        if (target / "config.json").is_file():
            self.model_status.setText(f"Model ready at {target}")
        else:
            self.model_status.setText("Model not downloaded yet.")

    def _browse_model_path(self) -> None:
        current = self._model_directory()
        start = current if current.is_dir() else current.parent
        selected = QFileDialog.getExistingDirectory(self, "Choose model folder", str(start))
        if not selected:
            return
        chosen = Path(selected).resolve()
        try:
            self.model_path.setText(str(chosen.relative_to(app_root())))
        except ValueError:
            self.model_path.setText(str(chosen))
        self._update_model_status()

    def _download_model(self) -> None:
        cfg = self._collect_config()
        if cfg is None:
            return
        try:
            self._persist(cfg)
        except Exception as exc:
            QMessageBox.critical(self, "Could not save", str(exc))
            return

        self.download_button.setEnabled(False)
        self.clear_model_button.setEnabled(False)
        self.model_status.setText("Downloading or verifying model…")

        def worker() -> None:
            try:
                from .asr import ensure_model

                path = ensure_model(cfg.model)
                self.model_result.emit(f"Model ready at {path}")
            except Exception as exc:
                log.exception("Model download failed")
                self.model_result.emit(f"Model download failed: {exc}")

        threading.Thread(target=worker, name="config-model-download", daemon=True).start()

    def _on_model_result(self, message: str) -> None:
        self.download_button.setEnabled(True)
        self.clear_model_button.setEnabled(True)
        self.model_status.setText(message)
        self._set_status(message)

    def _clear_model(self) -> None:
        target = self._model_directory()
        root = app_root().resolve()
        if target == root:
            QMessageBox.warning(self, "Refusing to clear", "The application root cannot be used as the model folder.")
            return
        if not target.exists():
            self.model_status.setText("Nothing to clear; the model folder does not exist.")
            return
        answer = QMessageBox.question(
            self,
            "Clear local model",
            f"Delete the local model at:\n{target}\n\nYou can download it again later.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            if target.is_symlink() or target.is_file():
                target.unlink()
            else:
                shutil.rmtree(target)
        except Exception as exc:
            QMessageBox.critical(self, "Could not clear model", str(exc))
            return
        self._update_model_status()
        self._set_status("Local model removed. The next normal launch will download it again.")

    # ── paste diagnostics ───────────────────────────────────────

    def _test_paste(self) -> None:
        cfg = self._collect_config()
        if cfg is None:
            return
        self.paste_test_button.setEnabled(False)
        self._set_status("Focus the destination window — testing paste in 0.5 seconds…")
        self.hide()
        QApplication.processEvents()
        QTimer.singleShot(500, lambda: self._run_paste_test(cfg))

    def _run_paste_test(self, cfg: AppConfig) -> None:
        try:
            paste_text(
                "Whisper test",
                delay_ms=cfg.paste.delay_ms,
                backend=cfg.paste.backend,
                preserve_clipboard=cfg.paste.preserve_clipboard,
            )
            message = "Paste test sent successfully."
        except Exception as exc:
            message = f"Paste test failed: {exc}"
        self.show()
        self.raise_()
        self.paste_test_button.setEnabled(True)
        self._set_status(message)
