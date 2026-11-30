"""Pipeline real-time: sumber audio -> VAD/segmenter -> streaming ASR + speaker ID -> event (Bagian 7.2).

Thread:
- "processing" : ambil blok dari sumber audio, simpan ke recorder, jalankan VAD,
                 lalu kirim pekerjaan ke worker ASR dan speaker.
- "asr-final"  : kerjakan final berurutan (tidak pernah dibuang), dengan model final.
- "asr-partial": kerjakan partial terbaru saja, dengan model partial. Partial usang
                 langsung diganti yang baru. Dua worker terpisah supaya final tidak menunggu partial.
- "speaker"    : embedding ECAPA + pencocokan profil. Label sementara setelah
                 provisional_min_s detik bicara, label final saat utterance selesai.

Event dikirim lewat callback `emit(event: dict)` (WebSocket, terminal, recorder):
  partial / final  -> teks (dari worker ASR)
  speaker          -> label pembicara per utterance (dari worker speaker)
  status           -> state, latency, RTF
Teks dan label digabung berdasarkan utt_id di sisi penerima (UI, script evaluasi).

Waktu:
- jam audio : detik sejak sesi mulai, dihitung dari jumlah sampel
- t0        : wall-clock saat jam audio = 0
- latency_s : emitted_at - (t0 + posisi audio acuan). Acuan teks = audio terakhir yang
              tercakup. Acuan label speaker = awal bicara.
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
from app.speaker.enroll import SpeakerEncoder, SpeakerProfile
from app.speaker.identify import UNKNOWN, SpeakerDecision, decide
from app.vad.segmenter import SAMPLE_RATE, Utterance, UtteranceSegmenter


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
                 recorder: SessionRecorder | None = None, asr: StreamingAsr | None = None,
                 encoder: SpeakerEncoder | None = None, profiles: list[SpeakerProfile] | None = None):
        self.cfg = cfg
        self.source = source
        self._emit_external = emit
        self.recorder = recorder
        self.asr = asr or StreamingAsr(cfg["asr"])
        self.encoder = encoder
        self.profiles = list(profiles or [])
        self.segmenter: UtteranceSegmenter | None = None

        self.t0: float | None = None
        self.state = "idle"
        self.last_latency_s: float | None = None
        self.total_decode_s = 0.0

        self._cond = threading.Condition()
        self._finals: collections.deque[_Job] = collections.deque()
        self._partial: _Job | None = None
        self._spk_jobs: collections.deque[_Job] = collections.deque()
        self._finalized: set[int] = set()       # final sudah diminta
        self._provisional_sent: set[int] = set()
        self._last_partial_req: dict[int, float] = {}
        self._last_speaker: tuple[str, float] | None = None  # (label final yakin terakhir, akhir bicara)
        self._pending: tuple[_Job, SpeakerDecision, tuple[str, float] | None] | None = None
        self._input_done = False
        self._paused = threading.Event()
        self._decode_lock = threading.Lock()
        self._workers: list[threading.Thread] = []
        self._threads: list[threading.Thread] = []

    @property
    def speaker_enabled(self) -> bool:
        return self.encoder is not None and bool(self.profiles)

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
        self.asr.participant_names = [p.name for p in self.profiles]  # nama peserta masuk initial_prompt
        self._workers = [threading.Thread(target=self._partial_loop, daemon=True, name="asr-partial")]
        if self.speaker_enabled:
            self._workers.append(threading.Thread(target=self._speaker_loop, daemon=True, name="speaker"))
        self._threads = self._workers + [
            threading.Thread(target=self._final_loop, daemon=True, name="asr-final"),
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

    @property
    def running(self) -> bool:
        return any(t.is_alive() for t in self._threads)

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
    def _job(self, kind: str, utt: Utterance, upto: float, forced: bool = False) -> _Job:
        return _Job(kind, utt.utt_id, utt.audio, utt.audio_start, utt.speech_onset, upto, forced)

    def _finish(self, utt: Utterance, forced: bool) -> None:
        job = self._job("final", utt, utt.audio_end, forced)
        with self._cond:
            self._finals.append(job)
            self._finalized.add(utt.utt_id)
            if self._partial is not None and self._partial.utt_id == utt.utt_id:
                self._partial = None
            if self.speaker_enabled:
                self._spk_jobs.append(job)
            self._cond.notify_all()
        self._last_partial_req.pop(utt.utt_id, None)

    def _processing_loop(self) -> None:
        step = self.cfg["asr"]["partial_step_s"]
        provisional_min = self.cfg["speaker"]["provisional_min_s"]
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
                            self._finish(utt, forced=True)
                        self._set_state("paused")
                    continue
                if self.recorder is not None:
                    self.recorder.write_audio(block)

                for kind, utt in self.segmenter.process_block(block):
                    if kind == "start":
                        self._last_partial_req[utt.utt_id] = self.segmenter.now
                        self._set_state("speech")
                    elif kind == "update":
                        now = self.segmenter.now
                        if now - self._last_partial_req.get(utt.utt_id, 0.0) >= step:
                            self._last_partial_req[utt.utt_id] = now
                            with self._cond:
                                self._partial = self._job("partial", utt, utt.audio_upto)  # ganti yang usang
                                self._cond.notify_all()
                        if (self.speaker_enabled and utt.utt_id not in self._provisional_sent
                                and now - utt.speech_onset >= provisional_min):
                            self._provisional_sent.add(utt.utt_id)
                            with self._cond:
                                self._spk_jobs.append(self._job("partial", utt, utt.audio_upto))
                                self._cond.notify_all()
                    elif kind == "end":
                        self._finish(utt, forced=utt.forced_cut)
                        if self.segmenter.state == "silence":
                            self._set_state("listening")
            for _, utt in self.segmenter.flush():
                self._finish(utt, forced=True)
        finally:
            with self._cond:
                self._input_done = True
                self._cond.notify_all()

    # ---------------------------------------------------------------- ASR threads
    def _final_loop(self) -> None:
        """Kerjakan final secara berurutan. Tidak pernah menunggu partial yang sedang berjalan."""
        while True:
            with self._cond:
                while not self._finals and not self._input_done:
                    self._cond.wait()
                if not self._finals:
                    break  # input selesai dan semua final sudah dikerjakan
                job = self._finals.popleft()
                backlog = len(self._finals)
            self._run_final(job, backlog)

        for t in self._workers:
            t.join()
        self._set_state("stopped")
        if self.recorder is not None:
            self.recorder.close()

    def _partial_loop(self) -> None:
        """Kerjakan partial terbaru saja. Partial usang sudah diganti saat dikirim."""
        while True:
            with self._cond:
                while self._partial is None and not self._input_done:
                    self._cond.wait()
                if self._partial is None:
                    break
                job, self._partial = self._partial, None
            if job.utt_id not in self._finalized:
                self._run_partial(job)

    def _add_decode_time(self, seconds: float) -> None:
        with self._decode_lock:
            self.total_decode_s += seconds

    def _latency(self, audio_pos: float) -> tuple[float, float]:
        now = time.time()
        return now, round(now - (self.t0 + audio_pos), 3)

    def _run_partial(self, job: _Job) -> None:
        res = self.asr.partial(job.utt_id, job.audio)
        self._add_decode_time(res.decode_s)
        if job.utt_id in self._finalized:
            return  # final sudah diminta selama decode partial: partial ini usang
        emitted_at, latency = self._latency(job.audio_upto)
        self.last_latency_s = latency
        self._emit({
            "type": "partial", "utt_id": job.utt_id,
            "committed": res.committed, "tentative": res.tentative,
            "audio_start": round(job.audio_start, 3), "speech_onset": round(job.speech_onset, 3),
            "audio_upto": round(job.audio_upto, 3),
            "decode_s": round(res.decode_s, 3), "latency_s": latency, "emitted_at": emitted_at,
        })

    def _run_final(self, job: _Job, backlog: int = 0) -> None:
        ac = self.cfg["asr"]
        short = len(job.audio) / SAMPLE_RATE < ac.get("final_model_min_s", 0)
        congested = backlog >= ac.get("final_backlog_fallback", 10**6)
        res = self.asr.final(job.utt_id, job.audio, use_fast_model=short or congested)
        self._add_decode_time(res.decode_s)
        emitted_at, latency = self._latency(job.audio_upto)
        self.last_latency_s = latency
        self._emit({
            "type": "final", "utt_id": job.utt_id,
            "text": res.committed,
            "audio_start": round(job.audio_start, 3), "speech_onset": round(job.speech_onset, 3),
            "audio_end": round(job.audio_upto, 3),
            "decode_s": round(res.decode_s, 3), "latency_s": latency, "emitted_at": emitted_at,
            "dropped_reason": res.dropped_reason, "forced_cut": job.forced,
            "final_model": res.model_name, "final_backlog": backlog, "temperature": res.temperature,
            "fast_reason": "short" if short else ("backlog" if congested else None),
            "avg_logprob": None if res.avg_logprob is None else round(res.avg_logprob, 3),
            "no_speech_prob": None if res.no_speech_prob is None else round(res.no_speech_prob, 3),
        })
        self._set_state(self.state)  # kirim ulang status dengan latency dan RTF terbaru

    # ---------------------------------------------------------------- speaker thread
    def _speaker_loop(self) -> None:
        while True:
            with self._cond:
                while not self._spk_jobs and not self._input_done:
                    self._cond.wait()
                if not self._spk_jobs:
                    break
                job = self._spk_jobs.popleft()
            if job.kind == "partial" and job.utt_id in self._finalized:
                continue  # label final segera menyusul
            self._run_speaker(job)
        self._resolve_pending(next_label=None)  # sesi selesai: pakai pembicara sebelumnya saja

    def _emit_speaker(self, job: _Job, decision: SpeakerDecision, is_final: bool, embed_s: float = 0.0,
                      relabel: bool = False) -> None:
        emitted_at, latency = self._latency(job.speech_onset)
        self._emit({
            "type": "speaker", "utt_id": job.utt_id,
            "speaker": decision.label, "speaker_conf": round(decision.score, 3),
            "speaker_final": is_final, "reason": decision.reason, "scores": decision.scores,
            "relabel": relabel, "audio_used_s": round(len(job.audio) / SAMPLE_RATE, 2),
            "embed_s": round(embed_s, 3), "latency_s": latency, "emitted_at": emitted_at,
        })

    def _run_speaker(self, job: _Job) -> None:
        sc = self.cfg["speaker"]
        is_final = job.kind == "final"
        duration = len(job.audio) / SAMPLE_RATE
        t = time.perf_counter()
        if duration < sc["short_utterance_s"]:
            # Terlalu pendek untuk embedding yang stabil (misalnya "iya", "oke").
            decision = SpeakerDecision(UNKNOWN, 0.0, {}, is_final, "too_short")
        else:
            decision = decide(self.encoder.embed(job.audio), self.profiles, sc["threshold"], sc["margin"], is_final)
        embed_s = time.perf_counter() - t
        self._emit_speaker(job, decision, is_final, embed_s)
        if not is_final:
            return

        if decision.label == UNKNOWN:
            self._resolve_pending(next_label=None)  # tetangga berikutnya tidak yakin juga
            if duration <= sc.get("relabel_max_s", 2.0):
                self._pending = (job, decision, self._last_speaker)  # tunggu utterance berikutnya
            return
        self._resolve_pending(next_label=(decision.label, job.audio_start))
        self._last_speaker = (decision.label, job.audio_upto)

    def _resolve_pending(self, next_label: tuple[str, float] | None) -> None:
        """Beri label utterance pendek yang belum yakin berdasarkan pembicara di sekitarnya.

        Kandidat: pembicara sebelum dan sesudahnya (jika jedanya <= inherit_max_gap_s).
        Dipilih kandidat dengan skor kemiripan tertinggi terhadap utterance itu sendiri.
        """
        if self._pending is None:
            return
        job, decision, prev = self._pending
        self._pending = None
        gap = self.cfg["speaker"].get("inherit_max_gap_s", 1.5)
        candidates = []
        if prev is not None and job.audio_start - prev[1] <= gap:
            candidates.append(prev[0])
        if next_label is not None and next_label[1] - job.audio_upto <= gap and next_label[0] not in candidates:
            candidates.append(next_label[0])
        if not candidates:
            return
        if decision.scores:
            label = max(candidates, key=lambda c: decision.scores.get(c, -1.0))
        else:
            label = candidates[-1]  # tanpa skor (terlalu pendek): utamakan pembicara berikutnya
        resolved = SpeakerDecision(label, decision.scores.get(label, 0.0), decision.scores, True, "context")
        self._emit_speaker(job, resolved, True, relabel=True)
