"""Silero VAD + state machine segmentasi utterance (FR-11, Bagian 8.3).

SILENCE -> SPEECH  jika prob >= threshold_on selama >= min_speech_ms
SPEECH  -> SILENCE jika prob <  threshold_off selama >= min_silence_ms  (utterance selesai)
SPEECH  -> potong paksa jika durasi >= max_utterance_s, lalu langsung mulai utterance baru

Waktu dihitung dari jumlah sampel sejak sesi dimulai (jam audio). Audio sebelum
titik deteksi (pre_roll_ms) ikut dimasukkan supaya awal kata tidak hilang.
"""

from __future__ import annotations

import collections
import warnings
from dataclasses import dataclass, field

import numpy as np

SAMPLE_RATE = 16000
BLOCK = 512  # Silero VAD v5+ pada 16 kHz butuh tepat 512 sampel per frame


@dataclass
class Utterance:
    utt_id: int
    audio_start: float                      # detik, jam audio (termasuk pre-roll)
    blocks: list[np.ndarray] = field(default_factory=list)
    speech_onset: float = 0.0               # perkiraan awal bicara (tanpa pre-roll), untuk latency
    audio_end: float | None = None          # akhir bicara terakhir (tanpa hening penutup)
    forced_cut: bool = False

    @property
    def audio(self) -> np.ndarray:
        return np.concatenate(self.blocks) if self.blocks else np.zeros(0, dtype=np.float32)

    @property
    def duration(self) -> float:
        return sum(len(b) for b in self.blocks) / SAMPLE_RATE

    @property
    def audio_upto(self) -> float:
        """Posisi akhir audio yang sudah masuk buffer (jam audio)."""
        return self.audio_start + self.duration


class SileroVad:
    """Probabilitas suara per frame 32 ms."""

    def __init__(self):
        import torch
        from silero_vad import load_silero_vad

        self._torch = torch
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            self.model = load_silero_vad()
        torch.set_num_threads(1)  # VAD kecil. Sisakan core CPU untuk Whisper

    def reset(self) -> None:
        self.model.reset_states()

    def __call__(self, block: np.ndarray) -> float:
        with self._torch.no_grad():
            return float(self.model(self._torch.from_numpy(block), SAMPLE_RATE))


class UtteranceSegmenter:
    """Terima blok 32 ms, keluarkan event ("start" | "update" | "end", Utterance)."""

    def __init__(self, cfg: dict, vad: SileroVad | None = None):
        self.on = cfg["threshold_on"]
        self.off = cfg["threshold_off"]
        block_ms = BLOCK / SAMPLE_RATE * 1000
        self.min_speech_blocks = max(1, round(cfg["min_speech_ms"] / block_ms))
        self.min_silence_blocks = max(1, round(cfg["min_silence_ms"] / block_ms))
        self.pre_roll_blocks = max(0, round(cfg["pre_roll_ms"] / block_ms))
        self.max_utt_s = cfg["max_utterance_s"]
        self.trailing_keep_blocks = max(1, round(200 / block_ms))  # sisakan 200 ms hening di akhir

        self.vad = vad or SileroVad()
        self.vad.reset()
        self.samples_seen = 0
        self.next_id = 1
        self.state = "silence"
        self.current: Utterance | None = None
        self.last_prob = 0.0
        self._history: collections.deque[np.ndarray] = collections.deque(maxlen=self.pre_roll_blocks + self.min_speech_blocks)
        self._speech_run = 0
        self._silence_run = 0

    @property
    def now(self) -> float:
        return self.samples_seen / SAMPLE_RATE

    def _start_utterance(self, blocks: list[np.ndarray], start_time: float, onset: float) -> Utterance:
        utt = Utterance(utt_id=self.next_id, audio_start=max(0.0, start_time), blocks=list(blocks),
                        speech_onset=max(0.0, onset))
        self.next_id += 1
        self.current = utt
        self.state = "speech"
        self._silence_run = 0
        return utt

    def _end_utterance(self, forced: bool) -> Utterance:
        utt = self.current
        assert utt is not None
        if not forced and self._silence_run > self.trailing_keep_blocks:
            drop = self._silence_run - self.trailing_keep_blocks
            utt.blocks = utt.blocks[:-drop]
        utt.audio_end = self.now - (self._silence_run * BLOCK / SAMPLE_RATE if not forced else 0.0)
        utt.forced_cut = forced
        self.current = None
        self.state = "silence"
        self._speech_run = 0
        self._silence_run = 0
        self._history.clear()
        return utt

    def process_block(self, block: np.ndarray) -> list[tuple[str, Utterance]]:
        prob = self.vad(block)
        self.last_prob = prob
        self.samples_seen += len(block)
        events: list[tuple[str, Utterance]] = []

        if self.state == "silence":
            self._history.append(block)
            self._speech_run = self._speech_run + 1 if prob >= self.on else 0
            if self._speech_run >= self.min_speech_blocks:
                blocks = list(self._history)
                start = self.now - len(blocks) * BLOCK / SAMPLE_RATE
                onset = self.now - self.min_speech_blocks * BLOCK / SAMPLE_RATE
                events.append(("start", self._start_utterance(blocks, start, onset)))
                events.append(("update", self.current))
            return events

        # state == "speech"
        utt = self.current
        assert utt is not None
        utt.blocks.append(block)
        self._silence_run = self._silence_run + 1 if prob < self.off else 0

        if self._silence_run >= self.min_silence_blocks:
            events.append(("end", self._end_utterance(forced=False)))
        elif utt.duration >= self.max_utt_s:
            events.append(("end", self._end_utterance(forced=True)))
            events.append(("start", self._start_utterance([], self.now, self.now)))
        else:
            events.append(("update", utt))
        return events

    def flush(self) -> list[tuple[str, Utterance]]:
        """Tutup utterance yang masih terbuka (dipanggil saat sesi dihentikan)."""
        if self.current is None:
            return []
        return [("end", self._end_utterance(forced=True))]
