#!/usr/bin/env python3
import sys, os, re, json, time, socket, subprocess, threading, hashlib, shutil
from concurrent.futures import ThreadPoolExecutor
import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, Gdk, GLib, Pango
GLib.set_prgname("leitor-tts")

RDIR = os.path.join(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}", "tts-reader")
os.makedirs(RDIR, mode=0o700, exist_ok=True)
os.chmod(RDIR, 0o700)

MPV_SOCK, APP_SOCK = os.path.join(RDIR, "mpv.sock"), os.path.join(RDIR, "app.sock")
MPV_BIN = shutil.which("mpv") or "/usr/bin/mpv"
EDGE_BIN = os.path.expanduser("~/.local/bin/edge-tts")

def to_sec(t):
    p = t.replace(",", ".").split(":")
    return float(p[-1]) + int(p[-2]) * 60 + (int(p[-3]) * 3600 if len(p) == 3 else 0)

def parse_vtt(path):
    if not os.path.exists(path):
        return []
    txt = open(path, encoding="utf-8").read()
    hits = re.findall(r"(\d+:\d+[\d:.]+)\s*-->\s*(\d+:\d+[\d:.]+)\s*\n([^\n]+)", txt)
    cues = []
    for s, e, w in hits:
        words = w.strip().split()
        if not words: continue
        t0, t1 = to_sec(s), to_sec(e)
        dur = max(0.05, t1 - t0)
        step = 4
        for i in range(0, len(words), step):
            part = " ".join(words[i:i+step])
            cues.append({
                "start": t0 + (i / len(words)) * dur,
                "end": t0 + (min(len(words), i + step) / len(words)) * dur,
                "text": part
            })
    return cues

def split_chunks(text, limit=280):
    chunks = []
    for p in re.split(r"\n+", text.strip()):
        if not (p := p.strip()): continue
        if len(p) <= limit:
            chunks.append(p)
        else:
            cur = ""
            for s in re.split(r"(?<=[.!?])\s+", p):
                if len(cur) + len(s) + 1 <= limit: cur = f"{cur} {s}".strip()
                else:
                    if cur: chunks.append(cur)
                    cur = s
            if cur: chunks.append(cur)
    return chunks

class TTSPlayer(Gtk.Window):
    def __init__(self):
        super().__init__(title="VoxLite")
        self.set_default_size(620, 340)
        self.set_keep_above(True)
        self.connect("destroy", self.on_quit)

        self.paused, self.finished, self.running = True, False, True
        self.speeds, self.spd_i = [1.0, 1.2, 1.5, 1.8], 1
        self.voices = [('PT-BR (Francisca)', 'pt-BR-FranciscaNeural'), ('PT-BR (Antonio)', 'pt-BR-AntonioNeural'), ('EN-US (Aria)', 'en-US-AriaNeural'), ('EN-US (Guy)', 'en-US-GuyNeural'), ('ES-ES (Elvira)', 'es-ES-ElviraNeural'), ('FR-FR (Denise)', 'fr-FR-DeniseNeural')]
        self.voice = self.voices[0][1]
        self.token, self.items, self.active_key = 0, [], None
        self.p_idx, self.pct, self.t_pos, self.idle, self.syncing = 0, 0.0, 0.0, True, False
        self.prog_edit, self.deb_id = False, None

        for s in (MPV_SOCK, APP_SOCK):
            if os.path.exists(s): os.remove(s)

        self.mpv = subprocess.Popen(
            [MPV_BIN, "--no-video", "--idle=yes", "--keep-open=yes", f"--speed={self.speeds[self.spd_i]}", f"--input-ipc-server={MPV_SOCK}"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )

        vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_top=10, margin_bottom=10, margin_start=14, margin_end=14)
        self.add(vbox)

        self.scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1)
        self.scale.set_draw_value(False)
        self.scale.connect("change-value", self.on_seek)
        vbox.pack_start(self.scale, False, False, 0)

        hbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6, halign=Gtk.Align.CENTER)
        vbox.pack_start(hbox, False, False, 0)

        btns = [
            ("btn_read", "📋 Paste & Read", 125, "Read selection/clipboard", lambda _: self.load_clipboard()),
            ("btn_clr", "🧹 Clear", 72, "Clear text box", self.clear_box),
            ("btn_prev", "⏮", 44, "Previous block / Restart", self.prev_block),
            ("btn_play", "▶ Play", 105, "Play / Pause / Repeat", self.toggle_play),
            ("btn_next", "⏭", 44, "Next block", self.next_block),
            ("btn_spd", f"{self.speeds[self.spd_i]}x", 52, "Speed", self.cycle_speed),
            ("btn_txt", "📄 Text", 68, "Toggle text panel", self.toggle_panel),
            ("btn_stop", "⏹", 42, "Stop", self.stop_play),
        ]
        for attr, lbl, w, tip, cb in btns:
            b = Gtk.Button(label=lbl)
            b.set_size_request(w, 40)
            b.set_tooltip_text(tip)
            b.connect("clicked", cb)
            hbox.pack_start(b, False, False, 0)
            setattr(self, attr, b)

        self.cmb_voice = Gtk.ComboBoxText()
        self.cmb_voice.set_tooltip_text("Select neural voice / language")
        for label, vid in self.voices:
            self.cmb_voice.append(vid, label)
        self.cmb_voice.set_active(0)
        self.cmb_voice.connect("changed", self.on_voice_changed)
        hbox.pack_start(self.cmb_voice, False, False, 0)

        self.scroll = Gtk.ScrolledWindow(vexpand=True)
        self.scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        vbox.pack_start(self.scroll, True, True, 0)

        self.tv = Gtk.TextView(editable=True, cursor_visible=True, wrap_mode=Gtk.WrapMode.WORD_CHAR, left_margin=12, right_margin=12, top_margin=10, bottom_margin=10)
        self.tv.override_font(Pango.FontDescription("Sans 13"))
        self.tv.connect("button-press-event", self.on_dbl_click)
        self.scroll.add(self.tv)

        self.buf = self.tv.get_buffer()
        self.buf.connect("changed", self.on_buf_changed)
        self.hl = self.buf.create_tag("hl", background="#f9e2af", foreground="#1e1e2e", weight=Pango.Weight.BOLD)

        threading.Thread(target=self.ipc_server, daemon=True).start()
        threading.Thread(target=self.mpv_observer, daemon=True).start()

    def mpv_cmd(self, cmd):
        for _ in range(15):
            if os.path.exists(MPV_SOCK): break
            time.sleep(0.03)
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
                s.settimeout(0.3)
                s.connect(MPV_SOCK)
                s.sendall((json.dumps({"command": cmd}) + "\n").encode())
                return json.loads(s.recv(1024).decode("utf-8", errors="replace"))
        except Exception:
            return None

    def mpv_observer(self):
        for _ in range(40):
            if os.path.exists(MPV_SOCK): break
            time.sleep(0.05)
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
                s.connect(MPV_SOCK)
                for i, p in enumerate(["playlist-pos", "percent-pos", "time-pos", "core-idle"], 1):
                    s.sendall((json.dumps({"command": ["observe_property", i, p]}) + "\n").encode())
                buf = ""
                while self.running and (data := s.recv(4096).decode("utf-8", errors="replace")):
                    buf += data
                    while "\n" in buf:
                        line, buf = buf.split("\n", 1)
                        msg = json.loads(line) if line.strip() else {}
                        if msg.get("event") == "property-change":
                            n, d = msg.get("name"), msg.get("data")
                            if n == "playlist-pos" and isinstance(d, int): self.p_idx = d
                            elif n == "percent-pos" and d is not None: self.pct = float(d)
                            elif n == "time-pos" and d is not None: self.t_pos = float(d)
                            elif n == "core-idle" and isinstance(d, bool): self.idle = d
                            GLib.idle_add(self.update_ui)
        except Exception:
            pass

    def update_ui(self):
        tot = len(self.items)
        if not tot: return False
        if 0 <= self.p_idx < tot:
            self.scale.set_value(((self.p_idx + self.pct / 100.0) / tot) * 100.0)
            for ci, c in enumerate(self.items[self.p_idx]["cues"]):
                if c["start"] - 0.06 <= self.t_pos <= c["end"] + 0.12:
                    if (self.p_idx, ci) != self.active_key and c["e"] > c["s"]:
                        self.active_key = (self.p_idx, ci)
                        self.buf.remove_tag(self.hl, self.buf.get_start_iter(), self.buf.get_end_iter())
                        si, ei = self.buf.get_iter_at_offset(c["s"]), self.buf.get_iter_at_offset(c["e"])
                        self.buf.apply_tag(self.hl, si, ei)
                        self.tv.scroll_to_iter(si, 0.15, True, 0.0, 0.35)
                    break
        if self.idle and self.p_idx >= tot - 1 and not (self.syncing or self.paused or self.finished):
            self.finished, self.paused = True, True
            self.scale.set_value(100)
            self.btn_play.set_label("🔁 Repeat")
        return False

    def is_cached(self, txt):
        h = hashlib.md5(f'{self.voice}:{txt}'.encode()).hexdigest()[:12]
        mp3, vtt = os.path.join(RDIR, f"tts_{h}.mp3"), os.path.join(RDIR, f"tts_{h}.vtt")
        return os.path.exists(mp3) and os.path.getsize(mp3) > 0 and os.path.exists(vtt)

    def synth_chunk(self, txt):
        h = hashlib.md5(f'{self.voice}:{txt}'.encode()).hexdigest()[:12]
        mp3, vtt, ftxt = [os.path.join(RDIR, f"tts_{h}.{ext}") for ext in ("mp3", "vtt", "txt")]
        if not self.is_cached(txt):
            open(ftxt, "w", encoding="utf-8").write(txt)
            subprocess.run([EDGE_BIN, "--voice", self.voice, "-f", ftxt, "--write-media", mp3, "--write-subtitles", vtt], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if not (os.path.exists(mp3) and os.path.getsize(mp3) > 0):
            return None
        cues = parse_vtt(vtt) or [{"start": 0.0, "end": 9999.0, "text": txt}]
        for c in cues: c["s"], c["e"] = 0, 0
        return {"hash": h, "mp3": mp3, "raw": txt, "cues": cues}

    def map_offsets(self, items):
        full = self.get_text()
        norm_chars, idx_map = [], []
        for i, ch in enumerate(full):
            if ch.isspace():
                if not norm_chars or norm_chars[-1] != " ":
                    norm_chars.append(" "); idx_map.append(i)
            else:
                norm_chars.append(ch); idx_map.append(i)
        norm_full = "".join(norm_chars)
        pos = 0
        for it in items:
            for c in it["cues"]:
                target = " ".join(c["text"].split())
                found = norm_full.find(target, pos)
                if found != -1:
                    end_norm = min(len(idx_map) - 1, found + len(target) - 1)
                    c["s"] = idx_map[found]
                    c["e"] = idx_map[end_norm] + 1
                    pos = found + len(target)

    def sync_text(self, text, restart=False):
        chunks = split_chunks(text)
        if not chunks: return
        self.token += 1
        tok, self.syncing = self.token, True
        prev_items = list(self.items)
        cur_h = prev_items[self.p_idx]["hash"] if (not restart and 0 <= self.p_idx < len(prev_items)) else None
        cur_t = self.t_pos
        uncached_total = sum(1 for c in chunks if not self.is_cached(c))

        if restart:
            self.items, self.active_key, self.finished, self.paused, self.p_idx = [], None, False, False, 0
            self.scale.set_value(0)
            self.mpv_cmd(["stop"])
            self.btn_play.set_label("⏸ Pause")

        if uncached_total > 0:
            self.btn_read.set_label(f"⏳ 0/{uncached_total}...")
        threading.Thread(target=self._worker, args=(chunks, tok, restart, cur_h, cur_t, uncached_total), daemon=True).start()

    def _worker(self, chunks, tok, restart, cur_h, cur_t, uncached_total):
        built, newly_done = [], 0
        was_cached = [self.is_cached(c) for c in chunks]
        with ThreadPoolExecutor(max_workers=4) as pool:
            for i, fut in enumerate(pool.map(self.synth_chunk, chunks)):
                if tok != self.token: return
                if not was_cached[i]: newly_done += 1
                if fut: built.append(fut)
                def ui_step(idx=i, snap=list(built), nd=newly_done):
                    if tok != self.token: return
                    if not snap and idx == 0:
                        self.syncing = False
                        self.btn_read.set_label("⚠️ Error")
                        return
                    if restart and idx == 0 and snap:
                        self.map_offsets(snap)
                        self.items = snap
                        self.mpv_cmd(["loadfile", snap[0]["mp3"], "replace"])
                        self.mpv_cmd(["set_property", "pause", False])
                        self.present()
                    elif restart and idx > 0 and snap:
                        self.items = snap
                        self.mpv_cmd(["loadfile", snap[-1]["mp3"], "append-play"])

                    if idx + 1 < len(chunks):
                        if uncached_total > 0:
                            self.btn_read.set_label(f"⏳ {min(nd, uncached_total)}/{uncached_total}...")
                    else:
                        self.syncing = False
                        self.btn_read.set_label("📋 Paste & Read")
                        if snap:
                            self.map_offsets(snap)
                            self.items = snap
                            if not restart:
                                old_hashes = [x["hash"] for x in prev_items]
                                new_hashes = [x["hash"] for x in snap]
                                # Se os blocos que já existiam não mudaram, apenas anexa os novos ao final sem interromper o áudio!
                                if old_hashes and len(new_hashes) >= len(old_hashes) and new_hashes[:len(old_hashes)] == old_hashes:
                                    for extra in snap[len(old_hashes):]:
                                        self.mpv_cmd(["loadfile", extra["mp3"], "append-play"])
                                else:
                                    t_idx = next((k for k, x in enumerate(snap) if x["hash"] == cur_h), 0)
                                    # Remove itens futuros antigos e reinsere a partir do próximo sem reiniciar o áudio atual
                                    if cur_h and t_idx == self.p_idx:
                                        for rem_i in range(len(prev_items) - 1, t_idx, -1):
                                            self.mpv_cmd(["playlist-remove", rem_i])
                                        for extra in snap[t_idx + 1:]:
                                            self.mpv_cmd(["loadfile", extra["mp3"], "append-play"])
                                    else:
                                        m3u = os.path.join(RDIR, "queue.m3u")
                                        open(m3u, "w", encoding="utf-8").write("\n".join(x["mp3"] for x in snap) + "\n")
                                        self.mpv_cmd(["set_property", "playlist-start", t_idx])
                                        self.mpv_cmd(["loadlist", m3u, "replace"])
                                if self.finished:
                                    self.finished, self.paused = False, False
                                    self.mpv_cmd(["set_property", "pause", False])
                                    self.btn_play.set_label("⏸ Pause")
                GLib.idle_add(ui_step)

    def get_text(self):
        return self.buf.get_text(self.buf.get_start_iter(), self.buf.get_end_iter(), True).strip()

    def on_buf_changed(self, _):
        if self.prog_edit: return
        if self.deb_id: GLib.source_remove(self.deb_id)
        self.deb_id = GLib.timeout_add(450, lambda: (setattr(self, "deb_id", None), self.sync_text(self.get_text(), restart=False), False)[2])

    def load_clipboard(self, txt=None):
        if not txt:
            for cmd in (["wl-paste", "--primary"], ["wl-paste"]):
                try:
                    if (out := subprocess.check_output(cmd, stderr=subprocess.DEVNULL, timeout=0.5).decode("utf-8", errors="replace").strip()):
                        txt = out; break
                except Exception: pass
        if txt:
            self.prog_edit = True
            self.buf.set_text(txt.strip())
            self.prog_edit = False
            self.sync_text(txt.strip(), restart=True)

    def clear_box(self, _):
        self.token += 1; self.syncing = False; self.stop_play(None)
        self.prog_edit = True; self.buf.set_text(""); self.prog_edit = False
        self.items = []; self.btn_read.set_label("📋 Paste & Read"); self.btn_play.set_label("▶ Play"); self.tv.grab_focus()

    def prev_block(self, _):
        if not self.items: return
        self.finished = False
        if self.t_pos > 1.5 or self.p_idx == 0: self.mpv_cmd(["seek", 0, "absolute"])
        else: self.mpv_cmd(["playlist-play-index", self.p_idx - 1])
        if self.paused: self.paused = False; self.mpv_cmd(["set_property", "pause", False]); self.btn_play.set_label("⏸ Pause")

    def next_block(self, _):
        if self.items and self.p_idx + 1 < len(self.items):
            self.finished = False
            self.mpv_cmd(["playlist-play-index", self.p_idx + 1])
            if self.paused: self.paused = False; self.mpv_cmd(["set_property", "pause", False]); self.btn_play.set_label("⏸ Pause")

    def toggle_play(self, _):
        if not self.items:
            if (t := self.get_text()): self.sync_text(t, restart=True)
            return
        if self.finished:
            self.finished, self.paused, self.active_key = False, False, None
            self.buf.remove_tag(self.hl, self.buf.get_start_iter(), self.buf.get_end_iter())
            self.scale.set_value(0)
            self.mpv_cmd(["playlist-play-index", 0])
            GLib.timeout_add(70, lambda: (self.mpv_cmd(["seek", 0, "absolute"]), self.mpv_cmd(["set_property", "pause", False]), False)[2])
            self.btn_play.set_label("⏸ Pause"); return
        self.paused = not self.paused
        self.mpv_cmd(["set_property", "pause", self.paused])
        self.btn_play.set_label("▶ Resume" if self.paused else "⏸ Pause")

    def stop_play(self, _):
        self.paused, self.finished, self.active_key = True, False, None
        self.mpv_cmd(["set_property", "pause", True])
        if self.items:
            self.mpv_cmd(["playlist-play-index", 0])
            GLib.timeout_add(60, lambda: (self.mpv_cmd(["seek", 0, "absolute"]), self.mpv_cmd(["set_property", "pause", True]), False)[2])
        self.scale.set_value(0); self.buf.remove_tag(self.hl, self.buf.get_start_iter(), self.buf.get_end_iter()); self.btn_play.set_label("▶ Start")

    def on_voice_changed(self, combo):
        vid = combo.get_active_id()
        if vid and vid != self.voice:
            self.voice = vid
            if (t := self.get_text()):
                self.sync_text(t, restart=True)

    def cycle_speed(self, _):
        self.spd_i = (self.spd_i + 1) % len(self.speeds)
        self.mpv_cmd(["set_property", "speed", self.speeds[self.spd_i]])
        self.btn_spd.set_label(f"{self.speeds[self.spd_i]}x")

    def toggle_panel(self, _):
        vis = not self.scroll.get_visible()
        self.scroll.set_visible(vis)
        self.resize(620, 340 if vis else 115)

    def on_seek(self, _, __, val):
        if not self.items: return
        self.finished = False
        idx = min(int((val / 100.0) * len(self.items)), len(self.items) - 1)
        lpct = ((val / 100.0) * len(self.items) - idx) * 100.0
        self.mpv_cmd(["playlist-play-index", idx])
        GLib.timeout_add(70, lambda: (self.mpv_cmd(["set_property", "percent-pos", lpct]), False)[1])

    def on_dbl_click(self, _, ev):
        if ev.type != Gdk.EventType._2BUTTON_PRESS or not self.items: return False
        bx, by = self.tv.window_to_buffer_coords(Gtk.TextWindowType.WIDGET, int(ev.x), int(ev.y))
        res = self.tv.get_iter_at_location(bx, by)
        off = (res[1] if isinstance(res, tuple) else res).get_offset()
        for pi, it in enumerate(self.items):
            for c in it["cues"]:
                if c["s"] <= off <= c["e"] + 2:
                    self.finished, self.paused = False, False
                    self.mpv_cmd(["playlist-play-index", pi])
                    GLib.timeout_add(70, lambda t=c["start"]: (self.mpv_cmd(["seek", t, "absolute"]), False)[1])
                    self.mpv_cmd(["set_property", "pause", False]); self.btn_play.set_label("⏸ Pause")
                    return True
        return False

    def ipc_server(self):
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as srv:
            srv.bind(APP_SOCK); os.chmod(APP_SOCK, 0o600); srv.listen(5)
            while self.running:
                conn, _ = srv.accept()
                with conn:
                    raw = b"".join(iter(lambda: conn.recv(65536), b"")).decode("utf-8", errors="replace").strip()
                    if raw: GLib.idle_add(self.load_clipboard, raw)

    def on_quit(self, *_):
        self.running = False
        if self.mpv.poll() is None: self.mpv.terminate()
        for s in (MPV_SOCK, APP_SOCK):
            if os.path.exists(s): os.remove(s)
        Gtk.main_quit()

if __name__ == "__main__":
    w = TTSPlayer(); w.show_all()
    if len(sys.argv) > 1 and sys.argv[1] == "--auto": GLib.idle_add(w.load_clipboard)
    Gtk.main()
