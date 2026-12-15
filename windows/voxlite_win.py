#!/usr/bin/env python3
import os, sys, json, time, shutil, tempfile, threading, subprocess
from concurrent.futures import ThreadPoolExecutor
import customtkinter as ctk
import pyperclip
import keyboard

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from core.engine import TTSEngine, VOICES, split_chunks

CACHE_DIR = os.path.join(tempfile.gettempdir(), "voxlite_cache")
PIPE_NAME = r"\\.\pipe\voxlite_mpv"
MPV_BIN = shutil.which("mpv") or "mpv.exe"

ctk.set_appearance_mode("System")
ctk.set_default_color_theme("blue")

class VoxLiteWin(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("VoxLite — Neural TTS Reader")
        self.geometry("680x380")
        self.attributes("-topmost", True)
        self.protocol("WM_DELETE_WINDOW", self.on_quit)

        self.engine = TTSEngine(CACHE_DIR)
        self.voice_map = dict(VOICES)
        self.voice = VOICES[0][1]
        self.speeds = [1.0, 1.2, 1.5, 1.8]
        self.spd_i = 1
        self.paused, self.finished, self.running = True, False, True
        self.token, self.items, self.active_key = 0, [], None
        self.p_idx, self.pct, self.t_pos, self.idle, self.syncing = 0, 0.0, 0.0, True, False
        self.prog_edit, self.deb_id = False, None

        self.mpv = subprocess.Popen(
            [MPV_BIN, "--no-video", "--idle=yes", "--keep-open=yes",
             f"--speed={self.speeds[self.spd_i]}", f"--input-ipc-server={PIPE_NAME}"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
        )

        self.slider = ctk.CTkSlider(self, from_=0, to=100, command=self.on_seek)
        self.slider.set(0)
        self.slider.pack(fill="x", padx=14, pady=(12, 6))

        bar = ctk.CTkFrame(self, fg_color="transparent")
        bar.pack(pady=4)

        self.btn_read = ctk.CTkButton(bar, text="📋 Paste & Read", width=120, command=self.load_clipboard)
        self.btn_read.pack(side="left", padx=3)
        ctk.CTkButton(bar, text="🧹 Clear", width=70, command=self.clear_box).pack(side="left", padx=3)
        ctk.CTkButton(bar, text="⏮", width=40, command=self.prev_block).pack(side="left", padx=3)
        self.btn_play = ctk.CTkButton(bar, text="▶ Play", width=95, command=self.toggle_play)
        self.btn_play.pack(side="left", padx=3)
        ctk.CTkButton(bar, text="⏭", width=40, command=self.next_block).pack(side="left", padx=3)
        self.btn_spd = ctk.CTkButton(bar, text=f"{self.speeds[self.spd_i]}x", width=50, command=self.cycle_speed)
        self.btn_spd.pack(side="left", padx=3)
        self.cmb_voice = ctk.CTkOptionMenu(bar, values=[v[0] for v in VOICES], width=135, command=self.on_voice_changed)
        self.cmb_voice.pack(side="left", padx=3)
        ctk.CTkButton(bar, text="⏹", width=40, command=self.stop_play).pack(side="left", padx=3)

        self.textbox = ctk.CTkTextbox(self, font=("Segoe UI", 14), wrap="word")
        self.textbox.pack(fill="both", expand=True, padx=14, pady=(6, 12))
        self.textbox._textbox.tag_config("hl", background="#f9e2af", foreground="#1e1e2e")
        self.textbox.bind("<KeyRelease>", self.on_text_edited)
        self.textbox.bind("<<Paste>>", self.on_text_edited)
        self.textbox._textbox.bind("<Double-Button-1>", self.on_dbl_click)

        keyboard.add_hotkey("alt+g", self.trigger_global_hotkey)
        threading.Thread(target=self.mpv_observer, daemon=True).start()

    def mpv_cmd(self, cmd):
        try:
            with open(PIPE_NAME, "r+b", buffering=0) as f:
                f.write((json.dumps({"command": cmd}) + "\n").encode("utf-8"))
                line = f.readline().decode("utf-8", errors="replace")
                return json.loads(line) if line else None
        except Exception:
            return None

    def mpv_observer(self):
        for _ in range(40):
            if os.path.exists(PIPE_NAME): break
            time.sleep(0.05)
        try:
            with open(PIPE_NAME, "r+b", buffering=0) as f:
                for i, p in enumerate(["playlist-pos", "percent-pos", "time-pos", "core-idle"], 1):
                    f.write((json.dumps({"command": ["observe_property", i, p]}) + "\n").encode("utf-8"))
                while self.running:
                    line = f.readline().decode("utf-8", errors="replace")
                    if not line: break
                    msg = json.loads(line)
                    if msg.get("event") == "property-change":
                        n, d = msg.get("name"), msg.get("data")
                        if n == "playlist-pos" and isinstance(d, int): self.p_idx = d
                        elif n == "percent-pos" and d is not None: self.pct = float(d)
                        elif n == "time-pos" and d is not None: self.t_pos = float(d)
                        elif n == "core-idle" and isinstance(d, bool): self.idle = d
                        self.after(0, self.update_ui)
        except Exception:
            pass

    def update_ui(self):
        tot = len(self.items)
        if not tot: return
        if 0 <= self.p_idx < tot:
            self.slider.set(((self.p_idx + self.pct / 100.0) / tot) * 100.0)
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
        return self.textbox.get("1.0", "end-1c").strip()

    def trigger_global_hotkey(self):
        keyboard.send("ctrl+c")
        time.sleep(0.12)
        self.after(0, self.load_clipboard)

    def load_clipboard(self):
        txt = pyperclip.paste().strip()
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
                    c["s"], c["e"], pos = idx_map[found], idx_map[end_norm] + 1, found + len(target)

    def sync_text(self, text, restart=False):
        chunks = split_chunks(text)
        if not chunks: return
        self.token += 1
        tok, self.syncing = self.token, True
        prev_items = list(self.items)
        cur_h = prev_items[self.p_idx]["hash"] if (not restart and 0 <= self.p_idx < len(prev_items)) else None
        cur_t = self.t_pos
        uncached = sum(1 for c in chunks if not self.engine.is_cached(c, self.voice))

        if restart:
            self.items, self.active_key, self.finished, self.paused, self.p_idx = [], None, False, False, 0
            self.slider.set(0)
            self.mpv_cmd(["stop"])
            self.btn_play.configure(text="⏸ Pause")

        if uncached > 0:
            self.btn_read.configure(text=f"⏳ 0/{uncached}...")
        threading.Thread(target=self._worker, args=(chunks, tok, restart, cur_h, cur_t, uncached), daemon=True).start()

    def _worker(self, chunks, tok, restart, cur_h, cur_t, uncached):
        built, nd = [], 0
        was_cached = [self.engine.is_cached(c, self.voice) for c in chunks]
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
                                old_hashes = [x["hash"] for x in prev_items]
                                new_hashes = [x["hash"] for x in snap]
                                if old_hashes and len(new_hashes) >= len(old_hashes) and new_hashes[:len(old_hashes)] == old_hashes:
                                    for extra in snap[len(old_hashes):]:
                                        self.mpv_cmd(["loadfile", extra["mp3"], "append-play"])
                                else:
                                    t_idx = next((k for k, x in enumerate(snap) if x["hash"] == cur_h), 0)
                                    if cur_h and t_idx == self.p_idx:
                                        for rem_i in range(len(prev_items) - 1, t_idx, -1):
                                            self.mpv_cmd(["playlist-remove", rem_i])
                                        for extra in snap[t_idx + 1:]:
                                            self.mpv_cmd(["loadfile", extra["mp3"], "append-play"])
                                    else:
                                        m3u = os.path.join(CACHE_DIR, "queue.m3u")
                                        open(m3u, "w", encoding="utf-8").write("\n".join(x["mp3"] for x in snap) + "\n")
                                        self.mpv_cmd(["set_property", "playlist-start", t_idx])
                                        self.mpv_cmd(["loadlist", m3u, "replace"])
                self.after(0, step)

    def clear_box(self):
        self.token += 1; self.syncing = False; self.stop_play()
        self.prog_edit = True; self.textbox.delete("1.0", "end"); self.prog_edit = False
        self.items = []; self.btn_read.configure(text="📋 Paste & Read"); self.btn_play.configure(text="▶ Play")

    def prev_block(self):
        if not self.items: return
        self.finished = False
        if self.t_pos > 1.5 or self.p_idx == 0: self.mpv_cmd(["seek", 0, "absolute"])
        else: self.mpv_cmd(["playlist-play-index", self.p_idx - 1])
        if self.paused: self.paused = False; self.mpv_cmd(["set_property", "pause", False]); self.btn_play.configure(text="⏸ Pause")

    def next_block(self):
        if self.items and self.p_idx + 1 < len(self.items):
            self.finished = False
            self.mpv_cmd(["playlist-play-index", self.p_idx + 1])
            if self.paused: self.paused = False; self.mpv_cmd(["set_property", "pause", False]); self.btn_play.configure(text="⏸ Pause")

    def toggle_play(self):
        if not self.items:
            if (t := self.get_text()): self.sync_text(t, restart=True)
            return
        if self.finished:
            self.finished, self.paused, self.active_key = False, False, None
            self.textbox._textbox.tag_remove("hl", "1.0", "end")
            self.slider.set(0)
            self.mpv_cmd(["playlist-play-index", 0])
            self.after(70, lambda: (self.mpv_cmd(["seek", 0, "absolute"]), self.mpv_cmd(["set_property", "pause", False])))
            self.btn_play.configure(text="⏸ Pause"); return
        self.paused = not self.paused
        self.mpv_cmd(["set_property", "pause", self.paused])
        self.btn_play.configure(text="▶ Resume" if self.paused else "⏸ Pause")

    def stop_play(self):
        self.paused, self.finished, self.active_key = True, False, None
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
        self.finished = False
        idx = min(int((val / 100.0) * len(self.items)), len(self.items) - 1)
        lpct = ((val / 100.0) * len(self.items) - idx) * 100.0
        self.mpv_cmd(["playlist-play-index", idx])
        self.after(70, lambda: self.mpv_cmd(["set_property", "percent-pos", lpct]))

    def on_dbl_click(self, ev):
        if not self.items: return
        idx_str = self.textbox._textbox.index(f"@{ev.x},{ev.y}")
        off = self.textbox._textbox.count("1.0", idx_str, "chars")
        for pi, it in enumerate(self.items):
            for c in it["cues"]:
                if c["s"] <= off <= c["e"] + 2:
                    self.finished, self.paused = False, False
                    self.mpv_cmd(["playlist-play-index", pi])
                    self.after(70, lambda t=c["start"]: self.mpv_cmd(["seek", t, "absolute"]))
                    self.mpv_cmd(["set_property", "pause", False]); self.btn_play.configure(text="⏸ Pause")
                    return "break"

    def on_quit(self):
        self.running = False
        keyboard.unhook_all()
        if self.mpv.poll() is None: self.mpv.terminate()
        self.destroy()

if __name__ == "__main__":
    app = VoxLiteWin()
    app.mainloop()
