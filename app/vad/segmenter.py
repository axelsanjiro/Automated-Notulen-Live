"""Silero VAD + state machine segmentasi utterance (FR-11, Bagian 8.3).

SILENCE -> SPEECH  jika prob >= threshold_on selama >= min_speech_ms
SPEECH  -> SILENCE jika prob <  threshold_off selama >= min_silence_ms  (utterance FINAL)
SPEECH  -> potong paksa jika durasi >= max_utterance_s

Output ke pipeline:
- utterance_started(utt_id, audio_start)
- utterance_audio(utt_id, buffer_so_far)   -> dipakai ASR partial dan speaker sementara
- utterance_ended(utt_id, buffer, audio_start, audio_end)

audio_start / audio_end dihitung dari jumlah sampel sejak sesi dimulai (jam audio),
termasuk pre_roll_ms supaya awal kata tidak hilang.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np


@dataclass
class Utterance:
    utt_id: int
    audio_start: float
    audio: list[np.ndarray] = field(default_factory=list)
    audio_end: float | None = None


class UtteranceSegmenter:
    def __init__(self, cfg: dict):
        self.cfg = cfg  # bagian "vad" dari config

    def process_block(self, block: np.ndarray) -> list[tuple[str, Utterance]]:
        """Terima satu blok 32 ms, kembalikan daftar event (nama_event, utterance)."""
        raise NotImplementedError
