# VoxLite — Lightweight Neural TTS Reader

[![License: MIT](https://shields.io)](LICENSE)
[![Python 3.10+](https://shields.io)](https://python.org)
[![Platform](https://shields.io)](#system-compatibility)
[![Footprint](https://shields.io)](#architecture--engineering-highlights)

A fast, lightweight, and privacy-focused **Text-to-Speech (TTS) desktop reader** for **Linux** and **Windows 11**. It provides a compact floating player with natural neural voices and live karaoke highlighting — without installing a ~1 GB browser.

<!-- Uncomment the line below after placing your screenshot at assets/preview.png -->
<!-- ![VoxLite Preview](assets/preview.png) -->

> [!IMPORTANT]
> **Voice Engine Notice:** This repository contains **only the lightweight desktop interface and controller scripts**. It does **not** bundle proprietary voice models or offline speech engines. To synthesize audio, it relies on the open-source **`edge-tts`** CLI package, which connects to Microsoft Edge's online neural speech service (active internet connection required for uncached text).

---

## Key Features
- **Global Shortcut & App Launcher:**
  - **Linux:** Launch from the Applications menu (**VoxLite**) or trigger on any selected text with **`Super + G`**.
  - **Windows 11:** Launch from the Desktop shortcut or trigger on any selected text with **`Alt + G`**.
- **Built-in Language & Voice Selector:** Switch effortlessly between **PT-BR** (Francisca / Antonio), **EN-US** (Aria / Guy), **ES-ES** (Elvira), and **FR-FR** (Denise) directly from the player toolbar.
- **Live Editable Text Box & Parallel Diff-Sync:** Paste multiple snippets or edit text mid-playback. Only newly added or modified chunks are synthesized in parallel (`4 workers`), preserving your current playback position.
- **Smooth Karaoke Highlighting:** Synchronizes word-group highlights and auto-scrolls in real time via `mpv` IPC property observers (zero UI polling lag). **Double-click** any phrase to jump directly to it.
- **Full Playback Controls:** Block navigation (`⏮` / `⏭`), Play/Pause/Repeat, Stop (resets to start without closing), and speed toggle (`1.0x` to `1.8x`).

---

## System Compatibility

### Linux (GTK 3 + Wayland / X11)
- **Automated Support (`./linux/install.sh`):** Ubuntu `22.04 LTS`, `24.04 LTS`, `25.10`, `26.04 LTS` and Debian `12 (Bookworm)`, `13 (Trixie)` on GNOME.
- **Manual Setup Compatible:** Fedora (`39+`), Arch Linux / Manjaro, Linux Mint (`21+`), Zorin OS (`17+`), and Pop!_OS (`22.04+`) via equivalent system packages (`python3-gobject`, `gtk3`, `mpv`, `wl-clipboard`/`xclip`, `pipx`).

### Windows (CustomTkinter + Named Pipes IPC)
- **Windows 11 (`22H2` / `23H2` / `24H2+`)** and **Windows 10 (`21H2+`)** with Python `3.10+` and `mpv` (installed automatically via `winget` in `install.bat`).

---

## Quick Installation

### 1. Linux (Ubuntu / Debian GNOME)
```bash
git clone git@github.com:Josue-py-ai/voxlite.git
cd voxlite
./linux/install.sh
```

### 2. Windows 11
```bat
git clone https://github.com{GH_USER}/voxlite.git
cd voxlite\windows
install.bat
```

---

## Supported Languages & Alternative Engines
- **300+ Neural Voices (40+ Languages):** Run `edge-tts --list-voices` to view all voices and add any `('Label', 'Voice-ID')` tuple to `VOICES` in `core/engine.py`.
- **Offline / Alternative Engines:** Synthesis is isolated inside `TTSEngine.synth_chunk` in `core/engine.py`. You can plug in **`piper-tts`** (100% offline ONNX neural models), **`gTTS`**, or **`espeak-ng`** by replacing that single subprocess call.

---

## Architecture & Engineering Highlights
```text
voxlite/
├── core/       # Shared engine: VTT parser, chunker, MD5 cache & 4-worker parallel synthesis
├── linux/      # GTK 3 UI, Wayland/X11 clipboard bridge & XDG_RUNTIME_DIR (chmod 0700) IPC
└── windows/    # CustomTkinter Win11 UI, Windows Named Pipes IPC & global Alt+G hotkey
```
- **Zero-Polling Event Loop:** Uses `mpv`'s native JSON IPC `observe_property` stream in a background thread instead of UI timer polling, preventing main-thread stutter.
- **Privilege & IPC Isolation (Linux):** Stores UNIX domain sockets and temporary caches inside `$XDG_RUNTIME_DIR/tts-reader` (`chmod 0700`, RAM-backed `tmpfs`).

---

## Privacy & Third-Party Service Disclaimer
- **No Telemetry:** Collects zero usage metrics locally. Selected text is sent over HTTPS to Microsoft's online speech endpoints via `edge-tts`; avoid synthesizing sensitive credentials or confidential data.
- **No Affiliation & Warranty:** Independent open-source project **not affiliated with, endorsed by, or sponsored by Microsoft Corporation**. Provided "as is" under the MIT License.

---

## Author & Contact
Built by **Josue de Melo** — *AI Solutions Builder & Desktop Automation Developer*

- **GitHub:** [@Josue-py-ai](https://github.com{GH_USER})
- **Issues & Feature Requests:** Open an [Issue](../../issues) to report bugs or suggest features.
- **Direct Contact:** [josuedemelo@gmail.com](mailto:josuedemelo@gmail.com)
- **License:** Licensed under the **MIT License** — see [LICENSE](LICENSE).
