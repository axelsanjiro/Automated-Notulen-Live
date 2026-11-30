"""Menyimpan audio dan log setiap sesi (FR-40, FR-41).

data/sessions/<session_id>/
  audio.wav        audio mentah 16 kHz mono
  events.jsonl     satu event per baris (Bagian 7.3), dengan audio time dan wall-clock
  session.json     metadata: peserta, config yang dipakai, waktu mulai (wall-clock)
  transcript.json  hasil final setelah sesi (dan setelah diedit user)
"""

from __future__ import annotations

from pathlib import Path


class SessionRecorder:
    def __init__(self, sessions_dir: str | Path, session_id: str):
        self.dir = Path(sessions_dir) / session_id

    def start(self, metadata: dict) -> None:
        raise NotImplementedError

    def write_audio(self, block) -> None:
        raise NotImplementedError

    def write_event(self, event: dict) -> None:
        raise NotImplementedError

    def close(self) -> None:
        raise NotImplementedError
