"""Benchmark kecepatan faster-whisper di laptop ini.

Tujuan: menentukan ukuran model Whisper (D3) yang masih memenuhi target latency
(NFR-01, NFR-02) di laptop demo, sebelum pipeline real-time dibangun.

Cara kerja:
  1. Ambil audio bicara: rekam dari mikrofon (--record) atau baca file (--audio).
  2. Untuk setiap model, ukur waktu decode pada potongan audio dengan panjang berbeda
     (meniru buffer utterance yang ditranskripsi ulang saat partial, Bagian 8.4).
  3. Ukur juga decode final (beam 5) pada audio terpanjang.
  4. Hitung RTF dan perkiraan kasar latency, lalu simpan hasil ke results/.

Contoh:
  python scripts/benchmark_asr.py --record 25
  python scripts/benchmark_asr.py --audio data/benchmark/rekaman.wav --models base small
  python scripts/benchmark_asr.py --audio data/benchmark/rekaman.wav --device cuda

Catatan: perkiraan latency di sini hanya kasar (step + waktu decode). Latency
sebenarnya diukur nanti dari log pipeline real-time (Bagian 11.4).
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import platform
import re
import statistics
import sys
import time
from pathlib import Path

import numpy as np

SAMPLE_RATE = 16000
ROOT = Path(__file__).resolve().parents[1]

# Teks bacaan untuk --record. Berisi beberapa istilah Inggris dan angka (D1, D7).
READING_TEXT = (
    "Selamat siang semuanya. Rapat hari ini membahas persiapan acara seminar bulan depan. "
    "Pertama, divisi acara harus menyelesaikan rundown paling lambat hari Jumat. "
    "Kedua, tim publikasi akan membuat poster dan mengunggahnya ke Instagram. "
    "Ketiga, bendahara perlu mengecek budget untuk konsumsi dan sewa ruangan. "
    "Kalau ada kendala, tolong kabari di grup supaya kita bisa follow up secepatnya. "
    "Deadline semua tugas adalah tanggal 15."
)
GLOSSARY_PROMPT = "Rapat organisasi. Istilah: rundown, budget, follow up, deadline, Instagram."


def record_audio(seconds: float, out_path: Path) -> np.ndarray:
    import sounddevice as sd
    import soundfile as sf

    print("\nBaca teks berikut dengan suara normal setelah hitungan mundur:\n")
    print("  " + READING_TEXT + "\n")
    for i in (3, 2, 1):
        print(f"  Mulai dalam {i}...", end="\r", flush=True)
        time.sleep(1)
    print(f"  Merekam {seconds:.0f} detik... (bicara sekarang)      ")
    audio = sd.rec(int(seconds * SAMPLE_RATE), samplerate=SAMPLE_RATE, channels=1, dtype="float32")
    sd.wait()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    sf.write(out_path, audio, SAMPLE_RATE)
    print(f"  Rekaman disimpan: {out_path}\n")
    return audio[:, 0]


def load_audio(path: Path) -> np.ndarray:
    from faster_whisper import decode_audio

    return decode_audio(str(path), sampling_rate=SAMPLE_RATE)


def normalize(text: str) -> list[str]:
    text = text.lower()
    text = re.sub(r"[^\w\s]", " ", text)
    return text.split()


def word_error_rate(reference: str, hypothesis: str) -> float:
    """WER = (S + D + I) / N lewat edit distance tingkat kata. Hanya indikatif."""
    ref, hyp = normalize(reference), normalize(hypothesis)
    if not ref:
        return float("nan")
    prev = list(range(len(hyp) + 1))
    for i, r in enumerate(ref, 1):
        cur = [i] + [0] * len(hyp)
        for j, h in enumerate(hyp, 1):
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (r != h))
        prev = cur
    return prev[-1] / len(ref)


def decode(model, audio: np.ndarray, beam: int, language: str, prompt: str | None) -> tuple[float, str]:
    start = time.perf_counter()
    segments, _ = model.transcribe(
        audio,
        language=language,
        beam_size=beam,
        condition_on_previous_text=False,
        vad_filter=False,
        without_timestamps=True,
        initial_prompt=prompt,
    )
    text = " ".join(s.text.strip() for s in segments)  # generator: decode terjadi di sini
    return time.perf_counter() - start, text


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--audio", type=Path, help="File audio berisi bicara (format apa pun yang didukung FFmpeg/PyAV)")
    src.add_argument("--record", type=float, metavar="DETIK", help="Rekam dari mikrofon selama N detik (disarankan 25)")
    ap.add_argument("--models", nargs="+", default=["tiny", "base", "small"])
    ap.add_argument("--device", default="cpu", choices=["cpu", "cuda"])
    ap.add_argument("--compute-type", default=None, help="Default: int8 untuk cpu, float16 untuk cuda")
    ap.add_argument("--cpu-threads", type=int, default=0, help="0 = default CTranslate2")
    ap.add_argument("--language", default="id")
    ap.add_argument("--windows", nargs="+", type=float, default=[1.6, 4.0, 8.0, 15.0],
                    help="Panjang buffer (detik) yang diuji untuk decode partial")
    ap.add_argument("--repeats", type=int, default=3)
    ap.add_argument("--step", type=float, default=0.8, help="Interval decode partial (config asr.partial_step_s)")
    ap.add_argument("--min-silence", type=float, default=0.6, help="config vad.min_silence_ms / 1000")
    ap.add_argument("--target-partial", type=float, default=2.5, help="NFR-01 untuk CPU (detik)")
    ap.add_argument("--target-final", type=float, default=2.0, help="NFR-02 (detik)")
    ap.add_argument("--no-prompt", action="store_true", help="Jangan pakai glosarium sebagai initial_prompt")
    ap.add_argument("--reference", default=None,
                    help="Teks referensi untuk WER indikatif. Default: teks bacaan jika memakai --record")
    args = ap.parse_args()

    from faster_whisper import WhisperModel

    compute_type = args.compute_type or ("float16" if args.device == "cuda" else "int8")
    prompt = None if args.no_prompt else GLOSSARY_PROMPT
    stamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")

    if args.record:
        audio = record_audio(args.record, ROOT / "data" / "benchmark" / f"rekaman_{stamp}.wav")
        reference = args.reference or READING_TEXT
    else:
        audio = load_audio(args.audio)
        reference = args.reference

    duration = len(audio) / SAMPLE_RATE
    windows = [w for w in args.windows if w <= duration + 1e-6]
    if not windows:
        print(f"Audio hanya {duration:.1f} s, lebih pendek dari semua --windows.", file=sys.stderr)
        return 1
    final_len = min(duration, 30.0)

    print(f"Mesin   : {platform.processor() or platform.machine()} | Python {platform.python_version()}")
    print(f"Audio   : {duration:.1f} s | windows {windows} | repeats {args.repeats}")
    print(f"Device  : {args.device} / {compute_type} | language={args.language} | prompt={'ya' if prompt else 'tidak'}\n")

    rows: list[dict] = []
    summary: list[dict] = []
    transcripts: list[str] = []

    for name in args.models:
        print(f"=== Model {name} ===")
        try:
            t0 = time.perf_counter()
            model = WhisperModel(name, device=args.device, compute_type=compute_type, cpu_threads=args.cpu_threads)
            load_s = time.perf_counter() - t0
        except Exception as exc:  # misalnya DLL CUDA tidak ditemukan
            print(f"  Gagal memuat model: {exc}")
            if args.device == "cuda":
                print("  Petunjuk: mode cuda butuh CUDA 12 + cuDNN 9. Pakai --device cpu jika belum terpasang.")
            continue
        print(f"  load: {load_s:.1f} s (termasuk unduh jika pertama kali)")
        decode(model, audio[:SAMPLE_RATE], 1, args.language, prompt)  # warm-up

        partial_times: dict[float, float] = {}
        for w in windows:
            chunk = audio[: int(w * SAMPLE_RATE)]
            times = [decode(model, chunk, 1, args.language, prompt)[0] for _ in range(args.repeats)]
            med = statistics.median(times)
            partial_times[w] = med
            rows.append({"model": name, "device": args.device, "compute_type": compute_type, "kind": "partial",
                         "beam": 1, "window_s": w, "median_s": round(med, 3), "min_s": round(min(times), 3),
                         "max_s": round(max(times), 3), "rtf": round(med / w, 3)})
            print(f"  partial beam1 {w:5.1f} s audio -> {med:5.2f} s  (RTF {med / w:.2f})")

        final_s, text = decode(model, audio[: int(final_len * SAMPLE_RATE)], 5, args.language, prompt)
        rows.append({"model": name, "device": args.device, "compute_type": compute_type, "kind": "final",
                     "beam": 5, "window_s": round(final_len, 1), "median_s": round(final_s, 3), "min_s": round(final_s, 3),
                     "max_s": round(final_s, 3), "rtf": round(final_s / final_len, 3)})
        print(f"  final   beam5 {final_len:5.1f} s audio -> {final_s:5.2f} s  (RTF {final_s / final_len:.2f})")

        first_partial = args.step + partial_times[windows[0]]
        longest = max(windows)
        update_interval = max(args.step, partial_times[longest])
        final_est = args.min_silence + final_s * (min(longest, final_len) / final_len)
        wer = word_error_rate(reference, text) if reference else None
        summary.append({"model": name, "first_partial": first_partial, "update_interval": update_interval,
                        "final_est": final_est, "wer": wer})
        transcripts.append(f"[{name}] {text}")
        print(f"  teks: {text[:160]}{'...' if len(text) > 160 else ''}\n")

    if not summary:
        return 1

    print("=== Ringkasan (perkiraan kasar) ===")
    print(f"{'model':<8} {'first partial':>14} {'update tiap':>12} {'final':>8} {'WER*':>7}  status")
    for s in summary:
        ok = s["first_partial"] <= args.target_partial and s["final_est"] <= args.target_final
        wer = f"{s['wer']:.1%}" if s["wer"] is not None else "-"
        print(f"{s['model']:<8} {s['first_partial']:>12.2f} s {s['update_interval']:>10.2f} s "
              f"{s['final_est']:>6.2f} s {wer:>7}  {'OK' if ok else 'TERLALU LAMBAT'}")
    print(f"\nTarget: first partial <= {args.target_partial} s, final <= {args.target_final} s.")
    print("first partial = step + decode window terpendek. update tiap = jeda antar-update partial pada buffer terpanjang.")
    print("final = min_silence + decode beam 5 (diskalakan ke utterance terpanjang).")
    if any(s["wer"] is not None for s in summary):
        print("*WER indikatif dari satu rekaman, tanpa normalisasi angka. Bukan hasil eksperimen resmi.")

    out_dir = ROOT / "results"
    out_dir.mkdir(exist_ok=True)
    csv_path = out_dir / f"benchmark_asr_{args.device}_{stamp}.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    (out_dir / f"benchmark_asr_{args.device}_{stamp}_transcripts.txt").write_text(
        "\n".join(transcripts) + "\n", encoding="utf-8")
    print(f"\nHasil disimpan: {csv_path.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
