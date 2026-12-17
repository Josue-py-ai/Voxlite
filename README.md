# VoxLite — Lightweight Neural TTS Reader

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB.svg?logo=python&logoColor=white)](https://python.org)
[![Platform](https://img.shields.io/badge/Platform-Linux%20%7C%20Windows%2010%2F11-lightgrey.svg)](#system-compatibility)
[![Footprint](https://img.shields.io/badge/Footprint-%3C%205%20MB-brightgreen.svg)](#architecture--engineering-highlights)

A fast, lightweight, and privacy-focused **Text-to-Speech (TTS) desktop reader** for **Linux** and **Windows 10/11**. It provides a compact floating player with natural neural voices and live karaoke highlighting — without installing a ~1 GB browser.

![VoxLite Preview](assets/preview.png)

> [!IMPORTANT]
> **Voice Engine Notice:** This repository contains **only the lightweight desktop interface and controller scripts**. It **does not** bundle proprietary voice models or offline speech engines. To synthesize audio, it relies on the open-source **`edge-tts`** CLI package, which connects to Microsoft Edge's online neural speech service (active internet connection required for uncached text).

---

## What's New in v1.2.0
- **Rich Markdown Rendering & Semantic Table Reading:** Automatically styles headings, bold, italic, and inline code inside the editor while hiding raw Markdown delimiters (`**`, `###`). Linearizes Markdown (`| Col | Val |`) and web TSV tables into natural spoken sentences (`"Column: Value."`) without reading raw pipes or symbols.
- **Background & Bluetooth Media Controls (MPRIS2 & Windows Taskbar):** Added native D-Bus **MPRIS2** integration on Linux (GNOME top-bar media widget, lock screen, and hardware/Bluetooth media keys) and Windows Taskbar thumbnail buttons (`ITaskbarList3`) + media key hooks on Windows 10/11.
- **Enhanced Reading Ergonomics:** Added Unicode `NFC` normalization, automatic RTL script detection, live block progress counter (`1/N`), dynamic font zoom (`Ctrl + Scroll`, `Ctrl +`, `Ctrl -`, `Ctrl + 0`), active-window `Esc` Play/Pause, and `Alt + Left/Right` block navigation (keeping arrow keys free for text editing).

---

## Key Features
- **Global Shortcut & App Launcher:**
  - **Linux:** Launch from the Applications menu (**VoxLite**) or trigger on any selected text with **`Super + G`**.
  - **Windows 10/11:** Launch from the Desktop shortcut or trigger on any selected text with **`Alt + G`**.
- **Built-in Language & Voice Selector:** Switch effortlessly between **PT-BR** (Francisca / Antonio), **EN-US** (Aria / Guy), **ES-ES** (Elvira), and **FR-FR** (Denise) directly from the player toolbar.
- **Live Editable Text Box & Parallel Diff-Sync:** Paste multiple snippets or edit text mid-playback. Only newly added or modified chunks are synthesized in parallel (`4 workers`), preserving your current playback position.
- **Smooth Karaoke & Instant Seek (`Ctrl + Left-Click` / `Ctrl + Enter`):** Synchronizes word-group highlights and auto-scrolls in real time via `mpv` IPC property observers (zero UI polling lag). Hold **`Ctrl` + Left-Click** on any phrase (or press **`Ctrl + Enter`** at the text cursor) to jump directly to that sentence.
- **Full Playback & Keyboard Controls:** Block navigation (`⏮` / `⏭` or `Alt + Left/Right`), `Esc` Play/Pause (when focused), hardware/Bluetooth media key support, font zoom (`Ctrl + Scroll` / `Ctrl +/-/0`), Stop (resets to start without closing), and speed toggle (`1.0x` to `1.8x`).

---

## System Compatibility

### Linux (GTK 3 + Wayland / X11)
- **Automated Support (`./linux/install.sh`):** Ubuntu `22.04 LTS`, `24.04 LTS`, `25.10`, `26.04 LTS`, Debian `12 (Bookworm)`, `13 (Trixie)`, and Pop!_OS `22.04+` (GNOME).
- **Manual Setup Compatible:** Fedora Workstation (`39+`), Arch Linux / Manjaro / EndeavourOS, Linux Mint (`21+`), and Zorin OS (`17+`) via equivalent system packages (`python3-gobject`, `gtk3`, `mpv`, `wl-clipboard`/`xclip`, `pipx`).

### Windows (CustomTkinter + Named Pipes IPC)
- **Supported Versions:** **Windows 10** (`1809+` / `21H2+`), **Windows 11** (`22H2` / `23H2` / `24H2+`), and **Windows Server** (`2019` / `2022+`) with Python `3.10+`.
- *(Note: Windows 7 and 8.1 are not supported because Python 3.10+ requires Windows 10/Server 2019 or newer).*

---

## Quick Installation

### 1. Linux

#### Ubuntu (`22.04`–`26.04`), Debian (`12`–`13`) & Pop!_OS (`22.04+`) — Automated GNOME Setup
```bash
git clone https://github.com/Josue-py-ai/voxlite.git
cd voxlite
./linux/install.sh
```

#### Linux Mint (`21+`), Zorin OS (`17+`), Fedora (`39+`), Arch Linux, Manjaro & EndeavourOS
```bash
# Ubuntu-based non-GNOME / Linux Mint (21+) / Zorin OS (17+):
sudo apt update && sudo apt install -y python3-gi gir1.2-gtk-3.0 mpv wl-clipboard xclip pipx

# Fedora Workstation (39+):
sudo dnf install -y python3-gobject gtk3 mpv wl-clipboard xclip pipx

# Arch Linux / Manjaro / EndeavourOS (Rolling Release):
sudo pacman -S --needed python-gobject gtk3 mpv wl-clipboard xclip python-pipx

# Install edge-tts and link VoxLite launchers:
pipx install edge-tts
mkdir -p ~/.local/bin ~/.local/share/applications
ln -sf "\$(pwd)/linux/player-tts.py" ~/.local/bin/player-tts.py
ln -sf "\$(pwd)/linux/ler-texto" ~/.local/bin/ler-texto
ln -sf "\$(pwd)/linux/leitor-tts.desktop" ~/.local/share/applications/leitor-tts.desktop
update-desktop-database ~/.local/share/applications
# Finally, bind ~/.local/bin/ler-texto to Super+G in your Desktop Environment keyboard settings.
```

### 2. Windows 10 (`1809+`), Windows 11 (`22H2+`) & Windows Server (`2019+`)
```bat
git clone https://github.com/Josue-py-ai/voxlite.git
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
└── windows/    # CustomTkinter Win10/11 UI, Windows Named Pipes IPC & global Alt+G hotkey
```
- **Zero-Polling Event Loop:** Uses `mpv`'s native JSON IPC `observe_property` stream in a background thread instead of UI timer polling, preventing main-thread stutter.
- **Privilege & IPC Isolation (Linux):** Stores UNIX domain sockets and temporary caches inside `$XDG_RUNTIME_DIR/tts-reader` (`chmod 0700`, RAM-backed `tmpfs`), following the freedesktop.org multi-user security standard.

---

## Privacy & Third-Party Service Disclaimer
- **No Telemetry:** Collects zero usage metrics locally. Selected text is sent over HTTPS to Microsoft's online speech endpoints via `edge-tts`; avoid synthesizing sensitive credentials or confidential data.
- **No Affiliation & Warranty:** Independent open-source project **not affiliated with, endorsed by, or sponsored by Microsoft Corporation**. Provided "as is" under the MIT License.

---

## Author & Contact
Built by **Josue de Melo** — *AI Solutions Builder & Desktop Automation Developer*

- **GitHub:** [@Josue-py-ai](https://github.com/Josue-py-ai)
- **Issues & Feature Requests:** Open an [Issue](../../issues) to report bugs or suggest features.
- **Direct Contact:** [josuedemelo@gmail.com](mailto:josuedemelo@gmail.com)
- **License:** Licensed under the **MIT License** — see [LICENSE](LICENSE).

> If you find **VoxLite** useful, consider giving this repository a ⭐ **Star**!
