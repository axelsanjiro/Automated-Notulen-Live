"""WER dan CER per sesi dan per kondisi (Bagian 11.4).

Input : ground truth CSV (data/ground_truth/<session>.csv, format Bagian 10.4)
        dan event final dari data/sessions/<session>/events.jsonl
Output: tabel WER/CER per sesi dan per kondisi di results/

Normalisasi (Bagian 10.4), berlaku untuk ground truth dan output:
- huruf kecil, tanda baca dihapus
- angka yang tertulis sebagai kata diubah ke digit ("tiga" -> "3")
- filler (eh, em, hmm) dihapus
Hitung dengan jiwer.wer / jiwer.cer.
"""


def main() -> None:
    raise NotImplementedError


if __name__ == "__main__":
    main()
