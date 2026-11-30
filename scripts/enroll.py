"""Kalibrasi suara peserta lewat terminal (FR-02, FR-05).

  python scripts/enroll.py --name Andi --record 15        # rekam dari mikrofon
  python scripts/enroll.py --name Andi --wav andi.wav     # dari file
  python scripts/enroll.py --name Andi --wav andi.wav --max-seconds 5   # eksperimen X2
  python scripts/enroll.py --list

Profil disimpan di data/profiles/<nama>.npy (+ .json). Rekaman mikrofon disimpan di
data/enroll/<nama>_<waktu>.wav supaya bisa dipakai ulang untuk eksperimen.
"""

from __future__ import annotations

import argparse
import datetime as dt
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.config import load_config  # noqa: E402
from app.speaker.enroll import (EnrollmentError, SpeakerEncoder, SpeakerProfile, enroll,  # noqa: E402
                                similar_pairs)

READING_TEXT = (
    "Halo, nama saya akan dipakai untuk kalibrasi suara. Hari ini kita rapat untuk membahas "
    "rencana kegiatan bulan depan, pembagian tugas setiap divisi, dan anggaran yang dibutuhkan. "
    "Saya akan bicara dengan suara biasa, seperti saat sedang rapat bersama teman-teman."
)


def load_profiles(profiles_dir: Path) -> list[SpeakerProfile]:
    return [SpeakerProfile.load(p) for p in sorted(profiles_dir.glob("*.npy"))]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--name")
    src = ap.add_mutually_exclusive_group()
    src.add_argument("--record", type=float, metavar="DETIK")
    src.add_argument("--wav", type=Path)
    ap.add_argument("--max-seconds", type=float, default=None)
    ap.add_argument("--list", action="store_true", help="Tampilkan profil yang tersimpan")
    ap.add_argument("--profiles-dir", type=Path, default=None, help="Default: storage.profiles_dir di config")
    args = ap.parse_args()

    cfg = load_config()
    profiles_dir = args.profiles_dir or ROOT / cfg["storage"]["profiles_dir"]

    if args.list:
        profiles = load_profiles(profiles_dir)
        for p in profiles:
            print(f"{p.name:<15} kualitas {p.quality:.3f} | {p.enroll_seconds:.1f} s bicara | {p.n_windows} window")
        for a, b, s in similar_pairs(profiles, cfg["speaker"]["similar_profile_warn"]):
            print(f"Peringatan: profil {a} dan {b} mirip (similarity {s})")
        return 0
    if not args.name or not (args.record or args.wav):
        ap.error("butuh --name dan --record/--wav (atau --list)")

    import numpy as np

    sr = cfg["audio"]["sample_rate"]
    if args.record:
        import sounddevice as sd
        import soundfile as sf

        print("\nBaca teks berikut dengan suara normal:\n\n  " + READING_TEXT + "\n")
        for i in (3, 2, 1):
            print(f"  Mulai dalam {i}...", end="\r", flush=True)
            time.sleep(1)
        print(f"  Merekam {args.record:.0f} detik...           ")
        audio = sd.rec(int(args.record * sr), samplerate=sr, channels=1, dtype="float32")
        sd.wait()
        audio = audio[:, 0]
        out = ROOT / cfg["storage"]["enroll_dir"] / f"{args.name}_{dt.datetime.now():%Y%m%d_%H%M%S}.wav"
        out.parent.mkdir(parents=True, exist_ok=True)
        sf.write(out, audio, sr)
        print(f"  Rekaman disimpan: {out.relative_to(ROOT)}")
    else:
        from faster_whisper import decode_audio

        audio = decode_audio(str(args.wav), sampling_rate=sr).astype(np.float32)

    encoder = SpeakerEncoder(cfg["speaker"]["model"])
    print("Memuat model ECAPA...")
    encoder.load()
    try:
        profile = enroll(args.name, audio, encoder, cfg["speaker"], cfg["vad"], args.max_seconds)
    except EnrollmentError as exc:
        print(f"Kalibrasi gagal: {exc}")
        return 1
    path = profile.save(profiles_dir)
    print(f"Profil {profile.name}: kualitas {profile.quality:.3f}, {profile.enroll_seconds:.1f} s bicara, "
          f"{profile.n_windows} window -> {path}")
    others = [p for p in load_profiles(profiles_dir) if p.name != profile.name]
    for a, b, s in similar_pairs([profile] + others, cfg["speaker"]["similar_profile_warn"]):
        print(f"Peringatan: profil {a} dan {b} mirip (similarity {s}). Risiko tertukar.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
