"""Replay mode (FR-42, Bagian 11.1).

Memutar file WAV ke pipeline dengan ritme 1x real-time: satu blok 512 sampel
setiap 32 ms. Antarmukanya sama dengan MicSource, sehingga seluruh eksperimen
memakai pipeline yang sama persis dengan mode mikrofon dan bisa diulang.
"""

from __future__ import annotations

import queue
from pathlib import Path

import numpy as np


class ReplaySource:
    def __init__(self, wav_path: str | Path, sample_rate: int = 16000, block_size: int = 512, speed: float = 1.0):
        self.wav_path = Path(wav_path)
        self.sample_rate = sample_rate
        self.block_size = block_size
        self.speed = speed  # 1.0 untuk eksperimen latency. >1 hanya untuk debugging
        self.blocks: "queue.Queue[np.ndarray]" = queue.Queue()

    def start(self) -> None:
        """Baca WAV (resample ke 16 kHz mono jika perlu), kirim blok dengan jeda block_size / sample_rate."""
        raise NotImplementedError

    def stop(self) -> None:
        raise NotImplementedError
