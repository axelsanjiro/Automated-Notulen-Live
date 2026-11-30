"""Streaming ASR dengan faster-whisper (FR-12, FR-13, FR-14, Bagian 8.4).

Strategi incremental re-decoding per utterance:
1. Selama bicara, setiap partial_step_s detik, seluruh buffer utterance
   ditranskripsi dengan beam 1 -> hipotesis partial.
2. LocalAgreement-2: kata yang sama di dua hipotesis terakhir (longest common
   prefix) menjadi committed dan tidak berubah lagi. Sisanya tentative.
3. Saat utterance selesai, decode sekali lagi dengan beam 5 -> final.

Two-pass: partial memakai model kecil yang cepat (asr.model), final memakai model
yang lebih akurat (asr.final_model). Partial hanya preview, teks notulen berasal dari final.

initial_prompt = glosarium (asr.glossary) + nama peserta.
Filter halusinasi: hasil final dibuang jika kosong, hanya tanda baca, atau
diprediksi tidak berisi bicara dengan confidence rendah. Alasannya dicatat.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field

import numpy as np

# Frasa yang sering muncul sebagai halusinasi Whisper pada hening/noise.
HALLUCINATION_PHRASES = {
    "terima kasih", "terima kasih telah menonton", "terima kasih sudah menonton",
    "thank you", "thanks for watching", "subscribe", "sampai jumpa",
}


def _norm_word(w: str) -> str:
    return re.sub(r"[^\w]", "", w.lower())


def local_agreement(prev_words: list[str], cur_words: list[str]) -> int:
    """Panjang longest common prefix dua hipotesis (dalam kata, abaikan kapital dan tanda baca)."""
    n = 0
    for a, b in zip(prev_words, cur_words):
        if _norm_word(a) != _norm_word(b):
            break
        n += 1
    return n


@dataclass
class AsrResult:
    utt_id: int
    committed: str
    tentative: str
    is_final: bool
    decode_s: float
    audio_s: float                 # durasi audio yang didecode, untuk RTF
    dropped_reason: str | None = None
    avg_logprob: float | None = None
    no_speech_prob: float | None = None
    model_name: str | None = None
    temperature: float | None = None  # temperature yang akhirnya dipakai (> 0 berarti terjadi fallback)

    @property
    def text(self) -> str:
        return (self.committed + " " + self.tentative).strip()


@dataclass
class _UttState:
    prev_words: list[str] = field(default_factory=list)
    committed_words: list[str] = field(default_factory=list)


class StreamingAsr:
    def __init__(self, cfg: dict, participant_names: list[str] | None = None):
        self.cfg = cfg
        self.participant_names = participant_names or []
        self.model = None
        self.final_model = None
        self._states: dict[int, _UttState] = {}

    @property
    def initial_prompt(self) -> str | None:
        terms = list(self.participant_names) + list(self.cfg.get("glossary") or [])
        if not terms:
            return None
        return "Rapat organisasi. " + ", ".join(terms) + "."

    @property
    def final_model_name(self) -> str:
        return self.cfg.get("final_model") or self.cfg["model"]

    def load(self) -> None:
        from faster_whisper import WhisperModel

        def make(name: str):
            return WhisperModel(name, device=self.cfg["device"], compute_type=self.cfg["compute_type"],
                                cpu_threads=self.cfg.get("cpu_threads", 0))

        self.model = make(self.cfg["model"])
        self.final_model = self.model if self.final_model_name == self.cfg["model"] else make(self.final_model_name)
        # Warm-up supaya decode pertama saat sesi tidak lebih lambat dari biasanya.
        silence = np.zeros(16000, dtype=np.float32)
        self._decode(silence, beam=1)
        if self.final_model is not self.model:
            self._decode(silence, beam=1, model=self.final_model)

    def _decode(self, audio: np.ndarray, beam: int, model=None, temperatures=None):
        segments, _ = (model or self.model).transcribe(
            audio,
            temperature=list(temperatures if temperatures is not None else [0.0]),
            language=self.cfg["language"],
            beam_size=beam,
            condition_on_previous_text=self.cfg.get("condition_on_previous_text", False),
            no_speech_threshold=self.cfg.get("no_speech_threshold", 0.6),
            vad_filter=False,
            without_timestamps=self.cfg.get("without_timestamps", False),
            initial_prompt=self.initial_prompt,
        )
        return list(segments)  # generator: decode benar-benar terjadi di sini

    def partial(self, utt_id: int, audio: np.ndarray) -> AsrResult:
        t0 = time.perf_counter()
        segments = self._decode(audio, beam=self.cfg["partial_beam_size"],
                                temperatures=self.cfg.get("partial_temperatures", [0.0]))
        decode_s = time.perf_counter() - t0
        words = " ".join(s.text.strip() for s in segments).split()

        st = self._states.setdefault(utt_id, _UttState())
        agreed = local_agreement(st.prev_words, words)
        if agreed > len(st.committed_words):
            st.committed_words = words[:agreed]
        st.prev_words = words

        # Committed tidak pernah ditarik kembali. Tentative = sisa hipotesis terbaru setelah committed.
        tentative = words[len(st.committed_words):]
        return AsrResult(utt_id, " ".join(st.committed_words), " ".join(tentative), False,
                         decode_s, len(audio) / 16000)

    def final(self, utt_id: int, audio: np.ndarray, use_fast_model: bool = False) -> AsrResult:
        """use_fast_model: pakai model partial (utterance pendek atau antrean menumpuk)."""
        model = self.model if use_fast_model else self.final_model
        model_name = self.cfg["model"] if use_fast_model else self.final_model_name
        t0 = time.perf_counter()
        segments = self._decode(audio, beam=self.cfg["final_beam_size"], model=model,
                                temperatures=self.cfg.get("final_temperatures", [0.0, 0.4]))
        decode_s = time.perf_counter() - t0
        self._states.pop(utt_id, None)

        text = " ".join(s.text.strip() for s in segments).strip()
        avg_logprob = float(np.mean([s.avg_logprob for s in segments])) if segments else None
        no_speech = float(np.max([s.no_speech_prob for s in segments])) if segments else None
        reason = self._hallucination_reason(text, avg_logprob, no_speech)
        return AsrResult(utt_id, "" if reason else text, "", True, decode_s, len(audio) / 16000,
                         dropped_reason=reason, avg_logprob=avg_logprob, no_speech_prob=no_speech,
                         model_name=model_name,
                         temperature=max((s.temperature for s in segments), default=None))

    def _hallucination_reason(self, text: str, avg_logprob: float | None, no_speech: float | None) -> str | None:
        core = re.sub(r"[^\w\s]", "", text.lower()).strip()
        if not core:
            return "empty"
        if no_speech is not None and avg_logprob is not None and no_speech > 0.6 and avg_logprob < -1.0:
            return "no_speech"
        if core in HALLUCINATION_PHRASES and (avg_logprob is None or avg_logprob < -0.5):
            return "known_hallucination"
        return None
