"""Replay mode (FR-42, Bagian 11.1).

Memutar file audio ke pipeline dengan ritme real-time: satu blok 512 sampel
setiap 32 ms. Jadwal kirim dihitung dari waktu mulai (bukan sleep per blok),
supaya tidak terjadi drift. Antarmukanya sama dengan MicSource, sehingga
eksperimen memakai pipeline yang sama persis dengan mode mikrofon.
"""

from __future__ import annotations

import queue
import threading
import time
from pathlib import Path

import numpy as np


class ReplaySource:
    def __init__(self, path: str | Path, sample_rate: int = 16000, block_size: int = 512, speed: float = 1.0):
        self.path = Path(path)
        self.sample_rate = sample_rate
        self.block_size = block_size
        self.speed = speed  # 1.0 untuk eksperimen latency. >1 hanya untuk debugging
        self.blocks: "queue.Queue[np.ndarray | None]" = queue.Queue()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        from faster_whisper import decode_audio  # resample ke 16 kHz mono, format apa pun

        audio = decode_audio(str(self.path), sampling_rate=self.sample_rate).astype(np.float32)
        self._thread = threading.Thread(target=self._run, args=(audio,), daemon=True, name="replay")
        self._thread.start()

    def _run(self, audio: np.ndarray) -> None:
        block_dur = self.block_size / self.sample_rate / self.speed
        start = time.perf_counter()
        for i, pos in enumerate(range(0, len(audio), self.block_size)):
            if self._stop.is_set():
                break
            block = audio[pos:pos + self.block_size]
            if len(block) < self.block_size:
                block = np.pad(block, (0, self.block_size - len(block)))
            delay = start + (i + 1) * block_dur - time.perf_counter()
            if delay > 0:
                time.sleep(delay)
            self.blocks.put(block)
        # Hening 1 detik di akhir supaya utterance terakhir sempat ditutup oleh VAD.
        for _ in range(int(self.sample_rate / self.block_size)):
            if self._stop.is_set():
                break
            time.sleep(block_dur)
            self.blocks.put(np.zeros(self.block_size, dtype=np.float32))
        self.blocks.put(None)

    def stop(self) -> None:
        self._stop.set()
