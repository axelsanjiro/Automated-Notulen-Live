"""Latency dan RTF dari log events.jsonl (Bagian 11.4).

- first partial latency = emitted_at(partial pertama) - waktu mulai bicara
- final latency         = emitted_at(final) - waktu akhir bicara
- speaker label latency = emitted_at(label pertama) - waktu mulai bicara
- RTF                   = total waktu decode / total durasi audio yang diproses

Waktu bicara diambil dari ground truth (jam audio) dan dikonversi ke wall-clock:
waktu_mulai_sesi + posisi_sampel / 16000. Laporkan median (p50) dan p90.
"""


def main() -> None:
    raise NotImplementedError


if __name__ == "__main__":
    main()
