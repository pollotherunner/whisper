# Whisper

Offline speech-to-text for Linux. Press a hotkey, speak, and the transcription
is pasted into the focused app. Audio and inference stay on your machine.

Powered by [NVIDIA Parakeet TDT 0.6B v3](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3).

## Install and run

Linux (X11, XWayland, or Wayland):

```bash
curl -fsSL https://astral.sh/uv/install.sh | sh && export PATH="$HOME/.local/bin:$PATH" && git clone https://github.com/pollotherunner/whisper.git && cd whisper && ./whisper
```

The first run creates a virtual environment, installs PyTorch and the app, and
downloads the model (about 1.2 GB). Later runs work offline.

Before installing PyTorch, the launcher reports the backend it detects and asks
you to confirm it. Choose `cpu`, `nvidia`, or `rocm` if you want a different
backend. The default is the detected backend; uncertain detection falls back to
CPU. To select one non-interactively, set `WHISPER_BACKEND` to `cpu`, `nvidia`,
or `rocm`.

If you change your choice later, remove `.venv/` and run `./whisper` again. The
model in `models/` is not removed. An incomplete `.venv/` from a failed setup is
detected and rebuilt automatically.

Requirements:

- Linux with Python 3.11–3.13 (Python 3.12 is used by default)
- A working microphone
- NVIDIA or AMD GPU is optional; CPU fallback is supported
- A C compiler and Linux input headers (`build-essential` and `linux-libc-dev`
  on Debian/Ubuntu; see the error message for other distributions)
- PortAudio for microphone capture (`libportaudio2` on Debian/Ubuntu)

## Usage

- **`./whisper`** — start dictation normally
- **`./whisper config`** — open the settings window without loading the model
- **Ctrl+Space** — start or stop recording
- **Esc** — cancel the current recording
- **Right-click the tray icon** — quit

The settings window has tabs for general startup behavior, hotkeys, microphone,
model, automatic paste, appearance, and diagnostics. Use **Apply** or **Save**;
runtime changes take effect on the next launch. The editable file is
[`config.toml`](./config.toml).

If automatic paste is disabled, each transcription is copied to the clipboard
instead. The Paste tab can also test the selected Wayland/X11 helper.

At startup Whisper runs a preflight check for the display server, clipboard,
microphone settings, global hotkeys, paste helper, runtime device, and model.
When something needs attention, it opens an actionable report before dictation
so missing packages or permissions are visible in advance.

To download the model without starting the app:

```bash
./whisper --download-only
```

## Linux notes

On Wayland, add your user to the `input` group for global hotkeys, then log out
and back in:

```bash
sudo usermod -aG input "$USER"
```

For automatic paste, install a helper for your display server:

| Display server | Key simulation | Clipboard |
| --- | --- | --- |
| Wayland | `wtype` or `ydotool` | `wl-clipboard` |
| X11 | `xdotool` | `xclip` or `xsel` |

On Pop!_OS/Debian with Wayland:

```bash
sudo apt install wl-clipboard wtype
```

If the text is transcribed but not pasted, install the matching helper above.
If GPU initialization fails, set `device = "cpu"` in `config.toml`.
