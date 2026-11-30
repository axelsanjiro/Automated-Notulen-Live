"""Menggabungkan hasil ASR dan speaker ID menjadi event untuk UI (Bagian 7.3, 8.7).

- Gabung berdasarkan utt_id, urutkan berdasarkan audio_start.
- Hasil dari worker ASR dan speaker bisa datang tidak berurutan.
- Format event (dikirim lewat WebSocket dan ditulis ke log JSONL):
    {"type": "partial", "utt_id", "speaker", "speaker_conf", "speaker_final",
     "committed", "tentative", "audio_start", "emitted_at"}
    {"type": "final", "utt_id", "speaker", "speaker_conf", "text",
     "audio_start", "audio_end", "emitted_at"}
    {"type": "status", "state", "last_latency_s", "rtf"}
"""

from __future__ import annotations


class TranscriptManager:
    def __init__(self, emit):
        self.emit = emit  # callable(event: dict) -> None, misalnya kirim ke WebSocket + recorder

    def on_asr(self, result) -> None:
        raise NotImplementedError

    def on_speaker(self, utt_id: int, decision) -> None:
        raise NotImplementedError
