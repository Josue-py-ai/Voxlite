#!/usr/bin/env python3
import os, sys, socket, threading
import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, GLib
GLib.set_prgname("leitor-tts")

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from tts_backend import APP_SOCK
from ui_window import VoxLiteWindow

def start_ipc_listener(window):
    if os.path.exists(APP_SOCK):
        os.remove(APP_SOCK)
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as srv:
        srv.bind(APP_SOCK)
        os.chmod(APP_SOCK, 0o600)
        srv.listen(5)
        while window.mpv.running:
            conn, _ = srv.accept()
            with conn:
                raw = b"".join(iter(lambda: conn.recv(65536), b"")).decode("utf-8", errors="replace").strip()
                if raw:
                    GLib.idle_add(window.load_clipboard, raw)

if __name__ == "__main__":
    win = VoxLiteWindow()
    win.show_all()
    threading.Thread(target=start_ipc_listener, args=(win,), daemon=True).start()
    if len(sys.argv) > 1 and sys.argv[1] == "--auto":
        GLib.idle_add(win.load_clipboard)
    Gtk.main()
