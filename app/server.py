"""Backend FastAPI + WebSocket (Bagian 7.1).

Jalankan:  python -m uvicorn app.server:app --port 8000

- GET  /api/health  -> cek backend hidup dan status model
- GET  /api/sessions                        -> daftar sesi
- GET  /api/sessions/{id}/transcript        -> notulen (hasil edit jika ada)
- PUT  /api/sessions/{id}/transcript        -> simpan hasil edit (FR-34)
- GET  /api/sessions/{id}/export?format=md  -> unduh notulen: md | txt | docx (FR-35, FR-36)
- WS   /ws          -> event ke frontend, perintah dari frontend
- /                 -> hasil build frontend (frontend/dist) untuk demo, jika sudah di-build

Perintah WebSocket (JSON):
  {"command": "start", "participants": ["Andi", "Budi"]}  mulai sesi dari mikrofon
                                                           (participants kosong = semua profil)
  {"command": "start", "source": "replay", "path": ...}    mulai sesi dari file (uji/eksperimen)
  {"command": "pause"} / {"command": "resume"} / {"command": "stop"}
  {"command": "enroll", "name": "Andi", "seconds": 15}     kalibrasi suara dari mikrofon
  {"command": "delete_profile", "name": "Andi"}

Model Whisper dan ECAPA dimuat sekali saat server menyala, lalu dipakai ulang.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import json
import re
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path

import numpy as np
from fastapi import Body, FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import Response
from fastapi.staticfiles import StaticFiles

from app.asr.streaming_asr import StreamingAsr
from app.audio.mic_source import MicSource
from app.audio.replay_source import ReplaySource
from app.config import ROOT, load_config
from app.export import notulen
from app.pipeline import Pipeline
from app.recorder import SessionRecorder
from app.speaker.enroll import EnrollmentError, SpeakerEncoder, SpeakerProfile, enroll, similar_pairs

config = load_config()
NAME_RE = re.compile(r"^[A-Za-z0-9 _\-]{1,30}$")  # nama profil = nama file, jadi dibatasi


class SessionManager:
    """Satu sesi atau satu kalibrasi aktif pada satu waktu. Event diteruskan ke semua client."""

    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.asr = StreamingAsr(cfg["asr"])
        self.encoder = SpeakerEncoder(cfg["speaker"]["model"])
        self.profiles_dir = ROOT / cfg["storage"]["profiles_dir"]
        self.profiles: dict[str, SpeakerProfile] = {}
        self.loop: asyncio.AbstractEventLoop | None = None
        self.clients: set[WebSocket] = set()
        self.pipeline: Pipeline | None = None
        self.session_id: str | None = None
        self.history: list[dict] = []      # event sesi saat ini, untuk client yang baru terhubung
        self.status: dict = {"type": "status", "state": "loading", "last_latency_s": None, "rtf": None}
        self.error: str | None = None
        self.enrolling: str | None = None

    # ------------------------------------------------------------ model dan profil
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
        self.profiles = {}
        for p in sorted(self.profiles_dir.glob("*.npy")):
            try:
                prof = SpeakerProfile.load(p)
                self.profiles[prof.name] = prof
            except Exception:
                continue
        self._publish(self._profiles_event())

    def _profiles_event(self) -> dict:
        warn = similar_pairs(list(self.profiles.values()), self.cfg["speaker"]["similar_profile_warn"])
        return {
            "type": "profiles",
            "profiles": [{"name": p.name, "quality": p.quality, "enroll_seconds": p.enroll_seconds}
                         for p in self.profiles.values()],
            "similar": [{"a": a, "b": b, "similarity": s} for a, b, s in warn],
        }

    # ------------------------------------------------------------ events
    def _publish(self, event: dict) -> None:
        """Dipanggil dari thread mana pun."""
        if event["type"] == "status":
            self.status = event
        elif event["type"] in ("partial", "final", "speaker"):
            self.history.append(event)
        if self.loop is not None:
            self.loop.call_soon_threadsafe(lambda: asyncio.ensure_future(self._broadcast(event)))

    async def _broadcast(self, event: dict) -> None:
        for ws in list(self.clients):
            try:
                await ws.send_json(event)
            except Exception:
                self.clients.discard(ws)

    async def send_snapshot(self, ws: WebSocket) -> None:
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
        if self.asr.model is None or self.encoder.model is None:
            return "Model masih dimuat. Tunggu sebentar."
        if self.running:
            return "Sesi masih berjalan. Tekan Stop dulu."
        if self.enrolling:
            return f"Kalibrasi {self.enrolling} masih berjalan."
        return None

    def start(self, source: str = "mic", path: str | None = None, participants: list[str] | None = None) -> str | None:
        if (err := self.ready) is not None:
            return err
        a = self.cfg["audio"]
        if source == "replay":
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
        recorder.start({"source": source if source == "mic" else str(path), "config": self.cfg,
                        "participants": [p.name for p in profiles]})
        self._publish({"type": "session", "session_id": self.session_id, "participants": [p.name for p in profiles]})

        self.pipeline = Pipeline(self.cfg, audio_source, self._publish, recorder, asr=self.asr,
                                 encoder=self.encoder, profiles=profiles)
        try:
            self.pipeline.start()
        except Exception as exc:  # misalnya mikrofon tidak tersedia
            recorder.close()
            self.pipeline = None
            return f"Gagal memulai audio: {exc}"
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
    def start_enroll(self, name: str | None, seconds: float | None) -> str | None:
        name = (name or "").strip()
        if not NAME_RE.match(name):
            return "Nama hanya boleh huruf, angka, spasi, - atau _ (maksimal 30 karakter)."
        if (err := self.ready) is not None:
            return err
        seconds = float(seconds or self.cfg["speaker"]["enroll_target_s"])
        if not 3 <= seconds <= 60:
            return "Durasi kalibrasi harus 3-60 detik."
        self.enrolling = name
        threading.Thread(target=self._enroll_worker, args=(name, seconds), daemon=True, name="enroll").start()
        return None

    def _enroll_worker(self, name: str, seconds: float) -> None:
        import sounddevice as sd
        import soundfile as sf

        sr = self.cfg["audio"]["sample_rate"]
        blocks: list[np.ndarray] = []
        try:
            def callback(indata, frames, time_info, status):
                blocks.append(indata[:, 0].copy())

            with sd.InputStream(samplerate=sr, channels=1, dtype="float32", blocksize=self.cfg["audio"]["block_size"],
                                device=self.cfg["audio"].get("input_device"), callback=callback):
                start = time.time()
                while (elapsed := time.time() - start) < seconds:
                    recent = blocks[-8:]
                    level = float(np.sqrt(np.mean(np.concatenate(recent) ** 2))) if recent else 0.0
                    self._publish({"type": "enroll_progress", "name": name, "elapsed": round(elapsed, 2),
                                   "target": seconds, "level_db": round(20 * np.log10(level + 1e-9), 1)})
                    time.sleep(0.2)
            audio = np.concatenate(blocks) if blocks else np.zeros(0, dtype=np.float32)

            out = ROOT / self.cfg["storage"]["enroll_dir"] / f"{name}_{dt.datetime.now():%Y%m%d_%H%M%S}.wav"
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
    yield
    if manager.running:
        manager.pipeline.stop()


app = FastAPI(title="Notulen Live", lifespan=lifespan)


@app.get("/api/health")
def health() -> dict:
    return {
        "status": "ok",
        "model_loaded": manager.asr.model is not None and manager.encoder.model is not None,
        "asr_model": config["asr"]["model"],
        "final_model": config["asr"].get("final_model") or config["asr"]["model"],
        "device": config["asr"]["device"],
        "profiles": list(manager.profiles),
        "session_id": manager.session_id,
        "state": manager.status.get("state"),
        "error": manager.error,
    }


SESSIONS_ROOT = ROOT / config["storage"]["sessions_dir"]


def _session(session_id: str):
    try:
        return notulen.session_dir(SESSIONS_ROOT, session_id)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc


@app.get("/api/sessions")
def list_sessions() -> list[dict]:
    out = []
    for d in sorted(SESSIONS_ROOT.glob("*/session.json"), reverse=True):
        meta = json.loads(d.read_text(encoding="utf-8"))
        out.append({"session_id": d.parent.name, "started_at": meta.get("started_at"),
                    "source": meta.get("source"), "participants": meta.get("participants", []),
                    "edited": (d.parent / "transcript.json").exists()})
    return out


@app.get("/api/sessions/{session_id}/transcript")
def get_transcript(session_id: str) -> dict:
    if manager.session_active and manager.session_id == session_id:
        raise HTTPException(409, "Sesi masih berjalan. Tekan Stop dulu.")
    return notulen.load_transcript(_session(session_id))


@app.put("/api/sessions/{session_id}/transcript")
def put_transcript(session_id: str, data: dict = Body(...)) -> dict:
    if manager.session_active and manager.session_id == session_id:
        raise HTTPException(409, "Sesi masih berjalan. Tekan Stop dulu.")
    return notulen.save_transcript(_session(session_id), data)


@app.get("/api/sessions/{session_id}/export")
def export_transcript(session_id: str, format: str = "md") -> Response:
    t = notulen.load_transcript(_session(session_id))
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


@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket) -> None:
    await ws.accept()
    manager.clients.add(ws)
    await manager.send_snapshot(ws)
    try:
        while True:
            message = await ws.receive_json()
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
                error = manager.start_enroll(message.get("name"), message.get("seconds"))
            elif command == "delete_profile":
                error = manager.delete_profile(message.get("name"))
            else:
                error = f"Perintah tidak dikenal: {command}"
            await ws.send_json({"type": "ack", "command": command, "ok": error is None, "error": error})
    except WebSocketDisconnect:
        pass
    finally:
        manager.clients.discard(ws)


FRONTEND_DIST = ROOT / "frontend" / "dist"
if FRONTEND_DIST.exists():
    app.mount("/", StaticFiles(directory=FRONTEND_DIST, html=True), name="frontend")
