"""Audio dari mikrofon browser lewat WebSocket.

Dipakai saat app diakses dari laptop lain (misalnya lewat ngrok). Browser
merekam dengan getUserMedia, mengubah ke 16 kHz mono PCM int16, lalu mengirim
potongan biner lewat WebSocket. Kelas ini memotong ulang aliran itu menjadi
blok 512 sampel float32, sehingga antarmukanya sama dengan MicSource dan
ReplaySource: start(), stop(), dan antrian `blocks` yang diakhiri None.
"""

from __future__ import annotations

import queue
import threading

import numpy as np


class BrowserSource:
    def __init__(self, sample_rate: int = 16000, block_size: int = 512):
        self.sample_rate = sample_rate
        self.block_size = block_size
        self.blocks: "queue.Queue[np.ndarray | None]" = queue.Queue()
        self.received_samples = 0
        self._buf = np.zeros(0, dtype=np.float32)
        self._lock = threading.Lock()
        self._stopped = False

    def start(self) -> None:
        pass  # audio datang dari push()

    def push(self, data: bytes) -> None:
        """Terima PCM int16 little-endian 16 kHz mono dari browser."""
        if len(data) % 2:
            data = data[:-1]
        samples = np.frombuffer(data, dtype="<i2").astype(np.float32) / 32768.0
        with self._lock:
            if self._stopped:
                return
            self.received_samples += len(samples)
            self._buf = np.concatenate([self._buf, samples])
            while len(self._buf) >= self.block_size:
                self.blocks.put(self._buf[:self.block_size].copy())
                self._buf = self._buf[self.block_size:]

    def stop(self) -> None:
        with self._lock:
            if self._stopped:
                return
            self._stopped = True
            if len(self._buf):
                self.blocks.put(np.pad(self._buf, (0, self.block_size - len(self._buf))))
                self._buf = np.zeros(0, dtype=np.float32)
        self.blocks.put(None)
