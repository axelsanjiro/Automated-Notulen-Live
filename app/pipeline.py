"""Pipeline real-time: sumber audio -> VAD/segmenter -> streaming ASR -> event (Bagian 7.2).

Thread:
- "processing": ambil blok dari sumber audio, simpan ke recorder, jalankan VAD,
  dan kirim permintaan partial/final ke worker ASR.
- "asr": kerjakan permintaan final lebih dulu (tidak pernah dibuang), lalu
  partial terbaru. Partial yang sudah usang langsung diganti yang baru.

Semua event dikirim lewat callback `emit(event: dict)` (WebSocket, terminal,
recorder). Waktu:
- jam audio  : detik sejak sesi mulai, dihitung dari jumlah sampel
- t0         : wall-clock saat jam audio = 0
- latency_s  : emitted_at - (t0 + posisi audio terakhir yang tercakup di teks)
"""

from __future__ import annotations

import collections
import threading
import time
from dataclasses import dataclass
from typing import Callable

import numpy as np

from app.asr.streaming_asr import StreamingAsr
from app.recorder import SessionRecorder
from app.vad.segmenter import SAMPLE_RATE, UtteranceSegmenter


@dataclass
class _Job:
    kind: str            # "partial" | "final"
    utt_id: int
    audio: np.ndarray
    audio_start: float
    speech_onset: float
    audio_upto: float    # partial: akhir buffer. final: akhir bicara
    forced: bool = False # final karena dipotong paksa (max_utterance_s, pause, stop)


class Pipeline:
    def __init__(self, cfg: dict, source, emit: Callable[[dict], None],
                 recorder: SessionRecorder | None = None, asr: StreamingAsr | None = None):
        self.cfg = cfg
        self.source = source
        self._emit_external = emit
        self.recorder = recorder
        self.asr = asr or StreamingAsr(cfg["asr"])
        self.segmenter: UtteranceSegmenter | None = None

        self.t0: float | None = None
        self.state = "idle"
        self.last_latency_s: float | None = None
        self.total_decode_s = 0.0

        self._cond = threading.Condition()
        self._finals: collections.deque[_Job] = collections.deque()
        self._partial: _Job | None = None
        self._finalized: set[int] = set()
        self._last_partial_req: dict[int, float] = {}
        self._input_done = False
        self._paused = threading.Event()
        self._threads: list[threading.Thread] = []

    # ---------------------------------------------------------------- lifecycle
    def load(self) -> None:
        """Muat model (lambat, sekali saja sebelum start)."""
        if self.asr.model is None:
            self.asr.load()
        self.segmenter = UtteranceSegmenter(self.cfg["vad"])

    def start(self) -> None:
        if self.segmenter is None:
            self.load()
        self.asr._states.clear()  # utt_id dimulai dari 1 lagi di setiap sesi
        self._threads = [
            threading.Thread(target=self._asr_loop, daemon=True, name="asr"),
            threading.Thread(target=self._processing_loop, daemon=True, name="processing"),
        ]
        for t in self._threads:
            t.start()
        self.source.start()
        self._set_state("listening")

    def stop(self) -> None:
        """Hentikan sumber audio. Utterance yang masih terbuka tetap difinalkan."""
        self.source.stop()

    def pause(self) -> None:
        """Berhenti memproses audio. Utterance yang sedang berjalan difinalkan."""
        self._paused.set()

    def resume(self) -> None:
        self._paused.clear()
        self._set_state("listening")

    @property
    def paused(self) -> bool:
        return self._paused.is_set()

    def join(self, timeout: float | None = None) -> None:
        for t in self._threads:
            t.join(timeout)

    @property
    def audio_seconds(self) -> float:
        return self.segmenter.now if self.segmenter else 0.0

    # ---------------------------------------------------------------- events
    def _emit(self, event: dict) -> None:
        if self.recorder is not None:
            self.recorder.write_event(event)
        self._emit_external(event)

    def _set_state(self, state: str) -> None:
        self.state = state
        audio_s = self.audio_seconds
        self._emit({
            "type": "status",
            "state": state,
            "last_latency_s": self.last_latency_s,
            "rtf": round(self.total_decode_s / audio_s, 3) if audio_s > 0 else None,
            "audio_s": round(audio_s, 2),
            "emitted_at": time.time(),
        })

    # ---------------------------------------------------------------- processing thread
    def _processing_loop(self) -> None:
        step = self.cfg["asr"]["partial_step_s"]
        try:
            while True:
                block = self.source.blocks.get()
                if block is None:
                    break
                if self.t0 is None:
                    self.t0 = time.time() - len(block) / SAMPLE_RATE
                if self._paused.is_set():
                    # Audio saat pause dibuang. Geser t0 supaya jam audio tetap selaras dengan wall-clock.
                    self.t0 += len(block) / SAMPLE_RATE
                    if self.state != "paused":
                        for _, utt in self.segmenter.flush():
                            self._submit(_Job("final", utt.utt_id, utt.audio, utt.audio_start,
                                              utt.speech_onset, utt.audio_end, forced=True))
                        self._set_state("paused")
                    continue
                if self.recorder is not None:
                    self.recorder.write_audio(block)

                for kind, utt in self.segmenter.process_block(block):
                    if kind == "start":
                        self._last_partial_req[utt.utt_id] = self.segmenter.now
                        self._set_state("speech")
                    elif kind == "update":
                        if self.segmenter.now - self._last_partial_req.get(utt.utt_id, 0.0) >= step:
                            self._last_partial_req[utt.utt_id] = self.segmenter.now
                            self._submit(_Job("partial", utt.utt_id, utt.audio, utt.audio_start,
                                              utt.speech_onset, utt.audio_upto))
                    elif kind == "end":
                        self._submit(_Job("final", utt.utt_id, utt.audio, utt.audio_start,
                                          utt.speech_onset, utt.audio_end, forced=utt.forced_cut))
                        self._last_partial_req.pop(utt.utt_id, None)
                        if self.segmenter.state == "silence":
                            self._set_state("listening")
            for _, utt in self.segmenter.flush():
                self._submit(_Job("final", utt.utt_id, utt.audio, utt.audio_start,
                                  utt.speech_onset, utt.audio_end, forced=True))
        finally:
            with self._cond:
                self._input_done = True
                self._cond.notify_all()

    def _submit(self, job: _Job) -> None:
        with self._cond:
            if job.kind == "final":
                self._finals.append(job)
                self._finalized.add(job.utt_id)
                if self._partial is not None and self._partial.utt_id == job.utt_id:
                    self._partial = None
            else:
                self._partial = job  # ganti partial usang
            self._cond.notify_all()

    # ---------------------------------------------------------------- ASR thread
    def _asr_loop(self) -> None:
        while True:
            with self._cond:
                while not self._finals and self._partial is None and not self._input_done:
                    self._cond.wait()
                if self._finals:
                    job = self._finals.popleft()
                elif self._partial is not None:
                    job, self._partial = self._partial, None
                    if job.utt_id in self._finalized:
                        continue
                else:
                    break  # input selesai dan tidak ada pekerjaan tersisa

            if job.kind == "final":
                self._run_final(job)
            else:
                self._run_partial(job)

        self._set_state("stopped")
        if self.recorder is not None:
            self.recorder.close()

    def _latency(self, audio_pos: float) -> tuple[float, float]:
        now = time.time()
        return now, round(now - (self.t0 + audio_pos), 3)

    def _run_partial(self, job: _Job) -> None:
        res = self.asr.partial(job.utt_id, job.audio)
        self.total_decode_s += res.decode_s
        if job.utt_id in self._finalized:  # final menyusul selama decode partial
            return
        emitted_at, latency = self._latency(job.audio_upto)
        self.last_latency_s = latency
        self._emit({
            "type": "partial", "utt_id": job.utt_id,
            "speaker": None, "speaker_conf": None, "speaker_final": False,
            "committed": res.committed, "tentative": res.tentative,
            "audio_start": round(job.audio_start, 3), "speech_onset": round(job.speech_onset, 3),
            "audio_upto": round(job.audio_upto, 3),
            "decode_s": round(res.decode_s, 3), "latency_s": latency, "emitted_at": emitted_at,
        })

    def _run_final(self, job: _Job) -> None:
        res = self.asr.final(job.utt_id, job.audio)
        self.total_decode_s += res.decode_s
        emitted_at, latency = self._latency(job.audio_upto)
        self.last_latency_s = latency
        self._emit({
            "type": "final", "utt_id": job.utt_id,
            "speaker": None, "speaker_conf": None,
            "text": res.committed,
            "audio_start": round(job.audio_start, 3), "speech_onset": round(job.speech_onset, 3),
            "audio_end": round(job.audio_upto, 3),
            "decode_s": round(res.decode_s, 3), "latency_s": latency, "emitted_at": emitted_at,
            "dropped_reason": res.dropped_reason, "forced_cut": job.forced,
            "avg_logprob": None if res.avg_logprob is None else round(res.avg_logprob, 3),
            "no_speech_prob": None if res.no_speech_prob is None else round(res.no_speech_prob, 3),
        })
        self._set_state(self.state)  # kirim ulang status dengan latency dan RTF terbaru
