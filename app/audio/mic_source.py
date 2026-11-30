"""Capture mikrofon secara streaming (FR-10, Bagian 8.1).

- sounddevice.InputStream 16 kHz mono float32, blok 512 sampel (32 ms).
- Callback HANYA menyalin blok ke antrian. Pemrosesan di callback menyebabkan
  audio drop (Bagian 7.2).
- Antarmuka sama dengan ReplaySource: start(), stop(), dan antrian `blocks`
  yang berisi np.ndarray (block_size,) float32, diakhiri None saat berhenti.
"""

from __future__ import annotations

import queue

import numpy as np


class MicSource:
    def __init__(self, sample_rate: int = 16000, block_size: int = 512, device: int | str | None = None):
        self.sample_rate = sample_rate
        self.block_size = block_size
        self.device = device
        self.blocks: "queue.Queue[np.ndarray | None]" = queue.Queue()
        self.overflows = 0
        self._stream = None

    def _callback(self, indata, frames, time_info, status) -> None:
        if status.input_overflow:
            self.overflows += 1
        self.blocks.put(indata[:, 0].copy())

    def start(self) -> None:
        import sounddevice as sd

        self._stream = sd.InputStream(
            samplerate=self.sample_rate,
            blocksize=self.block_size,
            channels=1,
            dtype="float32",
            device=self.device,
            callback=self._callback,
        )
        self._stream.start()

    def stop(self) -> None:
        if self._stream is not None:
            self._stream.stop()
            self._stream.close()
            self._stream = None
        self.blocks.put(None)
