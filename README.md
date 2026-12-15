# VoxLite — Lightweight Neural TTS Reader for Linux (`< 5 MB`)

A lightweight, fast, and privacy-focused **Text-to-Speech (TTS) desktop reader** for Linux desktops. It provides a compact GTK 3 floating player with natural neural voices — without installing a ~1 GB browser.

> **Important Notice Regarding Voice Engines:**
> This repository contains **only the lightweight desktop interface and controller scripts**. It **does not bundle proprietary voice models or offline speech engines**. To synthesize audio, it relies on the open-source **`edge-tts`** CLI package, which connects to Microsoft Edge's online neural speech service (active internet connection required for uncached text).

---

## System Compatibility & Supported Linux Distributions

### 1. Out-of-the-Box Automated Support (`./install.sh`)
Tested and fully automated (including GNOME `Super + G` global shortcut registration):
- **Ubuntu (GNOME Wayland):** `22.04 LTS`, `24.04 LTS`, `25.10`, `26.04 LTS`
- **Debian (GNOME Wayland):** `12 (Bookworm)`, `13 (Trixie)`

### 2. Compatible Linux Distributions (Manual Dependency & Shortcut Setup)
The GTK 3 + `mpv` player works natively on other modern Linux distributions by installing the equivalent system packages (`python3-gobject`, `gtk3`, `mpv`, `wl-clipboard` or `xclip`, `pipx`) and binding `~/.local/bin/ler-texto` to a custom keyboard shortcut in your desktop environment:
- **Fedora Workstation (GNOME):** `39`, `40`, `41+` (`sudo dnf install python3-gobject gtk3 mpv wl-clipboard pipx`)
- **Arch Linux / Manjaro / EndeavourOS:** Rolling Release (`sudo pacman -S python-gobject gtk3 mpv wl-clipboard python-pipx`)
- **Linux Mint (`21.x` / `22.x`) & Zorin OS (`17+`):** Compatible on X11 using `xclip` and manual shortcut binding in Cinnamon/XFCE settings.
- **Pop!_OS (`22.04` / `24.04`):** Compatible with manual shortcut binding in Settings.

*(Note: Windows and macOS are **not** supported due to reliance on Linux `XDG_RUNTIME_DIR`, UNIX domain sockets, and Wayland/X11 clipboard utilities).*

### Minimum Requirements
- **Python:** `3.10+` with PyGObject (`gi`) and GTK `3.24+`
- **Media Backend:** `mpv` `0.34+` (with JSON IPC support)
- **Disk Space:** `< 5 MB` (audio cache is stored temporarily in RAM via `tmpfs`)

---

## Key Features
- **Menu Launcher & Global Shortcut (`Super + G`):** Launch directly from the Applications menu (**TTS Reader** — can be pinned to your Dock) or trigger instantly on any selected text with **`Super + G`**.
- **Built-in Language & Voice Selector:** Switch effortlessly between languages and neural voices directly from the player toolbar.
- **Live Editable Text Box & Diff-Sync:** Paste multiple snippets or edit text mid-playback. Only newly added or modified chunks are synthesized in parallel (`4 workers`), preserving your current playback position.
- **Smooth Karaoke Highlighting:** Synchronizes word-group highlights and auto-scrolls in real time via `mpv` IPC property observers (zero UI polling lag). Double-click any phrase to jump directly to it.
- **Multi-User Security:** Isolates UNIX IPC sockets and temporary audio caches inside `$XDG_RUNTIME_DIR/tts-reader` (`chmod 700`, RAM-backed `tmpfs`).

---

## Supported Languages & Adding New Voices

### 1. Built-in Toolbar Presets
- **Portuguese (Brazil):** `pt-BR-FranciscaNeural` (Female), `pt-BR-AntonioNeural` (Male)
- **English (US):** `en-US-AriaNeural` (Female), `en-US-GuyNeural` (Male)
- **Spanish (Spain):** `es-ES-ElviraNeural` (Female)
- **French (France):** `fr-FR-DeniseNeural` (Female)

### 2. Adding Any of the 300+ Neural Voices (40+ Languages)
1. List all available voices in your terminal:
   ```bash
   edge-tts --list-voices
   ```
2. Add any `('Label', 'Voice-ID')` tuple to `self.voices` inside `player-tts.py`.

---

## Using Alternative TTS Engines (Offline / Other Providers)
The synthesis logic is isolated inside `synth_chunk` in `player-tts.py`. You can replace `edge-tts` with **`piper-tts`** (100% offline ONNX neural models), **`gTTS`**, or **`espeak-ng`** by updating that single `subprocess.run` call.

---

## Installation (Ubuntu / Debian)
```bash
git clone git@github.com:Josue-py-ai/voxlite.git
cd voxlite
./install.sh
```

---

## Privacy & Third-Party Service Disclaimer
- **No Telemetry:** This application collects zero usage metrics or personal data locally. However, when synthesizing text via `edge-tts`, the selected text is transmitted over HTTPS to Microsoft's online speech endpoints. Avoid sending sensitive passwords, API keys, or confidential documents.
- **No Affiliation & Warranty:** This project is an independent open-source interface and is **not affiliated with, endorsed by, or sponsored by Microsoft Corporation**. All product names and voices remain the property of their respective owners. Availability of online neural voices depends entirely on third-party endpoints and the upstream `edge-tts` library.
- **Limitation of Liability:** Provided "as is", without warranty of any kind, under the terms of the MIT License.

---

## Credits & License
- **`edge-tts`** by *rany2* (LGPL-3.0) — Python CLI for Microsoft Edge's online neural TTS service.
- **`mpv`** — Lightweight media player controlled via JSON IPC sockets.
- **License:** Free and open-source software licensed under the **MIT License** — see [LICENSE](LICENSE).

---

## Architecture & Engineering Highlights
Designed with a focus on **low memory footprint, responsiveness, and multi-user Linux security**:
- **Zero-Polling Event Loop:** Uses `mpv`'s native JSON IPC `observe_property` stream in a dedicated background thread instead of UI timer polling, eliminating GTK main-thread stutter during word-level karaoke highlighting.
- **Parallel Diff-Sync Engine:** Splits text deterministically into chunks and synthesizes uncached blocks concurrently via `ThreadPoolExecutor(max_workers=4)`. Editing or pasting text mid-playback updates the `mpv` playlist atomically via `.m3u` while preserving the active playback timestamp.
- **Privilege & IPC Isolation:** Stores UNIX domain sockets and temporary audio caches inside `$XDG_RUNTIME_DIR/tts-reader` (`chmod 0700`, memory-backed `tmpfs`), preventing cross-user snooping or IPC command injection on multi-user workstations.

---

## Author & Contact
Built by **Josue de Melo** — *AI Solutions Builder & Linux Automation Developer*

- **GitHub:** [@Josue-py-ai](https://github.com)
- **Issues & Feature Suggestions:** Use the [GitHub Issues](../../issues) tab to propose new features, report bugs, or request custom adaptations.
- **Direct Contact:** [josuedemelo@gmail.com](mailto:josuedemelo@gmail.com)
