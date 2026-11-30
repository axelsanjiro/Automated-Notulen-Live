"""Uji pipeline real-time di terminal (tanpa UI).

  python scripts/live_transcribe.py --mic                  # bicara ke mikrofon, Ctrl+C untuk berhenti
  python scripts/live_transcribe.py --replay rekaman.wav   # putar file dengan ritme real-time
  python scripts/live_transcribe.py --replay rekaman.wav --model small --no-save
  python scripts/live_transcribe.py --mic --profiles Andi Budi      # dengan identifikasi speaker
  python scripts/live_transcribe.py --mic --all-profiles

Partial ditampilkan di satu baris yang terus diperbarui ([committed] tentative).
Final dicetak sebagai baris baru beserta latency-nya. Di akhir sesi ditampilkan
ringkasan latency dan RTF. Audio dan log disimpan di data/sessions/<id>/
kecuali --no-save.
"""

from __future__ import annotations

import argparse
import datetime as dt
import shutil
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.audio.mic_source import MicSource  # noqa: E402
from app.audio.replay_source import ReplaySource  # noqa: E402
from app.config import load_config  # noqa: E402
from app.pipeline import Pipeline  # noqa: E402
from app.recorder import SessionRecorder  # noqa: E402
from app.speaker.enroll import SpeakerEncoder, SpeakerProfile  # noqa: E402

GRAY, RESET = "\033[90m", "\033[0m"


def fmt_time(seconds: float) -> str:
    s = int(seconds)
    return f"{s // 60:02d}:{s % 60:02d}"


def pct(values: list[float], q: float) -> float:
    values = sorted(values)
    return values[min(len(values) - 1, int(round(q * (len(values) - 1))))]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--mic", action="store_true")
    src.add_argument("--replay", type=Path)
    ap.add_argument("--config", type=Path, default=None)
    ap.add_argument("--model", default=None, help="Override asr.model (partial)")
    ap.add_argument("--final-model", default=None, help="Override asr.final_model")
    ap.add_argument("--session-id", default=None)
    ap.add_argument("--no-save", action="store_true")
    spk = ap.add_mutually_exclusive_group()
    spk.add_argument("--profiles", nargs="+", metavar="NAMA", help="Profil dari data/profiles (scripts/enroll.py)")
    spk.add_argument("--all-profiles", action="store_true")
    ap.add_argument("--profiles-dir", type=Path, default=None, help="Default: storage.profiles_dir di config")
    args = ap.parse_args()

    cfg = load_config(args.config)
    if args.model:
        cfg["asr"]["model"] = args.model
    if args.final_model:
        cfg["asr"]["final_model"] = args.final_model
    a = cfg["audio"]
    source = (MicSource(a["sample_rate"], a["block_size"], a.get("input_device")) if args.mic
              else ReplaySource(args.replay, a["sample_rate"], a["block_size"]))

    recorder = None
    session_id = args.session_id or dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    if not args.no_save:
        recorder = SessionRecorder(ROOT / cfg["storage"]["sessions_dir"], session_id, a["sample_rate"])
        recorder.start({"source": "mic" if args.mic else str(args.replay), "config": cfg})

    profiles_dir = args.profiles_dir or ROOT / cfg["storage"]["profiles_dir"]
    if args.all_profiles:
        profiles = [SpeakerProfile.load(p) for p in sorted(profiles_dir.glob("*.npy"))]
    else:
        profiles = [SpeakerProfile.load(profiles_dir / f"{n}.npy") for n in (args.profiles or [])]
    encoder = None
    if profiles:
        encoder = SpeakerEncoder(cfg["speaker"]["model"])
        print(f"Memuat model ECAPA untuk {len(profiles)} profil: {', '.join(p.name for p in profiles)}")
        encoder.load()

    finals: list[dict] = []
    speakers: dict[int, dict] = {}
    speaker_events: list[dict] = []
    first_partial: dict[int, dict] = {}
    last_status: dict = {}
    width = shutil.get_terminal_size((100, 20)).columns

    def emit(ev: dict) -> None:
        nonlocal last_status
        if ev["type"] == "partial":
            first_partial.setdefault(ev["utt_id"], ev)
            line = f"  {fmt_time(ev['audio_start'])}  {ev['committed']} {GRAY}{ev['tentative']}{RESET}"
            print("\r" + line[: width + len(GRAY) + len(RESET) - 1].ljust(width - 1), end="", flush=True)
        elif ev["type"] == "speaker":
            speaker_events.append(ev)
            speakers[ev["utt_id"]] = ev
        elif ev["type"] == "final":
            finals.append(ev)
            print("\r" + " " * (width - 1), end="\r")
            s = speakers.get(ev["utt_id"])
            who = f"{s['speaker']}{'' if s['speaker_final'] else '?'}: " if s else ""
            if ev["dropped_reason"]:
                print(f"  {GRAY}{fmt_time(ev['audio_start'])}  (dibuang: {ev['dropped_reason']}){RESET}")
            else:
                print(f"  {fmt_time(ev['audio_start'])}  {who}{ev['text']}  "
                      f"{GRAY}[latency {ev['latency_s']:.2f} s, decode {ev['decode_s']:.2f} s]{RESET}")
        elif ev["type"] == "status":
            last_status = ev

    pipeline = Pipeline(cfg, source, emit, recorder, encoder=encoder, profiles=profiles)
    final_name = cfg['asr'].get('final_model') or cfg['asr']['model']
    print(f"Memuat model partial={cfg['asr']['model']}, final={final_name} "
          f"({cfg['asr']['device']}/{cfg['asr']['compute_type']}) dan VAD...")
    pipeline.load()
    print("Mulai. " + ("Bicara ke mikrofon, Ctrl+C untuk berhenti." if args.mic else f"Memutar {args.replay}.") + "\n")
    pipeline.start()
    try:
        while any(t.is_alive() for t in pipeline._threads):
            time.sleep(0.2)
    except KeyboardInterrupt:
        print("\nMenghentikan...")
        pipeline.stop()
        pipeline.join(timeout=30)

    kept = [f for f in finals if not f["dropped_reason"]]
    print("\n=== Ringkasan sesi ===")
    print(f"Audio: {pipeline.audio_seconds:.1f} s | utterance: {len(kept)} (dibuang: {len(finals) - len(kept)})")
    fp = [first_partial[f["utt_id"]]["emitted_at"] - (pipeline.t0 + f["speech_onset"])
          for f in kept if f["utt_id"] in first_partial]
    fl = [f["latency_s"] for f in kept if not f.get("forced_cut")]  # potong paksa: latency tidak bermakna
    if fp:
        print(f"First partial latency : p50 {statistics.median(fp):.2f} s | p90 {pct(fp, 0.9):.2f} s  (dari awal bicara)")
    if fl:
        print(f"Final latency         : p50 {statistics.median(fl):.2f} s | p90 {pct(fl, 0.9):.2f} s  (dari akhir bicara)")
    if profiles:
        finals_spk = [speakers[f["utt_id"]] for f in kept if f["utt_id"] in speakers]
        first_label = {}
        for e in speaker_events:
            first_label.setdefault(e["utt_id"], e)
        sl = [first_label[f["utt_id"]]["latency_s"] for f in kept if f["utt_id"] in first_label]
        if sl:
            print(f"Speaker label latency: p50 {statistics.median(sl):.2f} s | p90 {pct(sl, 0.9):.2f} s  (dari awal bicara)")
        counts = {}
        for s in finals_spk:
            counts[s["speaker"]] = counts.get(s["speaker"], 0) + 1
        print("Label final per speaker: " + ", ".join(f"{k}={v}" for k, v in counts.items()))
        print("\n=== Notulen ===")
        for f in kept:
            s = speakers.get(f["utt_id"], {})
            print(f"[{fmt_time(f['audio_start'])}] {s.get('speaker', '?'):<8} ({s.get('speaker_conf', 0):.2f} {s.get('reason', '-')}): {f['text']}")
    if last_status.get("rtf") is not None:
        print(f"RTF (total decode / durasi audio): {last_status['rtf']:.2f}")
    if hasattr(source, "overflows") and source.overflows:
        print(f"Peringatan: {source.overflows} kali input overflow (audio drop)")
    if recorder:
        print(f"Disimpan di: {recorder.dir.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
