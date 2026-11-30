"""Backend FastAPI + WebSocket (Bagian 7.1).

Jalankan:  python -m uvicorn app.server:app --port 8000

- GET  /api/health  -> cek backend hidup dan status model
- WS   /ws          -> event transkrip ke frontend, perintah dari frontend
- /                 -> hasil build frontend (frontend/dist) untuk demo, jika sudah di-build

Perintah WebSocket (JSON):
  {"command": "start"}                                  mulai sesi dari mikrofon
  {"command": "start", "source": "replay", "path": ...} mulai sesi dari file (untuk uji/eksperimen)
  {"command": "pause"} / {"command": "resume"} / {"command": "stop"}

Model Whisper dimuat sekali saat server menyala, lalu dipakai ulang di setiap sesi.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import threading
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles

from app.asr.streaming_asr import StreamingAsr
from app.audio.mic_source import MicSource
from app.audio.replay_source import ReplaySource
from app.config import ROOT, load_config
from app.pipeline import Pipeline
from app.recorder import SessionRecorder

config = load_config()


class SessionManager:
    """Satu sesi aktif pada satu waktu. Event dari thread pipeline diteruskan ke semua client."""

    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.asr = StreamingAsr(cfg["asr"])
        self.loop: asyncio.AbstractEventLoop | None = None
        self.clients: set[WebSocket] = set()
        self.pipeline: Pipeline | None = None
        self.session_id: str | None = None
        self.history: list[dict] = []      # event transkrip sesi saat ini, untuk client yang baru terhubung
        self.status: dict = {"type": "status", "state": "loading", "last_latency_s": None, "rtf": None}
        self.error: str | None = None

    # ------------------------------------------------------------ model
    def load_model_in_background(self) -> None:
        def _load():
            try:
                self.asr.load()
                self._publish({**self.status, "state": "idle"})
            except Exception as exc:  # tampilkan ke UI, jangan matikan server
                self.error = f"Gagal memuat model: {exc}"
                self._publish({**self.status, "state": "error", "message": self.error})
        threading.Thread(target=_load, daemon=True, name="model-loader").start()

    # ------------------------------------------------------------ events
    def _publish(self, event: dict) -> None:
        """Dipanggil dari thread mana pun."""
        if event["type"] == "status":
            self.status = event
        elif event["type"] in ("partial", "final"):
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
        await ws.send_json({"type": "session", "session_id": self.session_id})
        for ev in self.history:
            await ws.send_json(ev)
        await ws.send_json(self.status)

    # ------------------------------------------------------------ commands
    @property
    def running(self) -> bool:
        return self.pipeline is not None and any(t.is_alive() for t in self.pipeline._threads)

    def start(self, source: str = "mic", path: str | None = None) -> str | None:
        if self.asr.model is None:
            return "Model masih dimuat. Tunggu sebentar."
        if self.running:
            return "Sesi masih berjalan. Tekan Stop dulu."
        a = self.cfg["audio"]
        if source == "replay":
            if not path or not Path(path).exists():
                return f"File tidak ditemukan: {path}"
            audio_source = ReplaySource(path, a["sample_rate"], a["block_size"])
        else:
            audio_source = MicSource(a["sample_rate"], a["block_size"], a.get("input_device"))

        self.session_id = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
        self.history = []
        recorder = SessionRecorder(ROOT / self.cfg["storage"]["sessions_dir"], self.session_id, a["sample_rate"])
        recorder.start({"source": source if source == "mic" else str(path), "config": self.cfg})
        self._publish({"type": "session", "session_id": self.session_id})

        self.pipeline = Pipeline(self.cfg, audio_source, self._publish, recorder, asr=self.asr)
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


manager = SessionManager(config)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    manager.loop = asyncio.get_running_loop()
    manager.load_model_in_background()
    yield
    if manager.running:
        manager.pipeline.stop()


app = FastAPI(title="Notulen Live", lifespan=lifespan)


@app.get("/api/health")
def health() -> dict:
    return {
        "status": "ok",
        "model_loaded": manager.asr.model is not None,
        "asr_model": config["asr"]["model"],
        "device": config["asr"]["device"],
        "session_id": manager.session_id,
        "state": manager.status.get("state"),
        "error": manager.error,
    }


@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket) -> None:
    await ws.accept()
    manager.clients.add(ws)
    await manager.send_snapshot(ws)
    commands = {"start": manager.start, "pause": manager.pause, "resume": manager.resume, "stop": manager.stop}
    try:
        while True:
            message = await ws.receive_json()
            command = message.get("command")
            handler = commands.get(command)
            if handler is None:
                error = f"Perintah tidak dikenal: {command}"
            elif command == "start":
                error = handler(message.get("source", "mic"), message.get("path"))
            else:
                error = handler()
            await ws.send_json({"type": "ack", "command": command, "ok": error is None, "error": error})
    except WebSocketDisconnect:
        pass
    finally:
        manager.clients.discard(ws)


FRONTEND_DIST = ROOT / "frontend" / "dist"
if FRONTEND_DIST.exists():
    app.mount("/", StaticFiles(directory=FRONTEND_DIST, html=True), name="frontend")
