import os, re
import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk

def to_sec(t):
    p = t.replace(",", ".").split(":")
    return float(p[-1]) + int(p[-2]) * 60 + (int(p[-3]) * 3600 if len(p) == 3 else 0)

def parse_vtt_cues(vtt_path, fallback_text=""):
    if not os.path.exists(vtt_path):
        return [{"start": 0.0, "end": 9999.0, "text": fallback_text}] if fallback_text else []
    txt = open(vtt_path, encoding="utf-8").read()
    hits = re.findall(r"(\d+:\d+[\d:.]+)\s*-->\s*(\d+:\d+[\d:.]+)\s*\n([^\n]+)", txt)
    cues = []
    for s, e, w in hits:
        words = w.strip().split()
        if not words:
            continue
        t0, t1 = to_sec(s), to_sec(e)
        dur = max(0.05, t1 - t0)
        for i in range(0, len(words), 4):
            cues.append({
                "start": t0 + (i / len(words)) * dur,
                "end": t0 + (min(len(words), i + 4) / len(words)) * dur,
                "text": " ".join(words[i:i+4]),
            })
    return cues or ([{"start": 0.0, "end": 9999.0, "text": fallback_text}] if fallback_text else [])

class LiveTextAnchorManager:
    def __init__(self, text_buffer):
        self.buf = text_buffer
        self.marks = []
        self.slot_cues = {}  # slot_idx -> list of {"start", "end", "m_start", "m_end"}

    def clear_all(self):
        for m in self.marks:
            if not m.get_deleted():
                self.buf.delete_mark(m)
        self.marks.clear()
        self.slot_cues.clear()

    def anchor_slots(self, slots):
        """Ancora cada slot e suas fatias VTT usando Gtk.TextMark vivas no buffer."""
        self.clear_all()
        full_text = self.buf.get_text(self.buf.get_start_iter(), self.buf.get_end_iter(), True)
        cursor = 0

        for s_idx, sl in enumerate(slots):
            raw = sl["raw"]
            anchor = raw[:24].strip()
            found = full_text.find(anchor, cursor) if anchor else cursor
            if found == -1:
                found = cursor
            sl_start = found
            sl_end = min(len(full_text), sl_start + len(raw))
            cursor = sl_end

            cues = sl.get("cues") or [{"start": 0.0, "end": 9999.0, "text": raw}]
            span = max(1, sl_end - sl_start)
            weights = [max(1, len(c["text"])) for c in cues]
            tot_w = sum(weights)
            acc_w = 0

            anchored_list = []
            for c, w in zip(cues, weights):
                off_s = sl_start + int((acc_w / tot_w) * span)
                acc_w += w
                off_e = max(off_s + 1, sl_start + int((acc_w / tot_w) * span))
                off_e = min(len(full_text), off_e)

                it_s = self.buf.get_iter_at_offset(off_s)
                it_e = self.buf.get_iter_at_offset(off_e)
                m_s = self.buf.create_mark(None, it_s, True)   # left-gravity
                m_e = self.buf.create_mark(None, it_e, False)  # right-gravity
                self.marks.extend((m_s, m_e))
                anchored_list.append({
                    "start": c["start"],
                    "end": c["end"],
                    "m_start": m_s,
                    "m_end": m_e
                })
            self.slot_cues[s_idx] = anchored_list

    def get_highlight_iters(self, slot_idx, time_pos):
        """Retorna (iter_start, iter_end, cue_idx) vivos para o tempo atual de reprodução."""
        c_list = self.slot_cues.get(slot_idx)
        if not c_list:
            return None
        for ci, c in enumerate(c_list):
            if c["start"] - 0.08 <= time_pos <= c["end"] + 0.15:
                if c["m_start"].get_deleted() or c["m_end"].get_deleted():
                    return None
                return (
                    self.buf.get_iter_at_mark(c["m_start"]),
                    self.buf.get_iter_at_mark(c["m_end"]),
                    ci
                )
        return None

    def find_target_at_iter(self, target_iter):
        """Dado um Gtk.TextIter (duplo clique), retorna (slot_idx, start_sec) exatos."""
        off = target_iter.get_offset()
        for s_idx, c_list in self.slot_cues.items():
            for c in c_list:
                if c["m_start"].get_deleted() or c["m_end"].get_deleted():
                    continue
                s_off = self.buf.get_iter_at_mark(c["m_start"]).get_offset()
                e_off = self.buf.get_iter_at_mark(c["m_end"]).get_offset()
                if s_off <= off <= e_off + 1:
                    return s_idx, c["start"]
        return None
