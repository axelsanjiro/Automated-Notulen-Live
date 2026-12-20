"""Backend FastAPI + WebSocket (Bagian 7.1).

Jalankan:  python -m uvicorn app.server:app --port 8000

Mode akses:
- Lokal (default): dipakai di laptop sendiri.
- Publik: set environment variable NOTULEN_PUBLIC=1 sebelum menjalankan server,
  lalu buka lewat ngrok. Setiap browser otomatis diberi id acak (cookie), data
  (profil suara dan sesi) dipisah per id, dan hanya mikrofon browser yang boleh
  dipakai (mikrofon dan file di laptop server tidak bisa diakses pengunjung).
Di kedua mode hanya SATU browser yang terhubung pada satu waktu. Browser lain
mendapat pesan "server sedang dipakai".

- POST /api/client                          -> beri id browser (cookie) jika belum ada
- GET  /api/health                          -> cek backend hidup dan status model
- GET  /api/sessions                        -> daftar sesi (milik browser ini)
- GET  /api/sessions/{id}/transcript        -> notulen (hasil edit jika ada)
- PUT  /api/sessions/{id}/transcript        -> simpan hasil edit (FR-34)
- GET  /api/sessions/{id}/export?format=md  -> unduh notulen: md | txt | docx (FR-35, FR-36)
- WS   /ws          -> event ke frontend, perintah dan audio dari frontend
- /                 -> hasil build frontend (frontend/dist)

Perintah WebSocket (JSON):
  {"command": "start", "source": "browser", "participants": [...]}  audio dari mikrofon browser
  {"command": "start", "participants": [...]}            mikrofon server (hanya mode lokal)
  {"command": "start", "source": "replay", "path": ...}  file audio (hanya mode lokal)
  {"command": "pause"} / {"command": "resume"} / {"command": "stop"}
  {"command": "enroll", "name": "Andi", "seconds": 15, "source": "browser"}
  {"command": "delete_profile", "name": "Andi"}
Frame biner = audio PCM int16 16 kHz mono dari browser, diteruskan ke sesi atau
kalibrasi yang sedang berjalan.

Model Whisper dan ECAPA dimuat sekali saat server menyala, lalu dipakai ulang.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import hashlib
import hmac
import json
import os
import queue
import re
import secrets
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlparse

import numpy as np
from fastapi import Body, Depends, FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from app.asr.streaming_asr import StreamingAsr
from app.audio.browser_source import BrowserSource
from app.audio.mic_source import MicSource
from app.audio.replay_source import ReplaySource
from app.config import ROOT, load_config
from app.export import notulen
from app.pipeline import Pipeline
from app.recorder import SessionRecorder
from app.speaker.enroll import EnrollmentError, SpeakerEncoder, SpeakerProfile, enroll, similar_pairs

config = load_config()
NAME_RE = re.compile(r"^[A-Za-z0-9 _\-]{1,30}$")  # nama profil = nama file, jadi dibatasi
CLIENT_RE = re.compile(r"^[a-f0-9]{32}$")
MAX_AUDIO_FRAME = 64 * 1024  # byte per frame audio dari browser (~2 detik)
BROWSER_AUDIO_TIMEOUT_S = 5.0

# ---------------------------------------------------------------- id browser (mode publik)
PUBLIC = os.environ.get("NOTULEN_PUBLIC", "").lower() in ("1", "true", "yes")
COOKIE = "notulen_client"
COOKIE_MAX_AGE = 30 * 24 * 3600


def _cookie_key() -> bytes:
    """Kunci tanda tangan cookie, disimpan di data/ supaya id browser tetap sama setelah server restart."""
    path = ROOT / config["storage"]["data_dir"] / ".cookie_secret"
    if path.exists():
        return bytes.fromhex(path.read_text().strip())
    key = secrets.token_bytes(32)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(key.hex())
    return key


_KEY = _cookie_key() if PUBLIC else b""


def _sign(client_id: str) -> str:
    return hmac.new(_KEY, client_id.encode(), hashlib.sha256).hexdigest()


def client_from_cookie(value: str | None) -> str | None:
    """Id browser dari cookie. Mode lokal selalu "" (tanpa pemisahan data). None = belum punya id."""
    if not PUBLIC:
        return ""
    if not value or "." not in value:
        return None
    client_id, sig = value.rsplit(".", 1)
    if not CLIENT_RE.match(client_id) or not hmac.compare_digest(sig, _sign(client_id)):
        return None
    return client_id


def require_client(request: Request) -> str:
    client_id = client_from_cookie(request.cookies.get(COOKIE))
    if client_id is None:
        raise HTTPException(401, "Muat ulang halaman.")
    return client_id


def _same_origin(origin: str | None, host: str | None) -> bool:
    """Tolak WebSocket dari halaman situs lain yang memakai cookie pengunjung."""
    if not origin or not host:
        return False
    return urlparse(origin).netloc.lower() == host.lower()


# ---------------------------------------------------------------- sesi
class SessionManager:
    """Satu browser, satu sesi atau satu kalibrasi aktif pada satu waktu."""

    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.asr = StreamingAsr(cfg["asr"])
        self.encoder = SpeakerEncoder(cfg["speaker"]["model"])
        self.base_profiles_dir = ROOT / cfg["storage"]["profiles_dir"]
        self.base_enroll_dir = ROOT / cfg["storage"]["enroll_dir"]
        self.profiles_dir = self.base_profiles_dir
        self.enroll_dir = self.base_enroll_dir
        self.profiles: dict[str, SpeakerProfile] = {}
        self.loop: asyncio.AbstractEventLoop | None = None
        self.owner_ws: WebSocket | None = None   # browser yang sedang memakai app
        self.owner_id: str | None = None         # id browser pemilik sesi/profil yang sedang dimuat
        self.audio_sink: BrowserSource | None = None  # tujuan frame audio dari browser
        self.pipeline: Pipeline | None = None
        self.session_id: str | None = None
        self.history: list[dict] = []      # event sesi saat ini, untuk browser yang tersambung ulang
        self.status: dict = {"type": "status", "state": "loading", "last_latency_s": None, "rtf": None}
        self.error: str | None = None
        self.enrolling: str | None = None
        self._enroll_cancel = threading.Event()

    # ------------------------------------------------------------ model dan profil
    @property
    def models_loaded(self) -> bool:
        return self.asr.model is not None and self.encoder.model is not None

    def load_models_in_background(self) -> None:
        def _load():
            try:
                self.asr.load()
                self.encoder.load()
                self._load_profiles()
                self._publish({**self.status, "state": "idle"})
            except Exception as exc:  # tampilkan ke UI, jangan matikan server
                self.error = f"Gagal memuat model: {exc}"
                self._publish({**self.status, "state": "error", "message": self.error})
        threading.Thread(target=_load, daemon=True, name="model-loader").start()

    def _load_profiles(self) -> None:
        profiles = {}
        for p in sorted(self.profiles_dir.glob("*.npy")):
            try:
                prof = SpeakerProfile.load(p)
                profiles[prof.name] = prof
            except Exception:
                continue
        self.profiles = profiles
        self._publish(self._profiles_event())

    def _profiles_event(self) -> dict:
        warn = similar_pairs(list(self.profiles.values()), self.cfg["speaker"]["similar_profile_warn"])
        return {
            "type": "profiles",
            "profiles": [{"name": p.name, "quality": p.quality, "enroll_seconds": p.enroll_seconds}
                         for p in self.profiles.values()],
            "similar": [{"a": a, "b": b, "similarity": s} for a, b, s in warn],
        }

    # ------------------------------------------------------------ browser yang terhubung
    def busy_for(self, client_id: str) -> bool:
        if self.owner_ws is not None:
            return True
        # Sesi atau kalibrasi browser sebelumnya masih diproses: hanya browser yang sama boleh masuk.
        return (self.running or self.enrolling is not None) and client_id != self.owner_id

    def attach(self, ws: WebSocket, client_id: str) -> None:
        self.owner_ws = ws
        if client_id != self.owner_id:
            # Browser lain: jangan tampilkan transkrip atau profil milik pengguna sebelumnya.
            self.owner_id = client_id
            sub = Path("web") / client_id if client_id else Path()
            self.profiles_dir = self.base_profiles_dir / sub
            self.enroll_dir = self.base_enroll_dir / sub
            self.session_id = None
            self.history = []
            if self.models_loaded and self.error is None:
                self.status = {"type": "status", "state": "idle", "last_latency_s": None, "rtf": None}
            self._load_profiles()

    def detach(self, ws: WebSocket) -> None:
        if ws is not self.owner_ws:
            return
        self.owner_ws = None
        # Audio dari browser berhenti saat tab ditutup. Akhiri sesi/kalibrasi supaya server tidak menunggu.
        if self.running and isinstance(self.pipeline.source, BrowserSource):
            self.pipeline.stop()
        if self.enrolling is not None:
            self._enroll_cancel.set()

    def push_audio(self, data: bytes) -> None:
        sink = self.audio_sink
        if sink is not None and len(data) <= MAX_AUDIO_FRAME:
            sink.push(data)

    # ------------------------------------------------------------ events
    def _publish(self, event: dict) -> None:
        """Dipanggil dari thread mana pun."""
        if event["type"] == "status":
            self.status = event
        elif event["type"] in ("partial", "final", "speaker"):
            self.history.append(event)
        if self.loop is not None:
            self.loop.call_soon_threadsafe(lambda: asyncio.ensure_future(self._send(event)))

    async def _send(self, event: dict) -> None:
        ws = self.owner_ws
        if ws is None:
            return
        try:
            await ws.send_json(event)
        except Exception:
            pass

    async def send_snapshot(self, ws: WebSocket) -> None:
        await ws.send_json({"type": "config", "public": PUBLIC})
        await ws.send_json(self._profiles_event())
        await ws.send_json({"type": "session", "session_id": self.session_id})
        for ev in self.history:
            await ws.send_json(ev)
        await ws.send_json(self.status)

    # ------------------------------------------------------------ sesi
    @property
    def running(self) -> bool:
        return self.pipeline is not None and self.pipeline.running

    @property
    def session_active(self) -> bool:
        """Masih merekam atau memproses. False sejak status "stopped" dikirim."""
        return self.running and self.pipeline.state != "stopped"

    @property
    def ready(self) -> str | None:
        if not self.models_loaded:
            return "Model masih dimuat. Tunggu sebentar."
        if self.running:
            return "Sesi masih berjalan. Tekan Stop dulu."
        if self.enrolling:
            return f"Kalibrasi {self.enrolling} masih berjalan."
        return None

    def start(self, source: str = "mic", path: str | None = None, participants: list[str] | None = None) -> str | None:
        if (err := self.ready) is not None:
            return err
        if PUBLIC and source != "browser":
            return "Mode publik hanya menerima audio dari mikrofon browser."
        a = self.cfg["audio"]
        if source == "browser":
            audio_source = BrowserSource(a["sample_rate"], a["block_size"])
        elif source == "replay":
            if not path or not Path(path).exists():
                return f"File tidak ditemukan: {path}"
            audio_source = ReplaySource(path, a["sample_rate"], a["block_size"])
        else:
            audio_source = MicSource(a["sample_rate"], a["block_size"], a.get("input_device"))

        names = list(self.profiles) if participants is None else participants  # [] = tanpa identifikasi speaker
        profiles = [self.profiles[n] for n in names if n in self.profiles]

        self.session_id = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
        self.history = []
        recorder = SessionRecorder(ROOT / self.cfg["storage"]["sessions_dir"], self.session_id, a["sample_rate"])
        meta = {"source": str(path) if source == "replay" else source, "config": self.cfg,
                "participants": [p.name for p in profiles]}
        if PUBLIC:
            meta["owner"] = self.owner_id
        recorder.start(meta)
        self._publish({"type": "session", "session_id": self.session_id, "participants": [p.name for p in profiles]})

        self.pipeline = Pipeline(self.cfg, audio_source, self._publish, recorder, asr=self.asr,
                                 encoder=self.encoder, profiles=profiles)
        try:
            self.pipeline.start()
        except Exception as exc:  # misalnya mikrofon tidak tersedia
            recorder.close()
            self.pipeline = None
            return f"Gagal memulai audio: {exc}"
        if isinstance(audio_source, BrowserSource):
            self.audio_sink = audio_source
        return None

    def pause(self) -> str | None:
        if not self.running:
            return "Tidak ada sesi yang berjalan."
        self.pipeline.pause()
        return None

    def resume(self) -> str | None:
        if not self.running:
            return "Tidak ada sesi yang berjalan."
        self.pipeline.resume()
        return None

    def stop(self) -> str | None:
        if not self.running:
            return "Tidak ada sesi yang berjalan."
        self.pipeline.stop()
        return None

    # ------------------------------------------------------------ kalibrasi
    def start_enroll(self, name: str | None, seconds: float | None, source: str = "mic") -> str | None:
        name = (name or "").strip()
        if not NAME_RE.match(name):
            return "Nama hanya boleh huruf, angka, spasi, - atau _ (maksimal 30 karakter)."
        if (err := self.ready) is not None:
            return err
        if PUBLIC and source != "browser":
            return "Mode publik hanya menerima audio dari mikrofon browser."
        seconds = float(seconds or self.cfg["speaker"]["enroll_target_s"])
        if not 3 <= seconds <= 60:
            return "Durasi kalibrasi harus 3-60 detik."
        self.enrolling = name
        self._enroll_cancel.clear()
        browser = None
        if source == "browser":
            browser = BrowserSource(self.cfg["audio"]["sample_rate"], self.cfg["audio"]["block_size"])
            self.audio_sink = browser
        threading.Thread(target=self._enroll_worker, args=(name, seconds, browser), daemon=True,
                         name="enroll").start()
        return None

    def _progress(self, name: str, elapsed: float, target: float, recent: list[np.ndarray]) -> None:
        level = float(np.sqrt(np.mean(np.concatenate(recent) ** 2))) if recent else 0.0
        self._publish({"type": "enroll_progress", "name": name, "elapsed": round(elapsed, 2),
                       "target": target, "level_db": round(20 * np.log10(level + 1e-9), 1)})

    def _record_server_mic(self, name: str, seconds: float) -> np.ndarray:
        import sounddevice as sd

        blocks: list[np.ndarray] = []

        def callback(indata, frames, time_info, status):
            blocks.append(indata[:, 0].copy())

        with sd.InputStream(samplerate=self.cfg["audio"]["sample_rate"], channels=1, dtype="float32",
                            blocksize=self.cfg["audio"]["block_size"],
                            device=self.cfg["audio"].get("input_device"), callback=callback):
            start = time.time()
            while (elapsed := time.time() - start) < seconds:
                self._progress(name, elapsed, seconds, blocks[-8:])
                time.sleep(0.2)
        return np.concatenate(blocks) if blocks else np.zeros(0, dtype=np.float32)

    def _record_browser(self, name: str, seconds: float, src: BrowserSource) -> np.ndarray:
        sr = self.cfg["audio"]["sample_rate"]
        target = int(seconds * sr)
        blocks: list[np.ndarray] = []
        got = 0
        last_progress = 0.0
        while got < target:
            if self._enroll_cancel.is_set():
                raise EnrollmentError("Kalibrasi dibatalkan karena browser terputus.")
            try:
                block = src.blocks.get(timeout=BROWSER_AUDIO_TIMEOUT_S)
            except queue.Empty:
                raise EnrollmentError("Audio dari browser tidak diterima. Cek izin mikrofon di browser.") from None
            if block is None:
                break
            blocks.append(block)
            got += len(block)
            if time.time() - last_progress >= 0.2:
                last_progress = time.time()
                self._progress(name, got / sr, seconds, blocks[-8:])
        return np.concatenate(blocks)[:target] if blocks else np.zeros(0, dtype=np.float32)

    def _enroll_worker(self, name: str, seconds: float, browser: BrowserSource | None) -> None:
        import soundfile as sf

        sr = self.cfg["audio"]["sample_rate"]
        try:
            if browser is not None:
                audio = self._record_browser(name, seconds, browser)
            else:
                audio = self._record_server_mic(name, seconds)

            out = self.enroll_dir / f"{name}_{dt.datetime.now():%Y%m%d_%H%M%S}.wav"
            out.parent.mkdir(parents=True, exist_ok=True)
            sf.write(out, audio, sr)  # rekaman asli disimpan untuk eksperimen X2

            profile = enroll(name, audio, self.encoder, self.cfg["speaker"], self.cfg["vad"])
            profile.save(self.profiles_dir)
            self.profiles[name] = profile
            self._publish({"type": "enroll_done", "name": name, "quality": profile.quality,
                           "enroll_seconds": profile.enroll_seconds})
        except EnrollmentError as exc:
            self._publish({"type": "enroll_error", "name": name, "message": str(exc)})
        except Exception as exc:
            self._publish({"type": "enroll_error", "name": name, "message": f"Kalibrasi gagal: {exc}"})
        finally:
            if browser is not None:
                browser.stop()
                if self.audio_sink is browser:
                    self.audio_sink = None
            self.enrolling = None
            self._publish(self._profiles_event())

    def delete_profile(self, name: str | None) -> str | None:
        if not name or name not in self.profiles:
            return f"Profil tidak ditemukan: {name}"
        if self.running:
            return "Tidak bisa menghapus profil saat sesi berjalan."
        for suffix in (".npy", ".json"):
            (self.profiles_dir / f"{name}{suffix}").unlink(missing_ok=True)
        del self.profiles[name]
        self._publish(self._profiles_event())
        return None


manager = SessionManager(config)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    manager.loop = asyncio.get_running_loop()
    manager.load_models_in_background()
    print(f"[notulen] Mode {'PUBLIK: data dipisah per browser, hanya mikrofon browser' if PUBLIC else 'lokal'}")
    yield
    if manager.running:
        manager.pipeline.stop()


app = FastAPI(title="Notulen Live", lifespan=lifespan)


# ---------------------------------------------------------------- id browser
@app.post("/api/client")
def ensure_client(request: Request) -> JSONResponse:
    """Beri browser id acak (cookie) jika belum punya. Dipanggil frontend sebelum membuka WebSocket."""
    resp = JSONResponse({"public": PUBLIC})
    if PUBLIC and client_from_cookie(request.cookies.get(COOKIE)) is None:
        client_id = secrets.token_hex(16)
        https = request.headers.get("x-forwarded-proto", request.url.scheme) == "https"
        resp.set_cookie(COOKIE, f"{client_id}.{_sign(client_id)}", max_age=COOKIE_MAX_AGE, httponly=True,
                        samesite="strict", secure=https)
    return resp


@app.get("/api/health")
def health() -> dict:
    out = {
        "status": "ok",
        "model_loaded": manager.models_loaded,
        "asr_model": config["asr"]["model"],
        "final_model": config["asr"].get("final_model") or config["asr"]["model"],
        "device": config["asr"]["device"],
        "state": manager.status.get("state"),
        "error": manager.error,
    }
    if not PUBLIC:  # nama peserta dan id sesi tidak dibuka ke publik
        out.update(profiles=list(manager.profiles), session_id=manager.session_id)
    return out


# ---------------------------------------------------------------- notulen
SESSIONS_ROOT = ROOT / config["storage"]["sessions_dir"]


def _session(session_id: str, client_id: str) -> Path:
    try:
        d = notulen.session_dir(SESSIONS_ROOT, session_id)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    if PUBLIC:
        meta = json.loads((d / "session.json").read_text(encoding="utf-8"))
        if meta.get("owner") != client_id:  # sesi milik browser lain diperlakukan seperti tidak ada
            raise HTTPException(404, f"Sesi tidak ditemukan: {session_id}")
    return d


@app.get("/api/sessions")
def list_sessions(client_id: str = Depends(require_client)) -> list[dict]:
    out = []
    for d in sorted(SESSIONS_ROOT.glob("*/session.json"), reverse=True):
        meta = json.loads(d.read_text(encoding="utf-8"))
        if PUBLIC and meta.get("owner") != client_id:
            continue
        out.append({"session_id": d.parent.name, "started_at": meta.get("started_at"),
                    "source": meta.get("source"), "participants": meta.get("participants", []),
                    "edited": (d.parent / "transcript.json").exists()})
    return out


@app.get("/api/sessions/{session_id}/transcript")
def get_transcript(session_id: str, client_id: str = Depends(require_client)) -> dict:
    d = _session(session_id, client_id)
    if manager.session_active and manager.session_id == session_id:
        raise HTTPException(409, "Sesi masih berjalan. Tekan Stop dulu.")
    return notulen.load_transcript(d)


@app.put("/api/sessions/{session_id}/transcript")
def put_transcript(session_id: str, data: dict = Body(...), client_id: str = Depends(require_client)) -> dict:
    d = _session(session_id, client_id)
    if manager.session_active and manager.session_id == session_id:
        raise HTTPException(409, "Sesi masih berjalan. Tekan Stop dulu.")
    return notulen.save_transcript(d, data)


@app.get("/api/sessions/{session_id}/export")
def export_transcript(session_id: str, format: str = "md", client_id: str = Depends(require_client)) -> Response:
    t = notulen.load_transcript(_session(session_id, client_id))
    name = f"notulen_{session_id}"
    if format == "md":
        return Response(notulen.to_markdown(t), media_type="text/markdown; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="{name}.md"'})
    if format == "txt":
        return Response(notulen.to_txt(t), media_type="text/plain; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="{name}.txt"'})
    if format == "docx":
        return Response(notulen.to_docx(t),
                        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                        headers={"Content-Disposition": f'attachment; filename="{name}.docx"'})
    raise HTTPException(400, "format harus md, txt, atau docx")


# ---------------------------------------------------------------- WebSocket
WS_UNAUTHORIZED = 4401
WS_BUSY = 4409


@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket) -> None:
    await ws.accept()
    client_id = client_from_cookie(ws.cookies.get(COOKIE))
    if client_id is None or (PUBLIC and not _same_origin(ws.headers.get("origin"), ws.headers.get("host"))):
        await ws.close(code=WS_UNAUTHORIZED)
        return
    if manager.busy_for(client_id):
        await ws.close(code=WS_BUSY)
        return
    manager.attach(ws, client_id)
    try:
        await manager.send_snapshot(ws)
        while True:
            msg = await ws.receive()
            if msg["type"] == "websocket.disconnect":
                break
            if msg.get("bytes") is not None:
                manager.push_audio(msg["bytes"])
                continue
            try:
                message = json.loads(msg.get("text") or "")
            except json.JSONDecodeError:
                continue
            if not isinstance(message, dict):
                continue
            command = message.get("command")
            if command == "start":
                error = manager.start(message.get("source", "mic"), message.get("path"), message.get("participants"))
            elif command == "pause":
                error = manager.pause()
            elif command == "resume":
                error = manager.resume()
            elif command == "stop":
                error = manager.stop()
            elif command == "enroll":
                error = manager.start_enroll(message.get("name"), message.get("seconds"), message.get("source", "mic"))
            elif command == "delete_profile":
                error = manager.delete_profile(message.get("name"))
            else:
                error = f"Perintah tidak dikenal: {command}"
            await ws.send_json({"type": "ack", "command": command, "ok": error is None, "error": error})
    except WebSocketDisconnect:
        pass
    finally:
        manager.detach(ws)


FRONTEND_DIST = ROOT / "frontend" / "dist"
if FRONTEND_DIST.exists():
    app.mount("/", StaticFiles(directory=FRONTEND_DIST, html=True), name="frontend")
