"""Kalibrasi suara peserta (FR-02 s.d. FR-05, Bagian 8.5).

Prosedur per peserta:
1. Rekam enroll_target_s detik. Simpan WAV asli ke data/enroll/<session_id>/<nama>.wav
   (dipakai lagi di eksperimen X2).
2. Ambil bagian berisi suara (VAD). Tolak jika rasio speech < enroll_min_speech_ratio.
3. Potong window enroll_window_s dengan hop enroll_hop_s.
4. Embedding ECAPA per window -> L2-normalize -> rata-rata -> L2-normalize = centroid.
5. Kualitas = rata-rata cosine similarity window ke centroid.

Tidak ada training neural network di sini. Hanya rata-rata vektor.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass
class SpeakerProfile:
    name: str
    centroid: np.ndarray  # (192,), sudah L2-normalized
    quality: float
    enroll_seconds: float


class SpeakerEncoder:
    """Pembungkus SpeechBrain ECAPA (speechbrain.inference.speaker.EncoderClassifier)."""

    def __init__(self, model_source: str = "speechbrain/spkrec-ecapa-voxceleb"):
        self.model_source = model_source

    def load(self) -> None:
        raise NotImplementedError

    def embed(self, audio: np.ndarray) -> np.ndarray:
        """Audio 16 kHz mono -> embedding (192,) yang sudah L2-normalized."""
        raise NotImplementedError


def enroll(name: str, audio: np.ndarray, encoder: SpeakerEncoder, cfg: dict) -> SpeakerProfile:
    raise NotImplementedError
