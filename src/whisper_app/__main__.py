"""CLI entry: python -m whisper_app"""

from __future__ import annotations

import argparse
import logging
import signal
import sys

from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="whisper", description="Offline speech-to-text overlay")
    parser.add_argument(
        "-c",
        "--config",
        default=None,
        help="Path to config.toml (default: next to ./whisper)",
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="Debug logging")
    parser.add_argument(
        "--download-only",
        action="store_true",
        help="Download model into models/ and exit",
    )
    parser.add_argument(
        "command",
        nargs="?",
        choices=("config",),
        help="Open the settings window instead of starting dictation",
    )
    args = parser.parse_args(argv)

    from .config import load_config
    from .paths import app_root

    cfg_path = Path(args.config).expanduser() if args.config else None
    cfg = load_config(cfg_path)

    logging.basicConfig(
        level=logging.DEBUG if args.verbose or cfg.advanced.log_level == "debug" else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )

    logging.getLogger(__name__).info("App root: %s", app_root())
    if cfg.config_path:
        logging.getLogger(__name__).info("Config: %s", cfg.config_path)

    if args.download_only:
        from .asr import ensure_model

        path = ensure_model(cfg.model)
        print(f"Model ready at {path}")
        return 0

    # Qt application
    from PySide6.QtWidgets import QApplication
    from PySide6.QtCore import Qt

    # High-DPI
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    qt_app = QApplication(sys.argv)
    qt_app.setApplicationName("Whisper")
    qt_app.setOrganizationName("whisper")

    shutdown_requested = False

    def request_shutdown(signum, _frame) -> None:
        nonlocal shutdown_requested
        shutdown_requested = True
        logging.getLogger(__name__).info("Received signal %s; shutting down", signum)

    signal.signal(signal.SIGINT, request_shutdown)
    signal.signal(signal.SIGTERM, request_shutdown)
    if hasattr(signal, "SIGHUP"):
        signal.signal(signal.SIGHUP, request_shutdown)

    from PySide6.QtCore import QTimer

    signal_timer = QTimer(qt_app)
    signal_timer.setInterval(100)
    signal_timer.timeout.connect(lambda: qt_app.quit() if shutdown_requested else None)
    signal_timer.start()

    if args.command == "config":
        qt_app.setQuitOnLastWindowClosed(True)
        from .config_ui import ConfigWindow

        config_window = ConfigWindow(cfg_path or (app_root() / "config.toml"), cfg)
        config_window.show()
        return qt_app.exec()

    from .app import WhisperApp

    qt_app.setQuitOnLastWindowClosed(False)
    app = WhisperApp(qt_app, cfg)
    qt_app.aboutToQuit.connect(app.shutdown)
    app.start()
    return qt_app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
