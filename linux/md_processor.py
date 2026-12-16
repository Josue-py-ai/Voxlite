import re
import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Pango", "1.0")
from gi.repository import Pango

def _linearize_tables(text):
    lines = text.splitlines()
    out, buf, sep = list(), list(), "|"

    def flush():
        if not buf:
            return
        rows = list()
        for ln in buf:
            raw_cells = ln.strip().strip("|").split("|") if sep == "|" else ln.split("\t")
            cells = [c.strip() for c in raw_cells]
            if sep == "|" and all(re.fullmatch(r"[:\-\s]+", c or "-") for c in cells):
                continue
            if any(cells):
                rows.append(cells)
        buf.clear()
        if len(rows) < 2:
            out.extend(" ".join(r) for r in rows)
            return
        headers = rows[0]
        for r in rows[1:]:
            pairs = list()
            for i, v in enumerate(r):
                if v:
                    h = headers[i] if i < len(headers) and headers[i] else f"Column {i+1}"
                    pairs.append(f"{h}: {v}")
            if pairs:
                out.append(". ".join(pairs) + ".")

    for ln in lines:
        s = ln.strip()
        if s.startswith("|") and "|" in s[1:]:
            if buf and sep != "|": flush()
            sep = "|"; buf.append(ln)
        elif "\t" in ln and len(ln.split("\t")) >= 2:
            if buf and sep != "\t": flush()
            sep = "\t"; buf.append(ln)
        else:
            flush()
            out.append(ln)
    flush()
    return "\n".join(out)

def prepare_speech_text(text):
    txt = _linearize_tables(text)
    txt = re.sub(r"```.*?```", " code block. ", txt, flags=re.DOTALL)
    txt = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", txt)
    txt = re.sub(r"https?://\S+", "link", txt)
    lines = list()
    for ln in txt.splitlines():
        clean = re.sub(r"^[\s>*\-•▪#+]+", "", ln).strip()
        clean = re.sub(r"[*_`~|]+", " ", clean)
        clean = re.sub(r"[-=]{3,}", " ", clean)
        clean = re.sub(r"\s+", " ", clean).strip()
        if clean:
            if clean[-1] not in ".!?:;":
                clean += "."
            lines.append(clean)
    return " ".join(lines).strip()

class MarkdownStyler:
    def __init__(self, buf):
        self.buf = buf
        self.t_bold = buf.create_tag("md_b", weight=Pango.Weight.BOLD)
        self.t_italic = buf.create_tag("md_i", style=Pango.Style.ITALIC)
        self.t_h = buf.create_tag("md_h", weight=Pango.Weight.BOLD, scale=1.2)
        self.t_code = buf.create_tag("md_c", family="Monospace", background="#313244", foreground="#cdd6f4")
        self.t_tbl = buf.create_tag("md_tbl", family="Monospace", scale=0.95)
        self.t_hide = buf.create_tag("md_hide", invisible=True)

    def apply(self):
        s_all, e_all = self.buf.get_start_iter(), self.buf.get_end_iter()
        for t in (self.t_bold, self.t_italic, self.t_h, self.t_code, self.t_tbl, self.t_hide):
            self.buf.remove_tag(t, s_all, e_all)
        txt = self.buf.get_text(s_all, e_all, True)
        for m in re.finditer(r"^(#{1,6}\s+)(.+)$", txt, flags=re.MULTILINE):
            self.buf.apply_tag(self.t_hide, self.buf.get_iter_at_offset(m.start(1)), self.buf.get_iter_at_offset(m.end(1)))
            self.buf.apply_tag(self.t_h, self.buf.get_iter_at_offset(m.start(2)), self.buf.get_iter_at_offset(m.end(2)))
        for m in re.finditer(r"(\*\*)(.+?)(\*\*)", txt):
            self.buf.apply_tag(self.t_hide, self.buf.get_iter_at_offset(m.start(1)), self.buf.get_iter_at_offset(m.end(1)))
            self.buf.apply_tag(self.t_bold, self.buf.get_iter_at_offset(m.start(2)), self.buf.get_iter_at_offset(m.end(2)))
            self.buf.apply_tag(self.t_hide, self.buf.get_iter_at_offset(m.start(3)), self.buf.get_iter_at_offset(m.end(3)))
        for m in re.finditer(r"(?<!\*)(\*)([^*]+?)(\*)(?!\*)", txt):
            self.buf.apply_tag(self.t_hide, self.buf.get_iter_at_offset(m.start(1)), self.buf.get_iter_at_offset(m.end(1)))
            self.buf.apply_tag(self.t_italic, self.buf.get_iter_at_offset(m.start(2)), self.buf.get_iter_at_offset(m.end(2)))
            self.buf.apply_tag(self.t_hide, self.buf.get_iter_at_offset(m.start(3)), self.buf.get_iter_at_offset(m.end(3)))
        for m in re.finditer(r"(`)([^`\n]+?)(`)", txt):
            self.buf.apply_tag(self.t_hide, self.buf.get_iter_at_offset(m.start(1)), self.buf.get_iter_at_offset(m.end(1)))
            self.buf.apply_tag(self.t_code, self.buf.get_iter_at_offset(m.start(2)), self.buf.get_iter_at_offset(m.end(2)))
            self.buf.apply_tag(self.t_hide, self.buf.get_iter_at_offset(m.start(3)), self.buf.get_iter_at_offset(m.end(3)))
        for m in re.finditer(r"^(?:\|.+\||.+\t.+)$", txt, flags=re.MULTILINE):
            self.buf.apply_tag(self.t_tbl, self.buf.get_iter_at_offset(m.start(0)), self.buf.get_iter_at_offset(m.end(0)))
