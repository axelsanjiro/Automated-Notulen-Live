"""Backend FastAPI + WebSocket (Bagian 7.1).

Jalankan:  python -m uvicorn app.server:app --reload --port 8000

- GET  /api/health  -> cek backend hidup
- WS   /ws          -> event transkrip ke frontend, perintah dari frontend
- /                 -> hasil build frontend (frontend/dist) untuk demo, jika sudah di-build

Status saat ini: kerangka. Pipeline audio belum disambungkan; perintah dari
frontend hanya dibalas "ack".
"""

from __future__ import annotations

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles

from app.config import ROOT, load_config

config = load_config()
app = FastAPI(title="Notulen Live")


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok", "asr_model": config["asr"]["model"], "device": config["asr"]["device"]}


@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket) -> None:
    await ws.accept()
    await ws.send_json({"type": "status", "state": "idle", "last_latency_s": None, "rtf": None})
    try:
        while True:
            message = await ws.receive_json()
            # TODO: start / stop / pause / enroll / export -> sambungkan ke pipeline
            await ws.send_json({"type": "ack", "command": message.get("command")})
    except WebSocketDisconnect:
        pass


FRONTEND_DIST = ROOT / "frontend" / "dist"
if FRONTEND_DIST.exists():
    app.mount("/", StaticFiles(directory=FRONTEND_DIST, html=True), name="frontend")
