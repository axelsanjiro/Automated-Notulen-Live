"""Capture mikrofon secara streaming (FR-10, Bagian 8.1).

Tanggung jawab:
- Membuka sounddevice.InputStream 16 kHz mono float32 dengan blok 512 sampel (32 ms).
- Callback HANYA menyalin blok ke antrian. Jangan memproses apa pun di callback,
  karena itu menyebabkan audio drop (Bagian 7.2).
- Menyediakan antarmuka yang sama dengan ReplaySource supaya pipeline tidak perlu
  tahu asal audionya (FR-42).
"""

from __future__ import annotations

import queue

import numpy as np


class MicSource:
    def __init__(self, sample_rate: int = 16000, block_size: int = 512, device: int | str | None = None):
        self.sample_rate = sample_rate
        self.block_size = block_size
        self.device = device
        self.blocks: "queue.Queue[np.ndarray]" = queue.Queue()

    def start(self) -> None:
        """Mulai capture. Setiap blok float32 berukuran (block_size,) masuk ke self.blocks."""
        raise NotImplementedError

    def stop(self) -> None:
        raise NotImplementedError
