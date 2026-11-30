# AI Usage Log

Diisi sepanjang project (Bagian 13.3 requirements, Bagian 21.2 docx). Kolom "Student Verification" diisi tim: apa yang dicek, hasilnya, dan apa yang diubah.

| No | AI Tool | Purpose | Prompt/Instruction Summary | Output Used | Student Verification |
|---|---|---|---|---|---|
| 1 | Kiro (Claude) | Ideation dan requirements | Membaca ketentuan tugas, rekomendasi topik, diskusi kalibrasi vs diarization, menyusun dokumen requirements dan pipeline | Dokumen `docs/Requirements_Notulen_Live.md` | **[isi]** |
| 2 | Kiro (Claude) | Setup project | Membuat environment Python 3.11, kerangka repo (config, modul backend, eval, frontend React + Tailwind) | Struktur repo dan file kerangka | **[isi]** |
| 3 | Kiro (Claude) | Benchmark kecepatan ASR | Membuat `scripts/benchmark_asr.py` dan smoke test dengan audio TTS bahasa Inggris | Script benchmark. Hasil smoke test hanya untuk mengecek script, bukan data eksperimen | **[isi: hasil benchmark dengan rekaman suara sendiri]** |
| 4 | Kiro (Claude) | Implementasi pipeline real-time | Membuat audio capture, replay mode, VAD + segmentasi, streaming ASR (LocalAgreement), pipeline, server WebSocket, dan UI live | Kode di `app/`, `scripts/live_transcribe.py`, `frontend/src/` | Diuji dengan replay 2 rekaman suara Axel: first partial p50 sekitar 1,7 s, final p50 1,7-2,0 s, RTF sekitar 0,85. **[isi: uji tim dengan mikrofon]** |
| 5 | Kiro (Claude) | Debugging | Kalimat terakhir hilang di hasil final padahal muncul di partial | Ubah `without_timestamps` ke `false` | Dibandingkan 8 kombinasi setting pada potongan audio yang sama: `without_timestamps=True` + `initial_prompt` memotong teks setelah kalimat pertama. Mode timestamp memberi teks lengkap dengan waktu decode hampir sama (0,98 s vs 1,09 s). Diuji ulang pada 2 rekaman: semua kalimat muncul |
