"""Menyimpan audio dan log setiap sesi (FR-40, FR-41).

data/sessions/<session_id>/
  audio.wav       audio mentah 16 kHz mono
  events.jsonl    satu event per baris (Bagian 7.3), dengan jam audio dan wall-clock
  session.json    metadata: sumber audio, config yang dipakai, waktu mulai
"""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path

import numpy as np


class SessionRecorder:
    def __init__(self, sessions_dir: str | Path, session_id: str, sample_rate: int = 16000):
        self.dir = Path(sessions_dir) / session_id
        self.sample_rate = sample_rate
        self._wav = None
        self._events = None
        self._lock = threading.Lock()

    def start(self, metadata: dict) -> None:
        import soundfile as sf

        self.dir.mkdir(parents=True, exist_ok=True)
        self._wav = sf.SoundFile(self.dir / "audio.wav", mode="w", samplerate=self.sample_rate,
                                 channels=1, subtype="PCM_16")
        self._events = open(self.dir / "events.jsonl", "w", encoding="utf-8")
        meta = {"started_at": time.time(), **metadata}
        (self.dir / "session.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")

    def write_audio(self, block: np.ndarray) -> None:
        if self._wav is not None:
            self._wav.write(block)

    def write_event(self, event: dict) -> None:
        with self._lock:
            if self._events is not None:
                self._events.write(json.dumps(event, ensure_ascii=False) + "\n")
                self._events.flush()  # langsung ke disk: editor bisa membaca log segera setelah sesi berhenti

    def close(self) -> None:
        with self._lock:
            if self._wav is not None:
                self._wav.close()
                self._wav = None
            if self._events is not None:
                self._events.close()
                self._events = None
