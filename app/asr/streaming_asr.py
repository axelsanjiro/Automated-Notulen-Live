"""Streaming ASR dengan faster-whisper (FR-12, FR-13, FR-14, Bagian 8.4).

Strategi incremental re-decoding per utterance:
1. Selama SPEECH, setiap partial_step_s detik, transkripsi seluruh buffer utterance
   dengan beam 1 -> hipotesis partial.
2. LocalAgreement-2: longest common prefix dari dua hipotesis terakhir = committed,
   sisanya tentative.
3. Saat utterance selesai, decode sekali lagi dengan beam 5 -> final.
4. Jika ASR tertinggal, buang permintaan partial yang usang. Permintaan final tidak
   boleh dibuang.

initial_prompt = glosarium (config asr.glossary) + nama peserta terkalibrasi.
Filter halusinasi: buang hasil kosong, hanya tanda baca, atau frasa halusinasi umum
dengan avg_logprob rendah, dan catat ke log.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass
class AsrResult:
    utt_id: int
    committed: str
    tentative: str
    is_final: bool
    decode_s: float  # waktu decode, untuk RTF


def local_agreement(prev_words: list[str], cur_words: list[str]) -> int:
    """Panjang longest common prefix dua hipotesis (dalam kata)."""
    n = 0
    for a, b in zip(prev_words, cur_words):
        if a != b:
            break
        n += 1
    return n


class StreamingAsr:
    def __init__(self, cfg: dict, participant_names: list[str] | None = None):
        self.cfg = cfg  # bagian "asr" dari config
        self.participant_names = participant_names or []

    def load(self) -> None:
        """Muat WhisperModel(cfg.model, device=cfg.device, compute_type=cfg.compute_type)."""
        raise NotImplementedError

    def partial(self, utt_id: int, audio: np.ndarray) -> AsrResult:
        raise NotImplementedError

    def final(self, utt_id: int, audio: np.ndarray) -> AsrResult:
        raise NotImplementedError
