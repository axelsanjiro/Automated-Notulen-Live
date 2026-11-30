"""Kalibrasi suara peserta (FR-02 s.d. FR-05, Bagian 8.5).

Prosedur per peserta:
1. Rekam enroll_target_s detik. WAV asli disimpan (dipakai lagi di eksperimen X2).
2. Ambil bagian berisi suara (VAD). Tolak jika rasio speech < enroll_min_speech_ratio.
3. Potong window enroll_window_s dengan hop enroll_hop_s.
4. Embedding ECAPA per window -> L2-normalize -> rata-rata -> L2-normalize = centroid.
5. Kualitas = rata-rata cosine similarity window ke centroid.

Tidak ada training neural network di sini. Hanya rata-rata vektor.
"""

from __future__ import annotations

import json
import threading
import warnings
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from app.config import ROOT

SAMPLE_RATE = 16000


@dataclass
class SpeakerProfile:
    name: str
    centroid: np.ndarray  # (192,), sudah L2-normalized
    quality: float
    enroll_seconds: float  # durasi bicara (setelah VAD) yang dipakai
    n_windows: int = 0

    def save(self, profiles_dir: str | Path) -> Path:
        d = Path(profiles_dir)
        d.mkdir(parents=True, exist_ok=True)
        np.save(d / f"{self.name}.npy", self.centroid)
        meta = {"name": self.name, "quality": self.quality, "enroll_seconds": self.enroll_seconds,
                "n_windows": self.n_windows}
        (d / f"{self.name}.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
        return d / f"{self.name}.npy"

    @classmethod
    def load(cls, npy_path: str | Path) -> "SpeakerProfile":
        p = Path(npy_path)
        meta = json.loads(p.with_suffix(".json").read_text(encoding="utf-8"))
        return cls(meta["name"], np.load(p), meta["quality"], meta["enroll_seconds"], meta.get("n_windows", 0))


def l2norm(v: np.ndarray) -> np.ndarray:
    return v / (np.linalg.norm(v) + 1e-9)


class SpeakerEncoder:
    """Pembungkus SpeechBrain ECAPA-TDNN. Aman dipanggil dari beberapa thread (dikunci)."""

    def __init__(self, model_source: str = "speechbrain/spkrec-ecapa-voxceleb"):
        self.model_source = model_source
        self.model = None
        self._lock = threading.Lock()

    def load(self) -> None:
        from speechbrain.inference.speaker import EncoderClassifier
        from speechbrain.utils.fetching import LocalStrategy

        savedir = ROOT / "models" / self.model_source.split("/")[-1]
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            # COPY: Windows tanpa Developer Mode tidak bisa membuat symlink.
            self.model = EncoderClassifier.from_hparams(
                source=self.model_source, savedir=str(savedir),
                run_opts={"device": "cpu"}, local_strategy=LocalStrategy.COPY)

    def embed(self, audio: np.ndarray) -> np.ndarray:
        """Audio 16 kHz mono float32 -> embedding (192,) yang sudah L2-normalized."""
        import torch

        with self._lock, torch.no_grad():
            emb = self.model.encode_batch(torch.from_numpy(audio.astype(np.float32)).unsqueeze(0))
        return l2norm(emb.squeeze().cpu().numpy())


def speech_only(audio: np.ndarray, vad_cfg: dict) -> np.ndarray:
    """Gabungkan semua bagian berisi suara (memakai segmenter VAD yang sama dengan pipeline)."""
    from app.vad.segmenter import BLOCK, UtteranceSegmenter

    seg = UtteranceSegmenter({**vad_cfg, "max_utterance_s": 3600})
    parts: list[np.ndarray] = []
    n = len(audio) // BLOCK * BLOCK
    for i in range(0, n, BLOCK):
        for kind, utt in seg.process_block(audio[i:i + BLOCK]):
            if kind == "end":
                parts.append(utt.audio)
    for _, utt in seg.flush():
        parts.append(utt.audio)
    return np.concatenate(parts) if parts else np.zeros(0, dtype=np.float32)


class EnrollmentError(ValueError):
    pass


def enroll(name: str, audio: np.ndarray, encoder: SpeakerEncoder, speaker_cfg: dict, vad_cfg: dict,
           max_seconds: float | None = None) -> SpeakerProfile:
    """Buat profil suara dari rekaman kalibrasi.

    max_seconds: pakai hanya N detik pertama rekaman (untuk eksperimen X2: 5/15/30 s).
    """
    if max_seconds is not None:
        audio = audio[: int(max_seconds * SAMPLE_RATE)]
    total_s = len(audio) / SAMPLE_RATE
    speech = speech_only(audio, vad_cfg)
    speech_s = len(speech) / SAMPLE_RATE
    ratio = speech_s / total_s if total_s else 0.0
    if ratio < speaker_cfg["enroll_min_speech_ratio"]:
        raise EnrollmentError(
            f"Suara terlalu sedikit: {speech_s:.1f} s bicara dari {total_s:.1f} s rekaman ({ratio:.0%}). "
            f"Bicara terus selama kalibrasi.")

    win = int(speaker_cfg["enroll_window_s"] * SAMPLE_RATE)
    hop = int(speaker_cfg["enroll_hop_s"] * SAMPLE_RATE)
    if len(speech) < win:
        windows = [speech]
    else:
        windows = [speech[i:i + win] for i in range(0, len(speech) - win + 1, hop)]
    embs = np.stack([encoder.embed(w) for w in windows])
    centroid = l2norm(embs.mean(axis=0))
    quality = float(np.mean(embs @ centroid))
    return SpeakerProfile(name, centroid, round(quality, 3), round(speech_s, 2), len(windows))


def similar_pairs(profiles: list[SpeakerProfile], threshold: float) -> list[tuple[str, str, float]]:
    """Pasangan profil yang terlalu mirip (FR-04)."""
    out = []
    for i, a in enumerate(profiles):
        for b in profiles[i + 1:]:
            s = float(a.centroid @ b.centroid)
            if s >= threshold:
                out.append((a.name, b.name, round(s, 3)))
    return out
