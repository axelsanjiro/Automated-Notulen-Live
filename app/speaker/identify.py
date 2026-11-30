"""Identifikasi pembicara per utterance (FR-20 s.d. FR-23, Bagian 8.6).

label = nama[best] jika s_best >= threshold dan (s_best - s_kedua) >= margin
        "Unknown"  jika tidak

- Label sementara setelah >= provisional_min_s detik bicara, label final saat utterance selesai.
- Utterance < short_utterance_s: warisi label sebelumnya jika jedanya pendek, atau "Unknown".
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from app.speaker.enroll import SpeakerProfile

UNKNOWN = "Unknown"


@dataclass
class SpeakerDecision:
    label: str
    score: float           # cosine similarity kandidat terbaik
    scores: dict[str, float]
    is_final: bool


def decide(embedding: np.ndarray, profiles: list[SpeakerProfile], threshold: float, margin: float,
           is_final: bool) -> SpeakerDecision:
    """Pilih profil paling mirip. Embedding dan centroid sudah L2-normalized, jadi cosine = dot product."""
    if not profiles:
        return SpeakerDecision(UNKNOWN, 0.0, {}, is_final)
    scores = {p.name: float(np.dot(embedding, p.centroid)) for p in profiles}
    ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    best_name, best = ranked[0]
    second = ranked[1][1] if len(ranked) > 1 else -1.0
    label = best_name if best >= threshold and (best - second) >= margin else UNKNOWN
    return SpeakerDecision(label, best, scores, is_final)
