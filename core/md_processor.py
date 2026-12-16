import re

def linearize_tables(text):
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
    txt = linearize_tables(text)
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
