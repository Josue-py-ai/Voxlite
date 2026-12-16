import time
from mpris_service import MPRISService
import unicodedata
from md_processor import MarkdownStyler
import os, subprocess
import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, Gdk, GLib, Pango

from tts_backend import VOICES, split_chunks, MpvController, PrioritySynthesizer
from text_sync import parse_vtt_cues, LiveTextAnchorManager

class VoxLiteWindow(Gtk.Window):
    def __init__(self):
        super().__init__(title="VoxLite")
        self.set_default_size(680, 350)
        self.set_keep_above(True)
        self.connect("destroy", self.on_quit)

        self.speeds = [1.0, 1.2, 1.5, 1.8]
        self.spd_i = 1
        self.font_size = 13
        self.nav_lock_until = 0.0
        self.voice = VOICES[0][1]
        self.paused, self.finished = True, False
        self.slots, self.p_idx, self.pct, self.t_pos = [], 0, 0.0, 0.0
        self.active_key, self.prog_edit, self.deb_id = None, False, None
        self.queued_in_mpv = 0

        self.mpv = MpvController(speed=self.speeds[self.spd_i], on_event=self.on_mpv_event)
        self.synth = PrioritySynthesizer()

        vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_top=10, margin_bottom=10, margin_start=14, margin_end=14)
        self.add(vbox)

        self.scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1)
        self.scale.set_draw_value(False)
        self.scale.set_can_focus(False)
        self.scale.connect("change-value", self.on_seek)
        vbox.pack_start(self.scale, False, False, 0)

        hbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6, halign=Gtk.Align.CENTER)
        vbox.pack_start(hbox, False, False, 0)

        btns = [
            ("btn_read", "📋 Paste & Read", 120, "Read selection/clipboard", lambda _: self.load_clipboard()),
            ("btn_clr", "🧹 Clear", 70, "Clear text box", self.clear_box),
            ("btn_prev", "⏮", 42, "Previous block / Restart", self.prev_block),
            ("btn_play", "▶ Play", 100, "Play / Pause / Repeat", self.toggle_play),
            ("btn_next", "⏭", 42, "Next block", self.next_block),
            ("btn_spd", f"{self.speeds[self.spd_i]}x", 50, "Speed", self.cycle_speed),
            ("btn_txt", "📄 Text", 66, "Toggle text panel", self.toggle_panel),
            ("btn_stop", "⏹", 40, "Stop", self.stop_play),
        ]
        for attr, lbl, w, tip, cb in btns:
            b = Gtk.Button(label=lbl)
            b.set_size_request(w, 40)
            b.set_tooltip_text(tip)
            b.connect("clicked", cb)
            hbox.pack_start(b, False, False, 0)
            setattr(self, attr, b)

        self.cmb_voice = Gtk.ComboBoxText(can_focus=False)
        for lbl, vid in VOICES:
            self.cmb_voice.append(vid, lbl)
        self.cmb_voice.set_active(0)
        self.cmb_voice.connect("changed", self.on_voice_changed)
        hbox.pack_start(self.cmb_voice, False, False, 0)
        self.lbl_pos = Gtk.Label(label="")
        hbox.pack_start(self.lbl_pos, False, False, 4)

        self.scroll = Gtk.ScrolledWindow(vexpand=True)
        self.scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        vbox.pack_start(self.scroll, True, True, 0)

        self.tv = Gtk.TextView(editable=True, cursor_visible=True, wrap_mode=Gtk.WrapMode.WORD_CHAR, left_margin=12, right_margin=12, top_margin=10, bottom_margin=10)
        self.tv.override_font(Pango.FontDescription(f"Sans {self.font_size}"))
        self.tv.set_direction(Gtk.TextDirection.NONE)
        self.tv.add_events(Gdk.EventMask.SCROLL_MASK | Gdk.EventMask.SMOOTH_SCROLL_MASK)
        self.tv.connect("scroll-event", self.on_tv_scroll)
        self.tv.connect("key-press-event", self.on_win_key_press)
        self.connect("key-press-event", self.on_win_key_press)
        self.scroll.add(self.tv)

        # Captura Ctrl + Clique esquerdo (ao soltar o botão) e Ctrl + Enter usando a posição real do cursor
        self.tv.connect("button-release-event", self.on_tv_click_release)
        self.tv.connect("key-press-event", self.on_tv_key_press)

        self.buf = self.tv.get_buffer()
        self.buf.connect("changed", self.on_buf_changed)
        self.hl = self.buf.create_tag("hl", background="#f9e2af", foreground="#1e1e2e", weight=Pango.Weight.BOLD)
        self.anchors = LiveTextAnchorManager(self.buf)
        self.md_styler = MarkdownStyler(self.buf)

        self.mpris = MPRISService({
            "play_pause": lambda: self.toggle_play(None),
            "play": self._mpris_play,
            "pause": self._mpris_pause,
            "stop": lambda: self.stop_play(None),
            "next": lambda: self.next_block(None),
            "prev": lambda: self.prev_block(None),
            "raise": self.present,
            "quit": lambda: self.on_quit(None),
            "get_status": self._mpris_status,
            "get_rate": lambda: self.speeds[self.spd_i],
            "get_meta": self._mpris_meta,
        })
        GLib.timeout_add(60, self.render_loop)

    def on_mpv_event(self, msg):
        if time.time() < self.nav_lock_until:
            return
        ev = msg.get("event")
        if ev == "property-change":
            n, d = msg.get("name"), msg.get("data")
            if n == "playlist-pos" and isinstance(d, int) and d >= 0:
                self.p_idx = d
            elif n == "percent-pos" and d is not None:
                self.pct = float(d)
            elif n == "time-pos" and d is not None:
                self.t_pos = float(d)
            elif n == "idle-active" and d is True:
                GLib.idle_add(self.on_playback_idle)

    def on_playback_idle(self):
        tot = len(self.slots)
        if tot > 0 and self.queued_in_mpv >= tot and not self.paused and not self.finished:
            self.finished, self.paused = True, True
            self.scale.set_value(100)
            self.btn_play.set_label("🔁 Repeat")
        return False

    def render_loop(self):
        tot = len(self.slots)
        if not tot or not (0 <= self.p_idx < tot):
            return True
        self.scale.set_value(((self.p_idx + self.pct / 100.0) / tot) * 100.0)
        self.lbl_pos.set_text(f"{self.p_idx + 1}/{tot}")
        self.mpris.notify_state_changed()
        if not self.finished:
            res = self.anchors.get_highlight_iters(self.p_idx, self.t_pos)
            if res:
                si, ei, ci = res
                if (self.p_idx, ci) != self.active_key:
                    self.active_key = (self.p_idx, ci)
                    self.buf.remove_tag(self.hl, self.buf.get_start_iter(), self.buf.get_end_iter())
                    self.buf.apply_tag(self.hl, si, ei)
                    self.tv.scroll_to_iter(si, 0.15, True, 0.0, 0.35)
        return True

    def get_text(self):
        return unicodedata.normalize("NFC", self.buf.get_text(self.buf.get_start_iter(), self.buf.get_end_iter(), True)).strip()

    def on_buf_changed(self, _):
        if self.prog_edit:
            return
        if self.deb_id:
            GLib.source_remove(self.deb_id)
        self.deb_id = GLib.timeout_add(450, lambda: (setattr(self, "deb_id", None), self.sync_text(self.get_text(), restart=False), False)[2])

    def load_clipboard(self, txt=None):
        if not txt:
            for cmd in (["wl-paste", "--primary"], ["wl-paste"]):
                try:
                    if (out := subprocess.check_output(cmd, stderr=subprocess.DEVNULL, timeout=0.5).decode("utf-8", errors="replace").strip()):
                        txt = out
                        break
                except Exception:
                    pass
        if txt:
            clean = unicodedata.normalize("NFC", txt.strip())
            self.prog_edit = True
            self.buf.set_text(clean)
            self.prog_edit = False
            self.sync_text(clean, restart=True)

    def _feed_mpv_contiguous(self):
        while self.queued_in_mpv < len(self.slots) and self.slots[self.queued_in_mpv]["ready"]:
            mp3 = self.slots[self.queued_in_mpv]["mp3"]
            if self.queued_in_mpv == 0:
                self.mpv.send(["loadfile", mp3, "replace"])
                self.mpv.send(["set_property", "pause", self.paused])
                self.present()
            else:
                self.mpv.send(["loadfile", mp3, "append-play"])
                if self.finished:
                    self.finished, self.paused = False, False
                    self.mpv.send(["playlist-play-index", self.queued_in_mpv])
                    self.mpv.send(["set_property", "pause", False])
                    self.btn_play.set_label("⏸ Pause")
            self.queued_in_mpv += 1

    def sync_text(self, text, restart=False):
        chunks = split_chunks(text)
        if not chunks:
            return
        cur_h = self.slots[self.p_idx]["hash"] if (not restart and 0 <= self.p_idx < len(self.slots)) else None

        new_slots = []
        for c in chunks:
            h, mp3, vtt = self.synth.paths_for(c, self.voice)
            ready = self.synth.is_ready(c, self.voice)
            cues = parse_vtt_cues(vtt, c) if ready else []
            new_slots.append({"hash": h, "raw": c, "mp3": mp3, "vtt": vtt, "cues": cues, "ready": ready})

        self.slots = new_slots
        self.md_styler.apply()
        self.anchors.anchor_slots(self.slots)

        if restart:
            self.p_idx, self.active_key, self.finished, self.paused, self.queued_in_mpv = 0, None, False, False, 0
            self.scale.set_value(0)
            self.mpv.send(["stop"])
            self.btn_play.set_label("⏸ Pause")
            self._feed_mpv_contiguous()
        else:
            if cur_h:
                self.p_idx = next((i for i, s in enumerate(self.slots) if s["hash"] == cur_h), min(self.p_idx, len(self.slots) - 1))
            # Reconcilia cauda do mpv a partir de p_idx + 1 sem interromper o áudio atual
            res_cnt = self.mpv.send(["get_property", "playlist-count"])
            cnt = res_cnt.get("data") if res_cnt and isinstance(res_cnt.get("data"), int) else self.queued_in_mpv
            for rem_i in range(cnt - 1, self.p_idx, -1):
                self.mpv.send(["playlist-remove", rem_i])
            self.queued_in_mpv = min(self.queued_in_mpv, self.p_idx + 1)
            self._feed_mpv_contiguous()

        pending = sum(1 for s in self.slots if not s["ready"])
        if pending > 0:
            self.btn_read.set_label(f"⏳ 0/{pending}...")

        def on_item(tok, idx, h, mp3, vtt, ok, done, tot):
            def ui_cb():
                if tok != self.synth.token:
                    return
                if ok and idx < len(self.slots):
                    self.slots[idx]["cues"] = parse_vtt_cues(vtt, self.slots[idx]["raw"])
                    self.slots[idx]["ready"] = True
                    self.anchors.anchor_slots(self.slots)
                    self._feed_mpv_contiguous()
                self.btn_read.set_label(f"⏳ {done}/{tot}..." if done < tot else "📋 Paste & Read")
            GLib.idle_add(ui_cb)

        def on_done(tok):
            GLib.idle_add(lambda: self.btn_read.set_label("📋 Paste & Read") if tok == self.synth.token else None)

        self.synth.run_batch(chunks, self.voice, self.p_idx, on_item, on_done)

    def clear_box(self, _):
        self.synth.token += 1
        self.stop_play(None)
        self.prog_edit = True
        self.buf.set_text("")
        self.prog_edit = False
        self.anchors.clear_all()
        self.slots, self.queued_in_mpv = [], 0
        self.btn_read.set_label("📋 Paste & Read")
        self.btn_play.set_label("▶ Play")
        self.tv.grab_focus()

    def jump_to(self, slot_idx, seek_sec=0.0):
        if not (0 <= slot_idx < len(self.slots)):
            return
        slot = self.slots[slot_idx]
        if not slot["ready"]:
            return
        self.nav_lock_until = time.time() + 0.35
        self.finished, self.paused, self.active_key, self.p_idx, self.t_pos, self.pct = False, False, None, slot_idx, seek_sec, 0.0
        self.mpv.send(["loadfile", slot["mp3"], "replace"])
        self.queued_in_mpv = slot_idx + 1
        while self.queued_in_mpv < len(self.slots) and self.slots[self.queued_in_mpv]["ready"]:
            self.mpv.send(["loadfile", self.slots[self.queued_in_mpv]["mp3"], "append-play"])
            self.queued_in_mpv += 1
        if seek_sec > 0:
            GLib.timeout_add(130, lambda: (self.mpv.send(["seek", seek_sec, "absolute"]), self.mpv.send(["set_property", "pause", False]), False)[2])
        else:
            self.mpv.send(["set_property", "pause", False])
        self.btn_play.set_label("⏸ Pause")

    def prev_block(self, _):
        if not self.slots:
            return
        if self.t_pos > 1.5 or self.p_idx == 0:
            self.jump_to(self.p_idx, 0.0)
        else:
            self.jump_to(self.p_idx - 1, 0.0)

    def next_block(self, _):
        if self.slots and self.p_idx + 1 < len(self.slots):
            self.jump_to(self.p_idx + 1, 0.0)

    def toggle_play(self, _):
        if not self.slots:
            if (t := self.get_text()):
                self.sync_text(t, restart=True)
            return
        if self.finished:
            self.active_key = None
            self.buf.remove_tag(self.hl, self.buf.get_start_iter(), self.buf.get_end_iter())
            self.jump_to(0, 0.0)
            return
        self.paused = not self.paused
        self.mpv.send(["set_property", "pause", self.paused])
        self.btn_play.set_label("▶ Resume" if self.paused else "⏸ Pause")

    def stop_play(self, _):
        self.paused, self.finished, self.active_key, self.p_idx = True, False, None, 0
        self.mpv.send(["set_property", "pause", True])
        if self.queued_in_mpv > 0:
            self.mpv.send(["playlist-play-index", 0])
            GLib.timeout_add(60, lambda: (self.mpv.send(["seek", 0, "absolute"]), self.mpv.send(["set_property", "pause", True]), False)[2])
        self.scale.set_value(0)
        self.buf.remove_tag(self.hl, self.buf.get_start_iter(), self.buf.get_end_iter())
        self.btn_play.set_label("▶ Start")

    def cycle_speed(self, _):
        self.spd_i = (self.spd_i + 1) % len(self.speeds)
        self.mpv.send(["set_property", "speed", self.speeds[self.spd_i]])
        self.btn_spd.set_label(f"{self.speeds[self.spd_i]}x")

    def on_voice_changed(self, combo):
        vid = combo.get_active_id()
        if vid and vid != self.voice:
            self.voice = vid
            if (t := self.get_text()):
                self.sync_text(t, restart=True)

    def toggle_panel(self, _):
        vis = not self.scroll.get_visible()
        self.scroll.set_visible(vis)
        self.resize(680, 350 if vis else 115)

    def on_seek(self, _, __, val):
        if not self.slots:
            return
        idx = min(int((val / 100.0) * len(self.slots)), len(self.slots) - 1)
        self.jump_to(idx, 0.0)

    def _jump_to_iter(self, it):
        if self.deb_id:
            GLib.source_remove(self.deb_id)
            self.deb_id = None
            self.sync_text(self.get_text(), restart=False)
        hit = self.anchors.find_target_at_iter(it)
        if hit:
            self.jump_to(hit[0], hit[1])
            return True
        return False

    def on_tv_click_release(self, widget, event):
        if event.button != 1:
            return False
        keymap = Gdk.Keymap.get_default()
        mod_state = keymap.get_modifier_state() if keymap else 0
        if mod_state & Gdk.ModifierType.CONTROL_MASK:
            bx, by = self.tv.window_to_buffer_coords(Gtk.TextWindowType.WIDGET, int(event.x), int(event.y))
            res = self.tv.get_iter_at_location(bx, by)
            it = res[1] if isinstance(res, tuple) else res
            self.buf.place_cursor(it)
            return self._jump_to_iter(it)
        return False

    def on_tv_key_press(self, widget, event):
        if event.keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter) and (event.state & Gdk.ModifierType.CONTROL_MASK):
            it = self.buf.get_iter_at_mark(self.buf.get_insert())
            return self._jump_to_iter(it)
        return False

    def _set_font_size(self, new_size):
        self.font_size = max(10, min(26, new_size))
        self.tv.override_font(Pango.FontDescription(f"Sans {self.font_size}"))

    def _ctrl_pressed(self):
        km = Gdk.Keymap.get_default()
        return bool(km and (km.get_modifier_state() & Gdk.ModifierType.CONTROL_MASK))

    def on_tv_scroll(self, widget, event):
        if not self._ctrl_pressed():
            return False  # Keeps normal smooth scrolling untouched
        ok_d, _, dy = event.get_scroll_deltas()
        if ok_d and dy != 0:
            delta = -1 if dy > 0 else 1
        elif event.direction == Gdk.ScrollDirection.DOWN:
            delta = -1
        elif event.direction == Gdk.ScrollDirection.UP:
            delta = 1
        else:
            return False
        self._set_font_size(self.font_size + delta)
        return True

    def on_win_key_press(self, widget, event):
        km = Gdk.Keymap.get_default()
        mod = km.get_modifier_state() if km else 0
        if mod & Gdk.ModifierType.MOD1_MASK:
            if event.keyval == Gdk.KEY_Left:
                self.prev_block(None)
                return True
            if event.keyval == Gdk.KEY_Right:
                self.next_block(None)
                return True
        if event.keyval == Gdk.KEY_Escape:
            self.toggle_play(None)
            return True
        if self._ctrl_pressed():
            if event.keyval in (Gdk.KEY_plus, Gdk.KEY_equal, Gdk.KEY_KP_Add):
                self._set_font_size(self.font_size + 1)
                return True
            if event.keyval in (Gdk.KEY_minus, Gdk.KEY_underscore, Gdk.KEY_KP_Subtract):
                self._set_font_size(self.font_size - 1)
                return True
            if event.keyval in (Gdk.KEY_0, Gdk.KEY_KP_0):
                self._set_font_size(13)
                return True
        return False

    def _mpris_status(self):
        if not self.slots or self.finished: return "Stopped"
        return "Paused" if self.paused else "Playing"

    def _mpris_meta(self):
        if 0 <= self.p_idx < len(self.slots):
            snippet = self.slots[self.p_idx]["raw"][:60].replace("\n", " ").strip()
            return f"Block {self.p_idx + 1}/{len(self.slots)}: {snippet}", f"VoxLite ({self.voice})"
        return "VoxLite", "Neural TTS Reader"

    def _mpris_play(self):
        if self.paused: self.toggle_play(None)

    def _mpris_pause(self):
        if not self.paused: self.toggle_play(None)

    def on_quit(self, *_):
        self.mpris.close()
        self.mpv.close()
        Gtk.main_quit()
