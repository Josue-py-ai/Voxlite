#!/usr/bin/env python3
import os, sys, re, json, time, shutil, tempfile, threading, subprocess, unicodedata
from concurrent.futures import ThreadPoolExecutor
import customtkinter as ctk
import pyperclip
import keyboard

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from core.engine import TTSEngine, VOICES, split_chunks
from win_media import WindowsMediaBridge

CACHE_DIR = os.path.join(tempfile.gettempdir(), "voxlite_cache")
PIPE_NAME = r"\\.\pipe\voxlite_mpv"
MPV_BIN = shutil.which("mpv") or "mpv.exe"

ctk.set_appearance_mode("System")
ctk.set_default_color_theme("blue")

class VoxLiteWin(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("VoxLite — Neural TTS Reader")
        self.geometry("720x390")
        self.attributes("-topmost", True)
        self.protocol("WM_DELETE_WINDOW", self.on_quit)

        self.engine = TTSEngine(CACHE_DIR)
        self.voice_map = dict(VOICES)
        self.voice = VOICES[0][1]
        self.speeds, self.spd_i, self.font_size = [1.0, 1.2, 1.5, 1.8], 1, 14
        self.paused, self.finished, self.running = True, False, True
        self.token, self.items, self.active_key = 0, [], None
        self.p_idx, self.pct, self.t_pos, self.idle, self.syncing = 0, 0.0, 0.0, True, False
        self.prog_edit, self.deb_id, self.nav_lock_until = False, None, 0.0

        self.mpv = subprocess.Popen(
            [MPV_BIN, "--no-video", "--idle=yes", f"--speed={self.speeds[self.spd_i]}", f"--input-ipc-server={PIPE_NAME}"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
        )

        self.slider = ctk.CTkSlider(self, from_=0, to=100, command=self.on_seek)
        self.slider.set(0)
        self.slider.pack(fill="x", padx=14, pady=(12, 6))

        bar = ctk.CTkFrame(self, fg_color="transparent")
        bar.pack(pady=4)

        self.btn_read = ctk.CTkButton(bar, text="📋 Paste & Read", width=115, command=self.load_clipboard)
        self.btn_read.pack(side="left", padx=2)
        ctk.CTkButton(bar, text="🧹 Clear", width=66, command=self.clear_box).pack(side="left", padx=2)
        ctk.CTkButton(bar, text="⏮", width=38, command=self.prev_block).pack(side="left", padx=2)
        self.btn_play = ctk.CTkButton(bar, text="▶ Play", width=90, command=self.toggle_play)
        self.btn_play.pack(side="left", padx=2)
        ctk.CTkButton(bar, text="⏭", width=38, command=self.next_block).pack(side="left", padx=2)
        self.btn_spd = ctk.CTkButton(bar, text=f"{self.speeds[self.spd_i]}x", width=48, command=self.cycle_speed)
        self.btn_spd.pack(side="left", padx=2)
        self.cmb_voice = ctk.CTkOptionMenu(bar, values=[v[0] for v in VOICES], width=130, command=self.on_voice_changed)
        self.cmb_voice.pack(side="left", padx=2)
        ctk.CTkButton(bar, text="⏹", width=38, command=self.stop_play).pack(side="left", padx=2)
        self.lbl_pos = ctk.CTkLabel(bar, text="", width=45)
        self.lbl_pos.pack(side="left", padx=(4, 0))

        self.textbox = ctk.CTkTextbox(self, font=("Segoe UI", self.font_size), wrap="word")
        self.textbox.pack(fill="both", expand=True, padx=14, pady=(6, 12))
        tb = self.textbox._textbox
        tb.tag_config("hl", background="#f9e2af", foreground="#1e1e2e")
        tb.tag_config("md_b", font=("Segoe UI", self.font_size, "bold"))
        tb.tag_config("md_i", font=("Segoe UI", self.font_size, "italic"))
        tb.tag_config("md_h", font=("Segoe UI", self.font_size + 3, "bold"))
        tb.tag_config("md_c", font=("Consolas", self.font_size - 1), background="#313244", foreground="#cdd6f4")
        tb.tag_config("md_tbl", font=("Consolas", self.font_size - 1))
        tb.tag_config("md_hide", elide=True)

        self.textbox.bind("<KeyRelease>", self.on_text_edited)
        self.textbox.bind("<<Paste>>", self.on_text_edited)
        tb.bind("<Control-Button-1>", self.on_ctrl_click)
        tb.bind("<Control-Return>", lambda e: self.on_ctrl_click(None))
        tb.bind("<Control-MouseWheel>", self.on_mouse_zoom)
        self.bind("<Escape>", lambda e: self.toggle_play())
        self.bind("<Alt-Left>", lambda e: self.prev_block())
        self.bind("<Alt-Right>", lambda e: self.next_block())
        self.bind("<Control-plus>", lambda e: self._set_font(self.font_size + 1))
        self.bind("<Control-equal>", lambda e: self._set_font(self.font_size + 1))
        self.bind("<Control-minus>", lambda e: self._set_font(self.font_size - 1))
        self.bind("<Control-0>", lambda e: self._set_font(14))

        keyboard.add_hotkey("alt+g", self.trigger_global_hotkey)
        self.media = WindowsMediaBridge(self, {
            "play_pause": self.toggle_play, "next": self.next_block,
            "prev": self.prev_block, "stop": self.stop_play
        })
        threading.Thread(target=self.mpv_observer, daemon=True).start()

    def mpv_cmd(self, cmd):
        try:
            with open(PIPE_NAME, "r+b", buffering=0) as f:
                f.write((json.dumps({"command": cmd}) + "\n").encode("utf-8"))
                buf = b""
                while b"\n" not in buf:
                    part = f.read(4096)
                    if not part: break
                    buf += part
                line = buf.split(b"\n", 1)[0].decode("utf-8", errors="replace")
                return json.loads(line) if line.strip() else None
        except Exception:
            return None

    def mpv_observer(self):
        for _ in range(40):
            if os.path.exists(PIPE_NAME): break
            time.sleep(0.05)
        try:
            with open(PIPE_NAME, "r+b", buffering=0) as f:
                for i, p in enumerate(["playlist-pos", "percent-pos", "time-pos", "idle-active"], 1):
                    f.write((json.dumps({"command": ["observe_property", i, p]}) + "\n").encode("utf-8"))
                while self.running:
                    line = f.readline().decode("utf-8", errors="replace")
                    if not line: break
                    if time.time() < self.nav_lock_until: continue
                    msg = json.loads(line)
                    if msg.get("event") == "property-change":
                        n, d = msg.get("name"), msg.get("data")
                        if n == "playlist-pos" and isinstance(d, int) and d >= 0: self.p_idx = d
                        elif n == "percent-pos" and d is not None: self.pct = float(d)
                        elif n == "time-pos" and d is not None: self.t_pos = float(d)
                        elif n == "idle-active" and d is True: self.idle = True
                        self.after(0, self.update_ui)
        except Exception:
            pass

    def style_markdown(self):
        tb = self.textbox._textbox
        for tag in ("md_b", "md_i", "md_h", "md_c", "md_tbl", "md_hide"):
            tb.tag_remove(tag, "1.0", "end")
        txt = self.get_text()
        for m in re.finditer(r"^(#{1,6}\s+)(.+)$", txt, flags=re.MULTILINE):
            tb.tag_add("md_hide", f"1.0+{m.start(1)}c", f"1.0+{m.end(1)}c")
            tb.tag_add("md_h", f"1.0+{m.start(2)}c", f"1.0+{m.end(2)}c")
        for m in re.finditer(r"(\*\*)(.+?)(\*\*)", txt):
            tb.tag_add("md_hide", f"1.0+{m.start(1)}c", f"1.0+{m.end(1)}c")
            tb.tag_add("md_b", f"1.0+{m.start(2)}c", f"1.0+{m.end(2)}c")
            tb.tag_add("md_hide", f"1.0+{m.start(3)}c", f"1.0+{m.end(3)}c")
        for m in re.finditer(r"(?<!\*)(\*)([^*]+?)(\*)(?!\*)", txt):
            tb.tag_add("md_hide", f"1.0+{m.start(1)}c", f"1.0+{m.end(1)}c")
            tb.tag_add("md_i", f"1.0+{m.start(2)}c", f"1.0+{m.end(2)}c")
            tb.tag_add("md_hide", f"1.0+{m.start(3)}c", f"1.0+{m.end(3)}c")
        for m in re.finditer(r"(`)([^`\n]+?)(`)", txt):
            tb.tag_add("md_hide", f"1.0+{m.start(1)}c", f"1.0+{m.end(1)}c")
            tb.tag_add("md_c", f"1.0+{m.start(2)}c", f"1.0+{m.end(2)}c")
            tb.tag_add("md_hide", f"1.0+{m.start(3)}c", f"1.0+{m.end(3)}c")
        for m in re.finditer(r"^(?:\|.+\||.+\t.+)$", txt, flags=re.MULTILINE):
            tb.tag_add("md_tbl", f"1.0+{m.start(0)}c", f"1.0+{m.end(0)}c")

    def update_ui(self):
        tot = len(self.items)
        if not tot: return
        if 0 <= self.p_idx < tot:
            self.slider.set(((self.p_idx + self.pct / 100.0) / tot) * 100.0)
            self.lbl_pos.configure(text=f"{self.p_idx + 1}/{tot}")
            for ci, c in enumerate(self.items[self.p_idx]["cues"]):
                if c["start"] - 0.06 <= self.t_pos <= c["end"] + 0.12:
                    if (self.p_idx, ci) != self.active_key and c["e"] > c["s"]:
                        self.active_key = (self.p_idx, ci)
                        tb = self.textbox._textbox
                        tb.tag_remove("hl", "1.0", "end")
                        s_idx, e_idx = f"1.0+{c['s']}c", f"1.0+{c['e']}c"
                        tb.tag_add("hl", s_idx, e_idx)
                        tb.see(s_idx)
                    break
        if self.idle and self.p_idx >= tot - 1 and not (self.syncing or self.paused or self.finished):
            self.finished, self.paused = True, True
            self.slider.set(100)
            self.btn_play.configure(text="🔁 Repeat")

    def get_text(self):
        return unicodedata.normalize("NFC", self.textbox.get("1.0", "end-1c")).strip()

    def trigger_global_hotkey(self):
        keyboard.send("ctrl+c")
        time.sleep(0.12)
        self.after(0, self.load_clipboard)

    def load_clipboard(self):
        txt = unicodedata.normalize("NFC", pyperclip.paste()).strip()
        if txt:
            self.prog_edit = True
            self.textbox.delete("1.0", "end")
            self.textbox.insert("1.0", txt)
            self.prog_edit = False
            self.sync_text(txt, restart=True)

    def on_text_edited(self, _=None):
        if self.prog_edit: return
        if self.deb_id: self.after_cancel(self.deb_id)
        self.deb_id = self.after(450, lambda: self.sync_text(self.get_text(), restart=False))

    def map_offsets(self, items):
        full = self.get_text()
        cursor = 0
        for it in items:
            raw = it["raw"]
            anchor = raw[:24].strip()
            found = full.find(anchor, cursor) if anchor else cursor
            if found == -1: found = cursor
            sl_start, sl_end = found, min(len(full), found + len(raw))
            cursor = sl_end
            cues = it.get("cues") or []
            if not cues: continue
            span = max(1, sl_end - sl_start)
            weights = [max(1, len(c["text"])) for c in cues]
            tot_w, acc_w = sum(weights), 0
            for c, w in zip(cues, weights):
                c["s"] = sl_start + int((acc_w / tot_w) * span)
                acc_w += w
                c["e"] = min(len(full), max(c["s"] + 1, sl_start + int((acc_w / tot_w) * span)))

    def sync_text(self, text, restart=False):
        chunks = split_chunks(text)
        if not chunks: return
        self.token += 1
        tok, self.syncing, self.idle = self.token, True, False
        cur_h = self.items[self.p_idx]["hash"] if (not restart and 0 <= self.p_idx < len(self.items)) else None
        uncached = sum(1 for c in chunks if not self.engine.is_cached(c, self.voice))
        self.style_markdown()

        if restart:
            self.items, self.active_key, self.finished, self.paused, self.p_idx = [], None, False, False, 0
            self.slider.set(0)
            self.mpv_cmd(["stop"])
            self.btn_play.configure(text="⏸ Pause")

        if uncached > 0:
            self.btn_read.configure(text=f"⏳ 0/{uncached}...")
        threading.Thread(target=self._worker, args=(chunks, tok, restart, cur_h, uncached), daemon=True).start()

    def _worker(self, chunks, tok, restart, cur_h, uncached):
        built, nd = [], 0
        was_cached = [self.engine.is_cached(c, self.voice) for c in chunks]
        try:
            with ThreadPoolExecutor(max_workers=4) as pool:
                for i, res in enumerate(pool.map(lambda c: self.engine.synth_chunk(c, self.voice), chunks)):
                    if tok != self.token: return
                    if not was_cached[i]: nd += 1
                    if res: built.append(res)
                    def step(idx=i, snap=list(built), done=nd):
                        if tok != self.token: return
                        if restart and idx == 0 and snap:
                            self.map_offsets(snap)
                            self.items = snap
                            self.mpv_cmd(["loadfile", snap[0]["mp3"], "replace"])
                            self.mpv_cmd(["set_property", "pause", False])
                            self.deiconify(); self.lift()
                        elif restart and idx > 0 and snap:
                            self.items = snap
                            self.mpv_cmd(["loadfile", snap[-1]["mp3"], "append-play"])

                        if idx + 1 < len(chunks):
                            if uncached > 0:
                                self.btn_read.configure(text=f"⏳ {min(done, uncached)}/{uncached}...")
                        else:
                            self.syncing = False
                            self.btn_read.configure(text="📋 Paste & Read")
                            if snap:
                                self.map_offsets(snap)
                                self.items = snap
                                if not restart:
                                    res_pl = self.mpv_cmd(["get_property", "playlist"])
                                    live = [e.get("filename", "") for e in (res_pl.get("data") or [])] if res_pl else []
                                    tgt = [x["mp3"] for x in snap]
                                    cmn = 0
                                    while cmn < len(live) and cmn < len(tgt) and live[cmn] == tgt[cmn]: cmn += 1
                                    for r_i in range(len(live) - 1, cmn - 1, -1): self.mpv_cmd(["playlist-remove", r_i])
                                    for ext in tgt[cmn:]: self.mpv_cmd(["loadfile", ext, "append-play"])
                    self.after(0, step)
        finally:
            self.after(0, lambda: self.btn_read.configure(text="📋 Paste & Read") if tok == self.token else None)

    def _set_font(self, sz):
        self.font_size = max(10, min(26, sz))
        self.textbox.configure(font=("Segoe UI", self.font_size))
        tb = self.textbox._textbox
        tb.tag_config("md_b", font=("Segoe UI", self.font_size, "bold"))
        tb.tag_config("md_i", font=("Segoe UI", self.font_size, "italic"))
        tb.tag_config("md_h", font=("Segoe UI", self.font_size + 3, "bold"))
        tb.tag_config("md_c", font=("Consolas", self.font_size - 1))
        tb.tag_config("md_tbl", font=("Consolas", self.font_size - 1))
        return "break"

    def on_mouse_zoom(self, ev):
        return self._set_font(self.font_size + (1 if ev.delta > 0 else -1))

    def jump_to(self, idx, seek_sec=0.0):
        if not (0 <= idx < len(self.items)): return
        self.nav_lock_until = time.time() + 0.35
        self.finished, self.paused, self.active_key, self.p_idx, self.t_pos, self.pct, self.idle = False, False, None, idx, seek_sec, 0.0, False
        self.mpv_cmd(["playlist-play-index", idx])
        if seek_sec > 0:
            self.after(130, lambda: (self.mpv_cmd(["seek", seek_sec, "absolute"]), self.mpv_cmd(["set_property", "pause", False])))
        else:
            self.mpv_cmd(["set_property", "pause", False])
        self.btn_play.configure(text="⏸ Pause")

    def clear_box(self):
        self.token += 1; self.syncing = False; self.stop_play()
        self.prog_edit = True; self.textbox.delete("1.0", "end"); self.prog_edit = False
        self.items = []; self.lbl_pos.configure(text=""); self.btn_read.configure(text="📋 Paste & Read"); self.btn_play.configure(text="▶ Play")

    def prev_block(self):
        if not self.items: return
        if self.t_pos > 1.5 or self.p_idx == 0: self.jump_to(self.p_idx, 0.0)
        else: self.jump_to(self.p_idx - 1, 0.0)

    def next_block(self):
        if self.items and self.p_idx + 1 < len(self.items):
            self.jump_to(self.p_idx + 1, 0.0)

    def toggle_play(self):
        if not self.items:
            if (t := self.get_text()): self.sync_text(t, restart=True)
            return
        if self.finished:
            self.textbox._textbox.tag_remove("hl", "1.0", "end")
            self.jump_to(0, 0.0); return
        self.paused = not self.paused
        self.mpv_cmd(["set_property", "pause", self.paused])
        self.btn_play.configure(text="▶ Resume" if self.paused else "⏸ Pause")

    def stop_play(self):
        self.paused, self.finished, self.active_key, self.p_idx = True, False, None, 0
        self.mpv_cmd(["set_property", "pause", True])
        if self.items:
            self.mpv_cmd(["playlist-play-index", 0])
            self.after(60, lambda: (self.mpv_cmd(["seek", 0, "absolute"]), self.mpv_cmd(["set_property", "pause", True])))
        self.slider.set(0); self.textbox._textbox.tag_remove("hl", "1.0", "end"); self.btn_play.configure(text="▶ Start")

    def cycle_speed(self):
        self.spd_i = (self.spd_i + 1) % len(self.speeds)
        self.mpv_cmd(["set_property", "speed", self.speeds[self.spd_i]])
        self.btn_spd.configure(text=f"{self.speeds[self.spd_i]}x")

    def on_voice_changed(self, choice):
        vid = self.voice_map.get(choice)
        if vid and vid != self.voice:
            self.voice = vid
            if (t := self.get_text()): self.sync_text(t, restart=True)

    def on_seek(self, val):
        if not self.items: return
        idx = min(int((val / 100.0) * len(self.items)), len(self.items) - 1)
        self.jump_to(idx, 0.0)

    def on_ctrl_click(self, ev):
        if not self.items: return "break"
        tb = self.textbox._textbox
        idx_str = tb.index(f"@{ev.x},{ev.y}") if ev else tb.index("insert")
        off = tb.count("1.0", idx_str, "chars")[0]
        for pi, it in enumerate(self.items):
            for c in it["cues"]:
                if c["s"] <= off <= c["e"] + 2:
                    self.jump_to(pi, c["start"])
                    return "break"
        return "break"

    def on_quit(self):
        self.running = False
        self.media.close()
        keyboard.unhook_all()
        if self.mpv.poll() is None: self.mpv.terminate()
        self.destroy()

if __name__ == "__main__":
    app = VoxLiteWin()
    app.mainloop()
