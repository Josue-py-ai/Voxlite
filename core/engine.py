from core.md_processor import prepare_speech_text
import os, re, hashlib, subprocess, shutil
from concurrent.futures import ThreadPoolExecutor

VOICES = [
    ("PT-BR (Francisca)", "pt-BR-FranciscaNeural"),
    ("PT-BR (Antonio)", "pt-BR-AntonioNeural"),
    ("EN-US (Aria)", "en-US-AriaNeural"),
    ("EN-US (Guy)", "en-US-GuyNeural"),
    ("ES-ES (Elvira)", "es-ES-ElviraNeural"),
    ("FR-FR (Denise)", "fr-FR-DeniseNeural"),
]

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
        if not words:
            continue
        t0, t1 = to_sec(s), to_sec(e)
        dur = max(0.05, t1 - t0)
        step = 4
        for i in range(0, len(words), step):
            cues.append({
                "start": t0 + (i / len(words)) * dur,
                "end": t0 + (min(len(words), i + step) / len(words)) * dur,
                "text": " ".join(words[i:i+step]),
                "s": 0, "e": 0
            })
    return cues

def split_chunks(text, limit=280):
    blocks, cur_tbl = list(), list()
    for raw_ln in text.splitlines():
        s = raw_ln.strip()
        is_tbl = (s.startswith("|") and "|" in s[1:]) or ("\t" in raw_ln and len(raw_ln.split("\t")) >= 2)
        if is_tbl:
            cur_tbl.append(raw_ln)
        else:
            if cur_tbl:
                blocks.append("\n".join(cur_tbl))
                cur_tbl.clear()
            if s and prepare_speech_text(s):
                blocks.append(s)
    if cur_tbl:
        blocks.append("\n".join(cur_tbl))

    chunks = list()
    for p in blocks:
        if "\n" in p or len(p) <= limit:
            chunks.append(p)
        else:
            cur = ""
            for s in re.split(r"(?<=[.!?])\s+", p):
                if len(cur) + len(s) + 1 <= limit:
                    cur = f"{cur} {s}".strip()
                else:
                    if cur: chunks.append(cur)
                    cur = s
            if cur: chunks.append(cur)
    return chunks

class TTSEngine:
    def __init__(self, cache_dir):
        self.cache_dir = cache_dir
        os.makedirs(self.cache_dir, exist_ok=True)
        self.edge_bin = shutil.which("edge-tts") or os.path.expanduser("~/.local/bin/edge-tts")

    def is_cached(self, txt, voice):
        spoken = prepare_speech_text(txt) or txt
        h = hashlib.md5(f"v2:{voice}:{spoken}".encode("utf-8")).hexdigest()[:12]
        mp3 = os.path.join(self.cache_dir, f"tts_{h}.mp3")
        vtt = os.path.join(self.cache_dir, f"tts_{h}.vtt")
        return os.path.exists(mp3) and os.path.getsize(mp3) > 0 and os.path.exists(vtt)

    def synth_chunk(self, txt, voice):
        spoken = prepare_speech_text(txt) or txt
        h = hashlib.md5(f"v2:{voice}:{spoken}".encode("utf-8")).hexdigest()[:12]
        mp3, vtt, ftxt = [os.path.join(self.cache_dir, f"tts_{h}.{ext}") for ext in ("mp3", "vtt", "txt")]
        if not self.is_cached(txt, voice):
            with open(ftxt, "w", encoding="utf-8") as f:
                f.write(spoken)
            subprocess.run(
                [self.edge_bin, "--voice", voice, "-f", ftxt, "--write-media", mp3, "--write-subtitles", vtt],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
            )
        if not (os.path.exists(mp3) and os.path.getsize(mp3) > 0):
            return None
        cues = parse_vtt(vtt) or [{"start": 0.0, "end": 9999.0, "text": txt, "s": 0, "e": 0}]
        return {"hash": h, "mp3": mp3, "raw": txt, "cues": cues}
