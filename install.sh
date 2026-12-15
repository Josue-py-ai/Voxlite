#!/bin/bash
set -e
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

sudo apt update && sudo apt install -y pipx mpv wl-clipboard xclip python3-gi gir1.2-gtk-3.0
pipx ensurepath
pipx install edge-tts || pipx upgrade edge-tts

mkdir -p ~/.local/bin ~/.local/share/applications
ln -sf "$DIR/player-tts.py" ~/.local/bin/player-tts.py
ln -sf "$DIR/ler-texto" ~/.local/bin/ler-texto
ln -sf "$DIR/leitor-tts.desktop" ~/.local/share/applications/leitor-tts.desktop
chmod +x "$DIR/player-tts.py" "$DIR/ler-texto"
update-desktop-database ~/.local/share/applications

python3 - << 'PY'
import subprocess, ast, os
base = "org.gnome.settings-daemon.plugins.media-keys"
cur = subprocess.check_output(["gsettings", "get", base, "custom-keybindings"]).decode().strip()
lst = [] if cur == "@as []" else ast.literal_eval(cur)
idx = 0
while f"/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/custom{idx}/" in lst:
    idx += 1
new_path = f"/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/custom{idx}/"
lst.append(new_path)
subprocess.run(["gsettings", "set", base, "custom-keybindings", str(lst)], check=True)
schema = f"{base}.custom-keybinding:{new_path}"
subprocess.run(["gsettings", "set", schema, "name", "TTS Reader"], check=True)
subprocess.run(["gsettings", "set", schema, "command", os.path.expanduser("~/.local/bin/ler-texto")], check=True)
subprocess.run(["gsettings", "set", schema, "binding", "<Super>g"], check=True)
PY
echo "Installation complete! Select any text and press Super + G."
