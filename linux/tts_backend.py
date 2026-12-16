from md_processor import prepare_speech_text
import os, re, json, time, socket, subprocess, threading, hashlib, shutil
from concurrent.futures import ThreadPoolExecutor

RDIR = os.path.join(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}", "tts-reader")
os.makedirs(RDIR, mode=0o700, exist_ok=True)
os.chmod(RDIR, 0o700)

MPV_SOCK = os.path.join(RDIR, "mpv.sock")
APP_SOCK = os.path.join(RDIR, "app.sock")
MPV_BIN = shutil.which("mpv") or "/usr/bin/mpv"
EDGE_BIN = shutil.which("edge-tts") or os.path.expanduser("~/.local/bin/edge-tts")

VOICES = [
    ("PT-BR (Francisca)", "pt-BR-FranciscaNeural"),
    ("PT-BR (Antonio)", "pt-BR-AntonioNeural"),
    ("EN-US (Aria)", "en-US-AriaNeural"),
    ("EN-US (Guy)", "en-US-GuyNeural"),
    ("ES-ES (Elvira)", "es-ES-ElviraNeural"),
    ("FR-FR (Denise)", "fr-FR-DeniseNeural"),
]

def prune_cache(max_files=120):
    try:
        files = [os.path.join(RDIR, f) for f in os.listdir(RDIR) if f.startswith("tts_")]
        if len(files) > max_files:
            files.sort(key=os.path.getmtime)
            for old in files[:len(files) - max_files]:
                os.remove(old)
    except Exception:
        pass

def split_chunks(text, limit=260):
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

class MpvController:
    def __init__(self, speed=1.2, on_event=None):
        self.on_event = on_event
        self.running = True
        self._lock = threading.Lock()
        if os.path.exists(MPV_SOCK):
            os.remove(MPV_SOCK)
        # Sem --keep-open=yes para o mpv avançar naturalmente entre faixas da playlist
        self.proc = subprocess.Popen(
            [MPV_BIN, "--no-video", "--idle=yes", f"--speed={speed}", f"--input-ipc-server={MPV_SOCK}"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
        threading.Thread(target=self._observe_loop, daemon=True).start()

    def send(self, cmd):
        with self._lock:
            for _ in range(25):
                if os.path.exists(MPV_SOCK): break
                time.sleep(0.02)
            try:
                with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
                    s.settimeout(0.4)
                    s.connect(MPV_SOCK)
                    s.sendall((json.dumps({"command": cmd}) + "\n").encode())
                    buf = b""
                    while b"\n" not in buf:
                        part = s.recv(4096)
                        if not part: break
                        buf += part
                    line = buf.split(b"\n", 1)[0].decode("utf-8", errors="replace")
                    return json.loads(line) if line.strip() else None
            except Exception:
                return None

    def _observe_loop(self):
        for _ in range(50):
            if os.path.exists(MPV_SOCK): break
            time.sleep(0.03)
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
                s.connect(MPV_SOCK)
                for i, prop in enumerate(["playlist-pos", "time-pos", "percent-pos", "idle-active"], 1):
                    s.sendall((json.dumps({"command": ["observe_property", i, prop]}) + "\n").encode())
                buf = ""
                while self.running and (chunk := s.recv(4096).decode("utf-8", errors="replace")):
                    buf += chunk
                    while "\n" in buf:
                        line, buf = buf.split("\n", 1)
                        if line.strip() and self.on_event:
                            try: self.on_event(json.loads(line))
                            except Exception: pass
        except Exception:
            pass

    def close(self):
        self.running = False
        if self.proc.poll() is None:
            self.proc.terminate()
        if os.path.exists(MPV_SOCK):
            os.remove(MPV_SOCK)

class PrioritySynthesizer:
    def __init__(self):
        self.token = 0

    def paths_for(self, text, voice):
        spoken = prepare_speech_text(text) or text
        h = hashlib.md5(f"v2:{voice}:{spoken}".encode("utf-8")).hexdigest()[:12]
        return h, os.path.join(RDIR, f"tts_{h}.mp3"), os.path.join(RDIR, f"tts_{h}.vtt")

    def is_ready(self, text, voice):
        _, mp3, vtt = self.paths_for(text, voice)
        return os.path.exists(mp3) and os.path.getsize(mp3) > 0 and os.path.exists(vtt)

    def synthesize_one(self, text, voice):
        spoken = prepare_speech_text(text) or text
        h, mp3, vtt = self.paths_for(text, voice)
        if not self.is_ready(text, voice):
            tmp_txt = os.path.join(RDIR, f"tmp_{h}_{threading.get_ident()}.txt")
            tmp_mp3 = os.path.join(RDIR, f"tmp_{h}_{threading.get_ident()}.mp3")
            tmp_vtt = os.path.join(RDIR, f"tmp_{h}_{threading.get_ident()}.vtt")
            with open(tmp_txt, "w", encoding="utf-8") as f:
                f.write(spoken)
            subprocess.run(
                [EDGE_BIN, "--voice", voice, "-f", tmp_txt, "--write-media", tmp_mp3, "--write-subtitles", tmp_vtt],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
            )
            if os.path.exists(tmp_mp3) and os.path.getsize(tmp_mp3) > 0:
                os.replace(tmp_mp3, mp3)
                if os.path.exists(tmp_vtt): os.replace(tmp_vtt, vtt)
            for p in (tmp_txt, tmp_mp3, tmp_vtt):
                if os.path.exists(p): os.remove(p)
        return h, mp3, vtt, self.is_ready(text, voice)

    def run_batch(self, chunks, voice, start_idx, on_item_done, on_all_done):
        self.token += 1
        tok = self.token
        order = [i for i in range(start_idx, len(chunks)) if not self.is_ready(chunks[i], voice)] + \
                [i for i in range(0, start_idx) if not self.is_ready(chunks[i], voice)]
        if not order:
            on_all_done(tok)
            return tok

        def worker():
            done = 0
            with ThreadPoolExecutor(max_workers=4) as pool:
                futs = {pool.submit(self.synthesize_one, chunks[idx], voice): idx for idx in order}
                for fut in futs:
                    if tok != self.token: return
                    h, mp3, vtt, ok = fut.result()
                    if tok != self.token: return
                    done += 1
                    on_item_done(tok, futs[fut], h, mp3, vtt, ok, done, len(order))
            prune_cache()
            if tok == self.token:
                on_all_done(tok)

        threading.Thread(target=worker, daemon=True).start()
        return tok
