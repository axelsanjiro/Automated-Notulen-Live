"""Identifikasi pembicara per utterance (FR-20 s.d. FR-23, Bagian 8.6).

label = nama[best] jika s_best >= threshold dan (s_best - s_kedua) >= margin
        "Unknown"  jika tidak

- Label sementara setelah >= provisional_min_s detik bicara, label final saat utterance selesai.
- Utterance < short_utterance_s terlalu pendek untuk embedding yang stabil: warisi label
  utterance sebelumnya jika jedanya pendek, atau "Unknown".
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from app.speaker.enroll import SpeakerProfile

UNKNOWN = "Unknown"


@dataclass
class SpeakerDecision:
    label: str
    score: float                       # cosine similarity kandidat terbaik
    scores: dict[str, float] = field(default_factory=dict)
    is_final: bool = False
    reason: str = "match"              # match | below_threshold | low_margin | inherited | too_short | no_profiles


def decide(embedding: np.ndarray, profiles: list[SpeakerProfile], threshold: float, margin: float,
           is_final: bool) -> SpeakerDecision:
    """Pilih profil paling mirip. Embedding dan centroid sudah L2-normalized, jadi cosine = dot product."""
    if not profiles:
        return SpeakerDecision(UNKNOWN, 0.0, {}, is_final, "no_profiles")
    scores = {p.name: round(float(np.dot(embedding, p.centroid)), 3) for p in profiles}
    ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    best_name, best = ranked[0]
    second = ranked[1][1] if len(ranked) > 1 else -1.0
    if best < threshold:
        return SpeakerDecision(UNKNOWN, best, scores, is_final, "below_threshold")
    if best - second < margin:
        return SpeakerDecision(UNKNOWN, best, scores, is_final, "low_margin")
    return SpeakerDecision(best_name, best, scores, is_final, "match")
