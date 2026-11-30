# Requirements Document: Notulen Live

**Aplikasi notulen meeting real-time dengan transkripsi lokal dan identifikasi pembicara**

| | |
|---|---|
| Mata kuliah | COMP6822001 Speech Recognition (Final Project) |
| Nama project | *Notulen Live* (nama kerja, boleh diganti) |
| Status dokumen | Draft v0.1, belum direview oleh tim |

> Dokumen ini adalah konteks bersama untuk seluruh tim: apa yang dibangun, untuk siapa, bagaimana cara kerjanya, dan bagaimana diuji. Keputusan desain yang sudah disepakati ada di Bagian 14. Bagian bertanda **[isi]** diisi tim saat project berjalan.
>
> Draft ini disusun dengan bantuan AI (Kiro). Semua angka parameter adalah **nilai awal yang harus diverifikasi lewat eksperimen**, bukan hasil. Catat penggunaan ini di AI Usage Log (Bagian 13).

---

## Daftar Isi

1. [Ringkasan Project](#1-ringkasan-project)
2. [Kesesuaian dengan Ketentuan Tugas](#2-kesesuaian-dengan-ketentuan-tugas)
3. [Masalah, Target User, dan Skenario](#3-masalah-target-user-dan-skenario)
4. [Scope](#4-scope)
5. [Functional Requirements](#5-functional-requirements)
6. [Non-Functional Requirements](#6-non-functional-requirements)
7. [Arsitektur Sistem](#7-arsitektur-sistem)
8. [Penjelasan Pipeline Lengkap](#8-penjelasan-pipeline-lengkap)
9. [Tech Stack dan Struktur Repository](#9-tech-stack-dan-struktur-repository)
10. [Data yang Dikumpulkan](#10-data-yang-dikumpulkan)
11. [Rencana Eksperimen Teknis](#11-rencana-eksperimen-teknis)
12. [Rencana User Testing](#12-rencana-user-testing)
13. [Laporan, Evidence, dan AI Usage Log](#13-laporan-evidence-dan-ai-usage-log)
14. [Keputusan Desain](#14-keputusan-desain)
15. [Risiko dan Mitigasi](#15-risiko-dan-mitigasi)
16. [Glosarium](#16-glosarium)
17. [Referensi](#17-referensi)

---

## 1. Ringkasan Project

Notulen Live adalah aplikasi desktop yang mendengarkan meeting lewat satu mikrofon, menampilkan transkrip **saat orang sedang bicara**, dan memberi label **siapa yang bicara** dalam bentuk dialog:

```
[10:02:14] Andi : Oke jadi untuk minggu depan kita bagi tugas ya.
[10:02:19] Budi : Aku bisa handle bagian slide, tapi butuh datanya dulu.
[10:02:25] Citra: Datanya aku kirim besok pagi.
```

Cara kerjanya dalam satu paragraf: sebelum meeting dimulai, setiap peserta bicara sekitar 15–30 detik untuk **kalibrasi** (enrollment). Sistem mengubah suara tiap orang menjadi *speaker embedding* dan menyimpannya sebagai profil. Saat meeting, audio dari mikrofon dipotong per giliran bicara oleh **VAD**, ditranskripsi secara bertahap oleh **Whisper** yang berjalan lokal, lalu dicocokkan ke profil suara yang paling mirip untuk menentukan nama pembicara. Setelah meeting, notulen bisa diedit dan diekspor.

Semua model berjalan **lokal di laptop**. Tidak ada external Speech Recognition API.

Tidak ada model yang di-training. Semua model memakai versi pretrained. Pekerjaan utama tim adalah merangkai pipeline, membuat UI, melakukan tuning parameter berdasarkan eksperimen, user testing, dan menulis laporan.

---

## 2. Kesesuaian dengan Ketentuan Tugas

Checklist dari Bagian 19 docx ("Project Success Criteria") dan cara project ini memenuhinya:

| Kriteria di docx | Cara dipenuhi | Bagian |
|---|---|---|
| Real-world problem | Notulis rapat kesulitan mencatat isi dan pembicara sekaligus | 3 |
| Target user nyata | Sekretaris atau notulis organisasi mahasiswa yang bisa ditemui langsung | 3 |
| Aplikasi Speech Recognition | Pipeline VAD, ASR, dan speaker identification | 7, 8 |
| Bekerja real-time | Partial transcript muncul saat bicara dan terus diperbarui | 8.4 |
| Local inference | faster-whisper, Silero VAD, dan SpeechBrain ECAPA berjalan di laptop | 9 |
| Tidak memakai external ASR API | Tidak ada panggilan jaringan saat inference | NFR-03 |
| Technical evaluation | Baseline + 5 kondisi, metrik WER, CER, akurasi speaker, latency, RTF | 11 |
| User testing ≥ 5 target user | Minimal 5 notulis, task realistis, kuesioner, interview | 12 |
| Feedback masuk ke laporan | Analisis gabungan hasil teknis dan feedback user | 12.6, 14 |
| Strengths dan weaknesses | Bab Discussion | 14 |

Bobot penilaian (dari docx) dan bagian dokumen ini yang paling berpengaruh:

| Komponen | Bobot | Fokus kita |
|---|---|---|
| Real-Time Speech Recognition Application | 30% | Aplikasi stabil, responsif, dan demo lancar (Bagian 5–9) |
| Experimental Workflow & Technical Evaluation | 20% | Eksperimen sistematis dan reproducible lewat replay mode (Bagian 11) |
| System Analysis & User Evaluation | 20% | Hasil teknis dihubungkan dengan feedback user (Bagian 12.6) |
| Speech Recognition Fundamentals | 15% | Setiap anggota paham cara kerja Whisper, VAD, dan embedding (Bagian 8) |
| AI Usage, Verification & Reflection | 10% | AI Usage Log diisi sepanjang project, bukan di akhir (Bagian 13.3) |
| Real-World Problem & Target User | 5% | Bukti validasi masalah dari target user (Bagian 3.4) |

---

## 3. Masalah, Target User, dan Skenario

### 3.1 Target user

> Target user tidak dibatasi ke satu organisasi. Notulis atau sekretaris dari organisasi mahasiswa mana pun (HIMA, UKM, BEM, kepanitiaan acara) boleh ikut, selama mereka pernah membuat notulen rapat. Hal yang paling penting bagi notulis saat rapat digali lewat wawancara validasi (Bagian 3.4) dan user testing (Bagian 12).

Rumusan target user:

> *Sekretaris atau notulis organisasi kemahasiswaan di BINUS yang bertugas membuat notulen rapat rutin berisi 3–6 peserta, dan harus mencatat isi pembicaraan sekaligus siapa yang menyampaikan setiap poin.*

Rumusan ini lebih konkret daripada "mahasiswa", sesuai Bagian 5 docx. Kelompok ini juga mudah direkrut untuk user testing.

### 3.2 Masalah user

- Notulis harus mendengar, merangkum, dan mengetik bersamaan, sehingga poin sering terlewat ketika diskusi cepat.
- Notulis sulit mencatat **siapa** mengatakan apa, padahal informasi ini penting untuk pembagian tugas dan keputusan.
- Notulis yang sibuk mencatat tidak bisa ikut berdiskusi dengan penuh.
- Merapikan notulen setelah rapat makan waktu tambahan.

> Daftar ini masih asumsi tim. Validasi dengan wawancara singkat ke 2–3 notulis (Bagian 3.4).

### 3.3 Solusi yang ditawarkan

Aplikasi berjalan di laptop notulis selama rapat. Aplikasi menampilkan transkrip berlabel nama secara real-time, sehingga notulis cukup memantau dan menandai poin penting. Setelah rapat, notulis memperbaiki bagian yang salah lalu mengekspor notulen.

### 3.4 Validasi masalah (untuk komponen Real-World Problem 5%)

Sebelum mulai membangun aplikasi, wawancara singkat 2–3 notulis (5–10 menit) dengan pertanyaan:
1. Seberapa sering kamu membuat notulen, dan berapa lama rapatnya?
2. Bagian apa yang paling sulit saat mencatat?
3. Apakah kamu perlu mencatat nama pembicara? Seberapa sering terlewat?
4. Berapa lama waktu merapikan notulen setelah rapat?
5. Fitur apa yang paling kamu harapkan dari alat bantu notulen?

Simpan jawabannya sebagai evidence. Kutipan dari jawaban ini dipakai di bab Introduction laporan.

### 3.5 Skenario penggunaan

- Rapat rutin organisasi di ruang kelas atau ruang rapat kampus, 3–6 peserta duduk mengelilingi meja.
- Satu laptop diletakkan di tengah meja (mic bawaan laptop atau mic eksternal).
- Peserta bergantian bicara dan sesekali saling menyela.
- Durasi 15–60 menit. Untuk testing, simulasi 5–10 menit sudah cukup.

---

## 4. Scope

### 4.1 In scope (versi yang dikumpulkan)

- 2–4 peserta terkalibrasi per sesi (maksimal 6 kalau performa memungkinkan)
- Satu sumber audio (satu mikrofon)
- Kalibrasi suara di awal sesi
- Transkripsi streaming dengan partial dan final transcript
- Label pembicara per giliran bicara, termasuk label "Unknown" untuk suara yang tidak dikenali
- Tampilan dialog real-time dengan timestamp, status, dan latency
- Edit manual label dan teks setelah sesi
- Export notulen (TXT/Markdown, DOCX opsional)
- Penyimpanan audio dan log untuk eksperimen (replay mode)

### 4.2 Out of scope (ditulis sebagai future improvement)

- Memisahkan dua orang yang bicara bersamaan (overlapping speech separation)
- Diarization tanpa kalibrasi
- Ringkasan otomatis atau action item extraction dengan LLM
- Fine-tuning model ASR
- Multi-mikrofon atau multi-device
- Aplikasi mobile atau deployment cloud
- Terjemahan

---

## 5. Functional Requirements

Prioritas: **Must** = wajib untuk lulus kriteria tugas, **Should** = sangat disarankan, **Could** = kalau waktu cukup.

### 5.1 Sesi dan kalibrasi

| ID | Requirement | Prioritas |
|---|---|---|
| FR-01 | User dapat membuat sesi baru dengan judul rapat | Should |
| FR-02 | User dapat menambahkan peserta (nama) dan merekam kalibrasi suara per peserta dengan durasi target 15 detik (bisa diatur 5–30 detik) | Must |
| FR-03 | Saat kalibrasi, aplikasi menampilkan level audio dan sisa durasi, serta menolak rekaman yang suaranya terlalu sedikit (misalnya speech < 60% dari durasi) | Should |
| FR-04 | Setelah kalibrasi, aplikasi memberi peringatan jika dua profil terlalu mirip (similarity antarprofil di atas threshold) | Could |
| FR-05 | Profil kalibrasi dapat disimpan dan dipakai ulang di sesi berikutnya | Could |
| FR-06 | Peserta yang datang terlambat dapat dikalibrasi di tengah sesi | Could |

### 5.2 Transkripsi real-time

| ID | Requirement | Prioritas |
|---|---|---|
| FR-10 | Aplikasi menerima audio mikrofon secara continuous (streaming) | Must |
| FR-11 | Aplikasi mendeteksi awal dan akhir bicara secara otomatis (VAD) | Must |
| FR-12 | Partial transcript muncul saat orang masih bicara, sebelum giliran bicaranya selesai | Must |
| FR-13 | Partial transcript diperbarui seiring audio baru masuk, dan menjadi final saat giliran bicara selesai | Must |
| FR-14 | Teks yang sudah stabil (committed) dibedakan secara visual dari teks yang masih bisa berubah (tentative), misalnya hitam vs abu-abu | Should |
| FR-15 | User dapat mengisi daftar istilah atau nama (glosarium) yang dipakai sebagai prompt ASR | Should |

### 5.3 Identifikasi pembicara

| ID | Requirement | Prioritas |
|---|---|---|
| FR-20 | Setiap giliran bicara diberi label nama peserta yang paling mirip | Must |
| FR-21 | Label sementara muncul setelah cukup audio terkumpul (target sekitar 1,5 detik bicara), lalu dikonfirmasi saat giliran bicara selesai | Should |
| FR-22 | Jika kemiripan di bawah threshold, label menjadi "Unknown" | Must |
| FR-23 | Aplikasi mendeteksi pergantian pembicara di dalam satu segmen panjang tanpa jeda | Could |

### 5.4 Tampilan dan output

| ID | Requirement | Prioritas |
|---|---|---|
| FR-30 | Tampilan dialog: timestamp, nama pembicara (dengan warna per orang), dan teks | Must |
| FR-31 | Indikator status (Listening / Speech detected / Processing) dan indikator recording | Must |
| FR-32 | Tampilan latency terakhir (detik) di layar | Must |
| FR-33 | Tombol Start, Pause, dan Stop sesi | Must |
| FR-34 | Setelah sesi, user dapat mengedit teks dan mengganti label pembicara per baris | Should |
| FR-35 | Export notulen ke TXT/Markdown | Must |
| FR-36 | Export ke DOCX | Could |
| FR-37 | User dapat menandai baris sebagai "poin penting" selama atau setelah sesi | Could |

### 5.5 Logging dan eksperimen

| ID | Requirement | Prioritas |
|---|---|---|
| FR-40 | Audio mentah setiap sesi disimpan sebagai WAV 16 kHz mono | Must |
| FR-41 | Setiap event (partial, final, label speaker) dicatat ke file JSONL dengan timestamp audio dan wall-clock | Must |
| FR-42 | **Replay mode:** file WAV dapat diputar ke pipeline yang sama dengan kecepatan 1x real-time, menghasilkan output dan log yang sama seperti mode mikrofon | Must |
| FR-43 | Parameter pipeline (model, threshold, durasi, dan lainnya) dibaca dari file config, bukan hard-coded | Must |
| FR-44 | Script evaluasi menghitung WER, CER, akurasi speaker, latency, dan RTF dari log dan ground truth | Must |

---

## 6. Non-Functional Requirements

Semua angka target di bawah adalah **target desain**. Nilai sebenarnya harus diukur dan dilaporkan apa adanya, termasuk jika tidak tercapai.

| ID | Requirement | Target awal |
|---|---|---|
| NFR-01 | **Latency partial pertama**: dari awal bicara sampai teks pertama muncul | ≤ 1,5 s (GPU), ≤ 2,5 s (CPU) |
| NFR-02 | **Latency final**: dari akhir bicara sampai teks final muncul | ≤ 2 s |
| NFR-03 | Tidak ada panggilan jaringan saat inference. Model diunduh sekali, lalu aplikasi bisa jalan offline | Wajib |
| NFR-04 | **Real-Time Factor (RTF)** rata-rata < 1, artinya pemrosesan lebih cepat dari durasi audio | Wajib, idealnya < 0,5 |
| NFR-05 | Stabil untuk sesi minimal 15 menit tanpa crash dan tanpa latency yang terus bertambah | Wajib |
| NFR-06 | Konfigurasi default berjalan real-time di laptop **tanpa GPU** (CPU saja). GPU NVIDIA hanya opsional untuk model yang lebih besar. Laptop demo saat ini: HP Pavilion 14, Intel Core i5-1135G7 (4 core / 8 thread), RAM 16 GB, NVIDIA GeForce MX450 2 GB, Windows 11. Spesifikasi ini dicatat di laporan | Wajib |
| NFR-07 | **Privasi:** audio dan profil suara (data biometrik) hanya disimpan lokal, dipakai dengan persetujuan peserta, dan dihapus setelah project selesai | Wajib |
| NFR-08 | Seluruh eksperimen bisa diulang dengan hasil yang sama dari file audio dan config yang sama | Wajib |

---

## 7. Arsitektur Sistem

### 7.1 Diagram komponen

```
┌───────────────────────────────────────────────────────────────────┐
│                         BACKEND (Python)                          │
│                                                                   │
│  ┌──────────────┐    ┌──────────────┐    ┌─────────────────────┐  │
│  │ Audio Source │    │     VAD      │    │ Utterance Segmenter │  │
│  │ - Mic        ├───►│ (Silero VAD) ├───►│ (state machine)     │  │
│  │ - WAV replay │    │ per 32 ms    │    │                     │  │
│  └──────┬───────┘    └──────────────┘    └──────────┬──────────┘  │
│         │                                          │              │
│         ▼                                   buffer audio per      │
│  ┌──────────────┐                           giliran bicara        │
│  │ Session      │                    ┌─────────────┴───────────┐  │
│  │ Recorder     │                    ▼                         ▼  │
│  │ (WAV + JSONL)│          ┌──────────────────┐   ┌──────────────┐│
│  └──────────────┘          │ Streaming ASR    │   │ Speaker ID   ││
│         ▲                  │ (faster-whisper) │   │ (ECAPA-TDNN) ││
│         │                  │ partial + final  │   │ vs profil    ││
│         │                  └────────┬─────────┘   └──────┬───────┘│
│         │                           └──────────┬─────────┘        │
│         │                                      ▼                  │
│         │                           ┌──────────────────────┐      │
│         └───────────────────────────┤ Transcript Manager   │      │
│                                     │ (gabung teks + nama) │      │
│                                     └──────────┬───────────┘      │
│                                                │ events (JSON)    │
│  ┌──────────────────┐                ┌─────────▼───────────┐      │
│  │ Enrollment       │──profil──────► │ WebSocket Server    │      │
│  │ (kalibrasi)      │                │ (FastAPI)           │      │
│  └──────────────────┘                └─────────┬───────────┘      │
└────────────────────────────────────────────────┼──────────────────┘
                                                 │ ws://localhost
                                       ┌─────────▼───────────┐
                                       │ FRONTEND (React +   │
                                       │ Tailwind, browser)  │
                                       │ dialog, status,     │
                                       │ latency, edit,      │
                                       │ export              │
                                       └─────────────────────┘
```

Catatan desain:
- **Audio ditangkap di backend Python** (library `sounddevice`), bukan di browser, supaya pipeline mikrofon dan replay mode sama persis.
- Frontend hanya menampilkan data dan mengirim perintah (start, stop, enroll, export). Frontend tidak memproses audio.
- Frontend dibuat dengan **React + Tailwind CSS** (Vite) dan terhubung ke backend lewat WebSocket. Saat development, frontend dijalankan di dev server Vite. Untuk demo, hasil build frontend disajikan langsung oleh FastAPI sebagai static files, sehingga aplikasi cukup dijalankan dengan satu perintah.

### 7.2 Thread dan antrian

Proses dipisah ke beberapa thread supaya penangkapan audio tidak pernah terhambat oleh inference yang lambat:

```
[Thread 1: Capture]  callback sounddevice  ──► audio_queue (blok 32 ms)
[Thread 2: Segmenter] VAD + state machine  ──► asr_queue, spk_queue
[Thread 3: ASR worker] faster-whisper      ──► event_queue
[Thread 4: Speaker worker] ECAPA embedding ──► event_queue
[Main / async loop] Transcript Manager + WebSocket ──► browser
```

- Callback capture hanya menyalin data ke antrian. Callback tidak boleh melakukan proses berat, karena itu menyebabkan audio drop (input overflow).
- Jika ASR tertinggal, permintaan partial yang sudah usang dibuang (hanya proses buffer terbaru). Permintaan final tidak boleh dibuang.

### 7.3 Format event ke UI

```json
{"type": "partial", "utt_id": 12, "speaker": "Andi", "speaker_conf": 0.71,
 "speaker_final": false, "committed": "oke jadi untuk minggu", "tentative": "depan kita",
 "audio_start": 125.34, "emitted_at": 1694012345.123}

{"type": "final", "utt_id": 12, "speaker": "Andi", "speaker_conf": 0.78,
 "text": "Oke jadi untuk minggu depan kita bagi tugas ya.",
 "audio_start": 125.34, "audio_end": 129.10, "emitted_at": 1694012349.950}

{"type": "status", "state": "listening", "last_latency_s": 0.92, "rtf": 0.41}
```

`audio_start` dan `audio_end` dihitung dari jumlah sampel sejak sesi dimulai (jam audio). `emitted_at` adalah wall-clock. Latency dihitung dari kedua nilai ini (Bagian 11.4).

---

## 8. Penjelasan Pipeline Lengkap

Bagian ini sekaligus menjadi bahan bab **Speech Recognition Fundamentals** dan **System Design** di laporan. Setiap anggota tim harus memahami bagian ini, karena dosen bisa menanyakannya saat demo (Bagian 21.3 docx).

### 8.1 Tahap 1: Audio capture

| Parameter | Nilai | Alasan |
|---|---|---|
| Sample rate | 16.000 Hz | Whisper, Silero VAD, dan ECAPA semuanya dilatih pada audio 16 kHz |
| Channel | Mono | Satu mikrofon. Model hanya menerima mono |
| Format | float32, rentang −1..1 | Format input yang diharapkan model |
| Ukuran blok | 512 sampel (32 ms) | Ukuran frame yang diminta Silero VAD v5 pada 16 kHz |

- Jika mikrofon hanya mendukung 44,1/48 kHz, lakukan resampling ke 16 kHz (misalnya dengan `soxr` atau `scipy.signal.resample_poly`).
- **Replay mode** membaca file WAV dan mengirim blok 512 sampel setiap 32 ms. Dengan cara ini, pipeline menerima audio dengan ritme yang sama seperti mikrofon sungguhan.

### 8.2 Tahap 2: Preprocessing

Preprocessing dibuat minimal. Whisper sudah melakukan feature extraction sendiri, dan preprocessing yang agresif sering malah menurunkan akurasi.

1. **Konversi ke mono float32** dan resampling jika perlu.
2. **Normalisasi level (opsional):** peak atau RMS normalization per segmen jika suara peserta yang jauh terlalu pelan. Ini dibuktikan lewat eksperimen E4 (jarak mic), jangan langsung diaktifkan.
3. **Noise reduction:** tidak diaktifkan di baseline. Bisa dicoba sebagai eksperimen tambahan (misalnya `noisereduce`) jika noise menjadi masalah utama.

Penjelasan untuk laporan: Whisper mengubah audio menjadi **log-Mel spectrogram** 80 bin (window 25 ms, hop 10 ms), sedangkan ECAPA memakai **filterbank (Fbank)** 80 dimensi. Keduanya representasi spektral yang meniru cara telinga manusia lebih peka terhadap frekuensi rendah.

### 8.3 Tahap 3: Voice Activity Detection (VAD) dan segmentasi

**Fungsi:** menentukan kapan ada suara manusia dan kapan hening, lalu memotong audio menjadi **utterance** (satu giliran bicara).

**Model:** Silero VAD, neural network kecil yang memberi probabilitas "ada suara" untuk setiap frame 32 ms. Model ini berjalan sangat cepat di CPU.

**State machine segmenter:**

```
           prob ≥ θ_on selama ≥ min_speech
  SILENCE ─────────────────────────────────► SPEECH
     ▲                                         │
     │   hening (prob < θ_off) ≥ min_silence   │
     └─────────────────────────────────────────┘
                 (utterance selesai → FINAL)

  Saat SPEECH dan durasi ≥ max_utt  → potong paksa, mulai utterance baru
```

| Parameter | Nilai awal | Pengaruh |
|---|---|---|
| `θ_on` (threshold mulai) | 0,5 | Lebih tinggi: lebih tahan noise, tapi awal kata bisa terpotong |
| `θ_off` (threshold berhenti) | 0,35 | Hysteresis supaya status tidak berganti-ganti terus |
| `min_speech` | 250 ms | Mengabaikan bunyi pendek (batuk, ketukan meja) |
| `min_silence` | 600 ms | Lebih kecil: pergantian pembicara cepat terdeteksi, tapi satu kalimat bisa terpecah |
| `pre_roll` | 300 ms | Audio sebelum titik deteksi ikut disimpan supaya awal kata tidak hilang |
| `max_utt` | 15 s | Membatasi beban ASR. Monolog panjang dipotong menjadi beberapa utterance |

**Kenapa VAD penting:**
- Whisper hanya dijalankan pada audio berisi suara, sehingga beban komputasi berkurang.
- Whisper dikenal sering **berhalusinasi** pada audio hening atau noise (misalnya muncul teks "Terima kasih telah menonton"). VAD mencegah sebagian besar kasus ini.
- Batas utterance menjadi batas giliran bicara, yang juga dipakai untuk speaker identification.

### 8.4 Tahap 4: Streaming ASR dengan faster-whisper

**Model:** Whisper (OpenAI, open-source) melalui `faster-whisper`, implementasi CTranslate2 yang sekitar 4x lebih cepat dari implementasi asli dan mendukung kuantisasi int8.

**Arsitektur Whisper (untuk bab Fundamentals):**
- **Encoder-decoder Transformer.** Encoder membaca log-Mel spectrogram (maksimal 30 detik audio) dan menghasilkan representasi akustik. Decoder menghasilkan token teks satu per satu (autoregressive), dengan memperhatikan output encoder lewat cross-attention.
- Dilatih secara *weakly supervised* pada sekitar 680.000 jam audio multibahasa, sehingga bisa dipakai tanpa fine-tuning.
- Whisper **bukan model streaming bawaan**. Model memproses satu potongan audio sekaligus. Karena itu, perilaku real-time dibuat dengan strategi **incremental re-decoding** di bawah.

**Strategi incremental re-decoding per utterance:**

```
Waktu bicara  : |----Andi bicara----------------------------|  hening 600 ms
Buffer        : [0.8s] → [1.6s] → [2.4s] → ... → [4.0s]     → FINAL
ASR dijalankan:   H1       H2       H3            H5          final decode
Output UI     : "oke"  "oke jadi" "oke jadi untuk minggu" ... teks final
```

1. Selama status SPEECH, setiap `step` detik (nilai awal 0,8 s), ASR mentranskripsi **seluruh buffer utterance saat ini** (dari awal utterance sampai sekarang). Hasilnya adalah hipotesis partial.
2. **Stabilisasi dengan LocalAgreement-2** (dari paper whisper_streaming): kata yang sama di dua hipotesis terakhir (longest common prefix) dianggap **committed** dan tidak berubah lagi. Sisanya **tentative** (ditampilkan abu-abu). Cara ini mengurangi teks yang "berkedip" berubah-ubah.
3. Saat VAD menyatakan utterance selesai, ASR dijalankan sekali lagi pada buffer lengkap dengan setting lebih akurat. Hasilnya menjadi **final**.
4. Buffer dikosongkan dan proses mulai lagi untuk utterance berikutnya.

Beban komputasi naik seiring panjang utterance, karena buffer ditranskripsi ulang setiap langkah. Itulah alasan `max_utt` dibatasi 15 detik.

| Parameter | Partial | Final | Keterangan |
|---|---|---|---|
| Model | `base` | `small` | **Two-pass:** partial memakai model cepat sebagai preview, final memakai model yang lebih akurat sebagai teks notulen. Di laptop demo (CPU), `small` jelas lebih akurat untuk bahasa Indonesia, tapi terlalu lambat untuk partial |
| `device` | `cpu` (default) / `cuda` (opsional) | sama | Default CPU supaya tidak bergantung pada GPU dan instalasi CUDA |
| `compute_type` | `int8` (CPU) / `float16` (GPU) | sama | int8 lebih cepat di CPU dengan penurunan akurasi kecil |
| `beam_size` | 1 (greedy) | 5 | Partial butuh cepat, final butuh akurat |
| `language` | `"id"` | sama | Bahasa utama Indonesia. Istilah Inggris tetap bisa tertulis karena Whisper dilatih multibahasa. Deteksi bahasa otomatis tidak dipakai karena bisa salah memilih bahasa per potongan audio |
| `condition_on_previous_text` | False | False | Mengurangi halusinasi berulang |
| `initial_prompt` | glosarium (termasuk istilah Inggris) + nama peserta | sama | Membantu ejaan nama orang, istilah teknis, dan istilah Inggris di tengah kalimat Indonesia |
| `vad_filter` | False | False | VAD sudah dilakukan di Tahap 3 |
| `without_timestamps` | False | False | Mode tanpa timestamp + `initial_prompt` terbukti memotong teks setelah kalimat pertama (diuji pada rekaman tim). Mode timestamp memberi teks lengkap dengan waktu decode hampir sama |
| `no_speech_threshold` | 0,6 | 0,6 | Membuang segmen yang diprediksi tidak berisi bicara |

Nama peserta dimasukkan ke `initial_prompt` karena nama orang (proper noun) termasuk kesalahan paling umum pada ASR. Pengaruhnya diukur di eksperimen X3.

**Alternatif:** memakai library `whisper_streaming` (ufal) secara langsung, yang sudah mengimplementasikan LocalAgreement dengan buffer bergulir. Kelemahannya, batas utterance tidak otomatis selaras dengan giliran bicara, sehingga integrasi dengan speaker ID lebih rumit. Rekomendasi: pakai strategi per utterance di atas, dengan whisper_streaming sebagai rujukan implementasi.

**Filter halusinasi:** buang hasil final yang (a) kosong, (b) hanya tanda baca, atau (c) cocok dengan daftar frasa halusinasi umum, jika `avg_logprob` rendah. Catat setiap hasil yang dibuang di log supaya bisa dianalisis.

### 8.5 Tahap 5: Kalibrasi (enrollment) pembicara

**Model:** ECAPA-TDNN dari SpeechBrain (`speechbrain/spkrec-ecapa-voxceleb`), dilatih pada dataset VoxCeleb untuk tugas speaker verification. Output-nya **embedding 192 dimensi** per potongan audio.

**Kenapa embedding, bukan pitch:** pitch (F0) hanya mengukur tinggi nada. Pitch antarorang sering tumpang tindih (terutama sesama jenis kelamin) dan berubah sesuai intonasi. Embedding dipelajari neural network agar suara orang yang sama berdekatan dan suara orang berbeda berjauhan, dengan menangkap ciri spektral seperti timbre, resonansi saluran suara, dan pola artikulasi.

**Arsitektur ECAPA-TDNN (untuk bab Fundamentals):** Time Delay Neural Network yang ditambah blok *Squeeze-Excitation* (Res2Net), *multi-layer feature aggregation*, dan *attentive statistics pooling*. Pooling ini meringkas frame dengan durasi berapa pun menjadi satu vektor berukuran tetap, dan memberi bobot lebih besar ke frame yang informatif.

**Prosedur kalibrasi per peserta:**
1. Peserta bicara bebas atau membaca teks pendek selama durasi target (default 15 detik).
2. Ambil hanya bagian berisi suara (lewat VAD).
3. Potong menjadi window 3 detik dengan hop 1,5 detik.
4. Hitung embedding setiap window, normalisasi L2, lalu ambil rata-ratanya dan normalisasi lagi. Hasilnya adalah **profil (centroid)** peserta.
5. Hitung kualitas kalibrasi: rata-rata similarity tiap window ke centroid. Jika rendah, minta peserta mengulang.
6. Simpan file audio kalibrasi asli, supaya eksperimen durasi kalibrasi (X2) bisa dijalankan tanpa merekam ulang.

Kalibrasi hanya berupa perhitungan rata-rata vektor. Tidak ada training neural network di tahap ini.

**Teks bacaan kalibrasi:** **[isi]**, misalnya satu paragraf berbahasa sesuai bahasa meeting, sekitar 40–50 kata.

### 8.6 Tahap 6: Identifikasi pembicara saat meeting

Untuk setiap utterance:

1. **Label sementara:** ketika sudah terkumpul ≥ 1,5 detik audio bicara, hitung embedding dari buffer dan bandingkan ke semua profil.
2. **Label final:** saat utterance selesai, hitung embedding dari seluruh utterance dan putuskan label akhir.
3. **Aturan keputusan:**

```
s_i   = cosine_similarity(embedding_utterance, profil_i)   untuk setiap peserta i
best  = argmax s_i
label = nama[best]   jika  s_best ≥ τ  dan  (s_best − s_kedua) ≥ margin
        "Unknown"    jika tidak
```

| Parameter | Nilai awal | Cara menentukan |
|---|---|---|
| `τ` (threshold) | 0,45 | Tuning dari data kalibrasi dan sesi baseline: pilih nilai yang memisahkan skor "orang sama" dan "orang beda" |
| `margin` | 0,05 | Mencegah tebakan saat dua profil sama-sama mirip |
| Durasi minimum label sementara | 1,5 s | Embedding dari audio < 1 s cenderung tidak stabil |
| Utterance < 0,8 s | warisi label utterance sebelumnya jika jeda pendek, atau "Unknown" | Kata pendek seperti "iya" atau "oke" sulit dikenali |

4. **(Could, FR-23) Deteksi pergantian di dalam utterance:** untuk utterance > 6 detik, hitung embedding pada window bergeser 2 detik. Jika label window berubah secara konsisten, pecah utterance di titik itu.
5. **(Could) Adaptasi profil:** utterance dengan skor sangat tinggi bisa ditambahkan ke centroid (running average) supaya profil makin akurat seiring meeting berjalan. Fitur ini berisiko jika labelnya salah, jadi harus diuji dulu.

Label sementara bisa berubah saat label final keluar. UI harus menampilkan perubahan ini dengan jelas, misalnya label sementara ditampilkan miring.

### 8.7 Tahap 7: Transcript Manager

- Menggabungkan hasil ASR (teks) dan hasil speaker ID (nama) berdasarkan `utt_id`.
- Menjaga urutan utterance sesuai waktu audio, meskipun hasil dari dua worker datang tidak berurutan.
- Menggabungkan utterance berurutan dari pembicara yang sama dengan jeda < 1,5 detik menjadi satu baris dialog (hanya di tampilan, data aslinya tetap terpisah untuk evaluasi).
- Mengirim event ke UI dan menulis event ke log JSONL.

### 8.8 Tahap 8: UI dan export

Gambaran layar utama:

```
┌──────────────────────────────────────────────────────────────┐
│  NOTULEN LIVE · Rapat Divisi Acara           ● Recording     │
├──────────────────────────────────────────────────────────────┤
│  Peserta: ■ Andi  ■ Budi  ■ Citra                            │
├──────────────────────────────────────────────────────────────┤
│ 10:02:14  Andi  : Oke jadi untuk minggu depan kita bagi      │
│                   tugas ya.                                  │
│ 10:02:19  Budi  : Aku bisa handle bagian slide, tapi butuh   │
│                   datanya dulu.                              │
│ 10:02:25  Citra?: Datanya aku kirim besok ░░░pagi░░░         │
│                                                              │
├──────────────────────────────────────────────────────────────┤
│  Status: Speech detected   Latency: 0.9 s   RTF: 0.42        │
│  [ Pause ]  [ Stop ]  [ ★ Tandai penting ]                   │
└──────────────────────────────────────────────────────────────┘
```

(`Citra?` = label sementara, `░░░` = teks tentative.)

Format export Markdown:

```markdown
# Notulen Rapat Divisi Acara
Tanggal: 12 Sep 2026, 10:00–10:45 · Peserta: Andi, Budi, Citra

[10:02:14] **Andi**: Oke jadi untuk minggu depan kita bagi tugas ya.
[10:02:19] **Budi**: Aku bisa handle bagian slide, tapi butuh datanya dulu.
[10:02:25] ★ **Citra**: Datanya aku kirim besok pagi.
```

---

## 9. Tech Stack dan Struktur Repository

### 9.1 Tech stack

| Kebutuhan | Pilihan | Catatan |
|---|---|---|
| Bahasa | Python 3.11 | Versi yang paling aman untuk PyTorch, SpeechBrain, dan CTranslate2. Laptop demo saat ini memakai Python 3.13, jadi pasang Python 3.11 berdampingan dan buat virtual environment dengan `py -3.11 -m venv .venv` |
| Audio I/O | `sounddevice`, `soundfile` | Capture mikrofon dan baca/tulis WAV |
| VAD | Silero VAD (`silero-vad` atau `torch.hub`) | Butuh PyTorch |
| ASR | `faster-whisper` | Di Windows dengan GPU NVIDIA butuh CUDA 12 dan cuDNN 9 |
| Speaker embedding | `speechbrain` (ECAPA) | Di SpeechBrain ≥ 1.0 import dari `speechbrain.inference.speaker` |
| Numerik | `numpy`, `scipy` | Cosine similarity, resampling |
| Backend | `fastapi`, `uvicorn[standard]` (WebSocket) | Juga menyajikan hasil build frontend saat demo |
| Frontend | React + Vite + Tailwind CSS | Butuh Node.js (versi LTS) |
| Device inference | CPU (default), CUDA opsional | Lihat parameter `device` di Bagian 8.4 |
| Export | `python-docx` (opsional) | Untuk DOCX |
| Evaluasi | `jiwer` (WER/CER), `pandas`, `matplotlib` | `pyannote.metrics` opsional untuk DER |
| Anotasi ground truth | Audacity (label track) atau ELAN | Gratis |

Semua model diunduh sekali dari Hugging Face atau GitHub. Setelah itu aplikasi bisa dijalankan tanpa internet (NFR-03). Uji ini dengan mematikan Wi-Fi saat demo.

### 9.2 Struktur repository yang diusulkan

```
notulen-live/
├── README.md                  # cara install dan menjalankan
├── requirements.txt
├── config/
│   └── default.yaml           # semua parameter pipeline (FR-43)
├── app/
│   ├── audio/
│   │   ├── mic_source.py      # capture mikrofon
│   │   └── replay_source.py   # replay WAV 1x real-time (FR-42)
│   ├── vad/segmenter.py       # Silero VAD + state machine
│   ├── asr/streaming_asr.py   # faster-whisper + LocalAgreement
│   ├── speaker/
│   │   ├── enroll.py          # kalibrasi dan profil
│   │   └── identify.py        # pencocokan speaker
│   ├── transcript_manager.py
│   ├── recorder.py            # simpan WAV + log JSONL
│   ├── export/notulen.py
│   └── server.py              # FastAPI + WebSocket + static files hasil build
├── frontend/                  # React + Vite + Tailwind
│   ├── src/
│   │   ├── components/        # DialogView, SpeakerBadge, StatusBar, EnrollPanel, ...
│   │   ├── hooks/useSession.js  # koneksi WebSocket dan state transkrip
│   │   └── App.jsx
│   └── package.json
├── eval/
│   ├── run_experiment.py      # jalankan replay untuk satu kondisi
│   ├── wer.py                 # WER/CER per sesi dan per kondisi
│   ├── speaker_accuracy.py
│   ├── latency.py             # latency + RTF dari log
│   └── plots.py
├── data/                      # TIDAK di-commit (.gitignore), berisi data pribadi
│   ├── enroll/
│   ├── sessions/
│   └── ground_truth/
├── results/                   # tabel dan grafik hasil eksperimen
└── docs/
    ├── Requirements_Notulen_Live.md
    └── ai_usage_log.md
```

---

## 10. Data yang Dikumpulkan

Tidak ada data training. Semua data di bawah adalah **data evaluasi** dan **data user testing**.

### 10.1 Consent

Sebelum merekam siapa pun, minta persetujuan tertulis (Google Form sudah cukup) yang menjelaskan:
- audio dan profil suara dipakai hanya untuk tugas kuliah ini;
- data disimpan lokal dan tidak dibagikan;
- data dihapus setelah nilai keluar;
- peserta boleh menarik diri kapan saja.

Cantumkan bentuk consent di lampiran laporan.

### 10.2 Rekaman kalibrasi

- Setiap peserta rekaman: 30 detik (dipotong menjadi 5/15/30 detik untuk eksperimen X2).
- Disimpan di `data/enroll/<session_id>/<nama>.wav`.

### 10.3 Rekaman sesi meeting (data uji)

- Total target: **30–45 menit audio** dari 6–8 sesi berdurasi 5 menit.
- Topik dibuat realistis: simulasi rapat organisasi dengan agenda nyata (pembagian tugas, jadwal acara, anggaran).
- Rekam lewat aplikasi itu sendiri (FR-40), supaya audio dan log tersedia bersamaan.
- Rincian sesi per kondisi ada di Bagian 11.2.

### 10.4 Ground truth (kunci jawaban)

Untuk setiap sesi, tulis transkrip yang benar beserta waktu dan pembicaranya. Format CSV:

```csv
session_id,start,end,speaker,text
S01,3.20,7.85,Andi,oke jadi untuk minggu depan kita bagi tugas ya
S01,8.40,12.10,Budi,aku bisa handle bagian slide tapi butuh datanya dulu
```

Cara membuat:
1. Buka WAV di Audacity, buat label track, dan tandai awal-akhir setiap giliran bicara beserta nama pembicaranya.
2. Export label (Audacity menghasilkan `start<TAB>end<TAB>label`), lalu isi kolom teks dengan mendengarkan ulang.
3. Satu orang menulis, satu orang lain mengecek. Catat proses pengecekan ini sebagai bukti kualitas data.

**Aturan normalisasi teks (berlaku untuk ground truth dan output sistem sebelum WER dihitung):**
- huruf kecil semua, tanda baca dihapus;
- angka ditulis sebagai **digit** (misalnya "3 orang", "tanggal 15"), mengikuti kebiasaan output Whisper. Script WER mengubah angka yang tertulis sebagai kata (misalnya "tiga") menjadi digit di kedua sisi sebelum WER dihitung, supaya "tiga" vs "3" tidak dihitung sebagai kesalahan;
- filler (eh, em, hmm) **dihapus** dari kedua sisi;
- singkatan ditulis seperti diucapkan (misalnya "bem" bukan "badan eksekutif mahasiswa").

Ground truth **wajib** ditulis manual oleh manusia. Jangan memakai output ASR (termasuk model lain atau layanan online) sebagai ground truth, karena hasil WER menjadi tidak valid.

### 10.5 Data user testing

- Hasil kuesioner per user (Bagian 12.4)
- Lembar observasi per sesi
- Catatan atau rekaman interview (dengan izin)
- Audio dan log sesi user testing (bisa ikut dipakai sebagai data uji tambahan, dengan ground truth)

### 10.6 Dataset publik (opsional)

Hanya jika waktu cukup, sebagai pembanding:
- Bahasa Indonesia: Mozilla Common Voice (id), Google FLEURS (id_id)
- Bahasa Inggris meeting: AMI Meeting Corpus

---

## 11. Rencana Eksperimen Teknis

### 11.1 Prinsip

- Semua eksperimen dijalankan lewat **replay mode** (FR-42) pada file rekaman yang sama, sehingga perbedaan hasil hanya berasal dari kondisi atau parameter yang diuji.
- Setiap run mencatat config yang dipakai. Simpan config bersama hasilnya di `results/`.
- Hanya satu variabel yang diubah per eksperimen. Variabel lain tetap mengikuti baseline.
- Semua angka di laporan harus berasal dari run yang benar-benar dijalankan.

### 11.2 Kondisi pengujian (kondisi rekaman)

| ID | Kondisi | Setup rekaman | Hipotesis |
|---|---|---|---|
| **B** | **Baseline** | 2 orang, ruang tenang, jarak ≤ 1 m dari mic, bergiliran dengan jeda jelas | Kondisi terbaik |
| E1 | Jumlah peserta | 3 dan 4 orang | Akurasi speaker turun saat peserta bertambah |
| E2 | Suara mirip | 2–3 orang dengan jenis kelamin sama | Akurasi speaker turun. Menjawab pertanyaan "apakah pitch cukup" |
| E3 | Background noise | Ruang ramai/kantin atau noise diputar dari speaker | WER naik, VAD lebih sering salah |
| E4 | Jarak mic | Satu peserta duduk 2–3 m dari mic | WER dan akurasi speaker turun untuk peserta jauh |
| E5 | Saling menyela | Pergantian cepat tanpa jeda, sesekali overlap | Kata pertama salah label, overlap gagal ditranskripsi |

Minimal 1 sesi × 5 menit per kondisi. Idealnya 2 sesi per kondisi dengan orang berbeda.

### 11.3 Eksperimen parameter (memakai rekaman yang sudah ada)

| ID | Variabel | Nilai yang dibandingkan | Metrik utama |
|---|---|---|---|
| X1 | Ukuran model Whisper | tiny, base, small (+ medium jika GPU) | WER vs latency vs RTF (trade-off) |
| X2 | Durasi kalibrasi | 5 s, 15 s, 30 s | Akurasi speaker |
| X3 | `initial_prompt` | tanpa prompt vs nama peserta + glosarium | WER, terutama pada nama dan istilah |
| X4 | Threshold speaker `τ` | 0,3 sampai 0,6 | Akurasi speaker, persentase "Unknown" |
| X5 | `min_silence` VAD | 400, 600, 900 ms | Akurasi segmentasi dan speaker pada E5, latency final |

### 11.4 Metrik

**Akurasi transkripsi**

- **WER** = (S + D + I) / N, dengan S = substitusi, D = deletion, I = insertion, N = jumlah kata di ground truth. Dihitung dengan `jiwer` setelah normalisasi (Bagian 10.4).
- **CER** (Character Error Rate), rumus sama tetapi per karakter. Berguna untuk bahasa Indonesia yang banyak imbuhan, karena kesalahan kecil seperti "memberikan" menjadi "berikan" dihitung lebih adil.
- WER dihitung dari **teks final**, digabung per sesi, lalu dirata-rata per kondisi.

**Akurasi pembicara**

- **Speaker attribution accuracy:** setiap utterance final dari sistem dipasangkan dengan segmen ground truth yang paling banyak tumpang tindih waktunya. Utterance dihitung benar jika labelnya sama. Akurasi bisa diberi bobot durasi: `durasi utterance benar / total durasi`.
- **Unknown rate:** persentase utterance berlabel "Unknown".
- **Confusion matrix** antarpeserta, untuk melihat siapa yang paling sering tertukar dengan siapa.
- (Opsional) **DER** (Diarization Error Rate) dengan `pyannote.metrics`.

**Responsivitas** (dihitung dari log JSONL)

| Metrik | Definisi |
|---|---|
| First partial latency | `emitted_at(partial pertama) − waktu_mulai_bicara` |
| Final latency | `emitted_at(final) − waktu_akhir_bicara` |
| Speaker label latency | `emitted_at(label pertama) − waktu_mulai_bicara` |
| RTF | `total waktu proses ASR / total durasi audio yang diproses` |

Waktu mulai dan akhir bicara diambil dari ground truth (jam audio), dikonversi ke wall-clock dengan `waktu_mulai_sesi + posisi_sampel / 16000`. Dalam replay mode, konversi ini tepat karena audio dikirim dengan ritme 1x. Laporkan **median dan persentil 90 (p90)**, bukan hanya rata-rata, karena latency biasanya punya ekor panjang.

### 11.5 Error analysis

Ambil minimal 15–20 contoh kesalahan dari berbagai kondisi, lalu kelompokkan:

| Reference | Output sistem | Jenis error | Kategori |
|---|---|---|---|
| (contoh dari data asli) | | Substitution / Deletion / Insertion / Speaker salah | nama orang, istilah teknis, campur bahasa, noise, jarak, overlap, bicara cepat |

Hitung frekuensi setiap kategori, lalu hubungkan dengan feedback user (Bagian 12.6).

### 11.6 Format tabel hasil (diisi dengan hasil nyata)

| Kondisi | WER | CER | Speaker acc. | First partial p50 / p90 | Final p50 / p90 | RTF |
|---|---|---|---|---|---|---|
| B | | | | | | |
| E1 | | | | | | |
| ... | | | | | | |

---

## 12. Rencana User Testing

### 12.1 Peserta

- Minimal **5 target user**: sekretaris atau notulis organisasi mahasiswa (sesuai Bagian 3.1).
- Catat karakteristik yang relevan: pengalaman menjadi notulis (bulan/tahun), frekuensi rapat, cara mencatat saat ini (laptop, HP, kertas).
- Setiap sesi testing butuh 2–3 "peserta rapat" tambahan. Peran ini bisa diisi anggota tim atau teman, dan mereka juga dikalibrasi.

### 12.2 Setup

- Laptop aplikasi di tengah meja, ruangan rapat atau ruang kelas yang realistis.
- Agenda rapat simulasi sudah disiapkan (misalnya rencana acara, pembagian divisi, deadline).
- Satu anggota tim menjadi **fasilitator** (memberi instruksi), satu lagi menjadi **observer** (mencatat). Fasilitator tidak membantu kecuali user benar-benar macet.

### 12.3 Task

| Task | Instruksi ke user | Yang diukur |
|---|---|---|
| T1 | "Buat sesi baru dan kalibrasi suara semua peserta rapat." | Waktu selesai, kebingungan, jumlah ulang kalibrasi |
| T2 | "Jalankan aplikasi selama rapat simulasi 5–7 menit dan pantau notulennya." | Apakah user memperhatikan layar, komentar spontan |
| T3 | "Setelah rapat, periksa notulen. Perbaiki teks atau nama pembicara yang salah." | Jumlah koreksi, waktu koreksi |
| T4 | "Export notulen ke file." | Berhasil atau tidak, waktu |

Audio dan log sesi T2 disimpan. Jika sempat, buat ground truth-nya supaya WER dan akurasi speaker di kondisi user testing juga bisa dilaporkan.

### 12.4 Kuesioner (skala 1–5)

| No | Pernyataan |
|---|---|
| Q1 | Aplikasi mudah digunakan |
| Q2 | Proses kalibrasi suara mudah dan tidak merepotkan |
| Q3 | Teks muncul cukup cepat saat orang bicara (responsiveness) |
| Q4 | Isi transkrip cukup akurat untuk dijadikan notulen |
| Q5 | Nama pembicara yang ditampilkan sudah tepat |
| Q6 | Tampilan dialog mudah dibaca dan dipahami |
| Q7 | Aplikasi ini akan membantu pekerjaan saya sebagai notulis |
| Q8 | Secara keseluruhan saya puas dengan aplikasi ini |

Tambahkan **System Usability Scale (SUS)**, 10 pertanyaan standar dengan skor 0–100. SUS memberi angka usability yang bisa dibandingkan dengan acuan umum (sekitar 68 dianggap rata-rata).

### 12.5 Interview singkat (5 menit)

1. Bagian mana yang paling membantu?
2. Bagian mana yang paling mengganggu atau membingungkan?
3. Kapan kamu merasa aplikasinya salah? Seberapa parah dampaknya?
4. Apakah kamu akan memakai aplikasi ini di rapat sungguhan? Kenapa?
5. Fitur apa yang kurang?

### 12.6 Analisis dan penggabungan dengan hasil teknis

1. Buat tabel skor per user (U1–U5) dan rata-ratanya, seperti contoh di Bagian 8 docx.
2. Kelompokkan feedback kualitatif ke kategori docx: usability problems, recognition problems, latency problems, confusing interaction, useful features, missing features, overall satisfaction.
3. **Hubungkan setiap temuan user dengan bukti teknis.** Contoh pola (bukan hasil):

   > *Feedback:* beberapa user menyebut nama pembicara sering tertukar saat diskusi cepat.
   > *Bukti teknis:* akurasi speaker di kondisi E5 dibandingkan dengan baseline, dan confusion matrix-nya.
   > *Interpretasi:* pergantian pembicara tanpa jeda adalah kelemahan utama, karena VAD menggabungkan dua giliran bicara menjadi satu utterance.
   > *Rekomendasi:* FR-23 (deteksi pergantian di dalam utterance) atau `min_silence` yang lebih kecil, didukung hasil X5.

4. Hasil gabungan ini menjadi isi bab Discussion: strengths, weaknesses, limitations, dan improvements.

Semua data user testing harus berasal dari user sungguhan. Data user fiktif atau hasil AI termasuk academic misconduct menurut Bagian 21.6–21.7 docx.

---

## 13. Laporan, Evidence, dan AI Usage Log

### 13.1 Pemetaan bab laporan ke artefak

| Bab laporan (docx Bagian 15) | Sumber isi |
|---|---|
| 1. Introduction | Bagian 3 dokumen ini + hasil wawancara validasi |
| 2. Speech Recognition Fundamentals | Bagian 8 (Whisper, log-Mel, VAD, ECAPA, embedding, cosine similarity, LocalAgreement) |
| 3. System Design | Bagian 7 + diagram arsitektur |
| 4. Implementation | Bagian 9 + spesifikasi hardware + keputusan teknis beserta alasannya |
| 5. Technical Experiment | Bagian 11 + tabel dan grafik di `results/` |
| 6. User Testing | Bagian 12 + data kuesioner, observasi, interview |
| 7. Discussion | Analisis gabungan Bagian 12.6 |
| 8. Conclusion | Ringkasan temuan, ketercapaian tujuan, keterbatasan, future work (Bagian 4.2) |
| Lampiran | AI Usage Log, AI Declaration, consent form, kuesioner |

### 13.2 Checklist evidence (Bagian 16 docx)

- [ ] Screenshot aplikasi (layar kalibrasi, layar meeting saat partial muncul, layar edit, hasil export)
- [ ] Diagram arsitektur sistem
- [ ] Tabel hasil eksperimen per kondisi
- [ ] Contoh transkripsi (output vs reference)
- [ ] Hasil WER/CER dan akurasi speaker
- [ ] Hasil pengukuran latency dan RTF (dengan grafik distribusi)
- [ ] Tabel hasil user testing
- [ ] Kutipan feedback user
- [ ] Analisis feedback yang terhubung dengan hasil teknis
- [ ] Video demo singkat (disarankan, sebagai cadangan jika demo live bermasalah)

### 13.3 AI Usage Log

Isi **sepanjang project** di `docs/ai_usage_log.md`, bukan di akhir. Format minimal dari docx:

| No | AI Tool | Purpose | Prompt/Instruction Summary | Output Used | Student Verification |
|---|---|---|---|---|---|
| 1 | Kiro (Claude) | Ideation dan requirements | Membaca ketentuan tugas, rekomendasi topik, menyusun dokumen requirements dan pipeline | Draft dokumen ini | **[isi: apa yang dicek, diubah, dan diputuskan tim]** |
| 2 | | | | | |

Untuk setiap saran AI yang dipakai, catat juga verifikasinya: diuji bagaimana, hasilnya apa, apa yang diubah. Contoh: "AI menyarankan `min_silence` 600 ms. Kami menguji 400/600/900 ms di eksperimen X5 dan memilih ... karena ...". Rubrik AI (10%) menilai evaluasi kritis seperti ini.

Di akhir laporan, sertakan AI Usage Declaration sesuai teks di Bagian 21.8 docx.

---

## 14. Keputusan Desain

| No | Keputusan | Hasil | Pengaruh |
|---|---|---|---|
| D1 | Bahasa meeting | Bahasa Indonesia (`language="id"`). Istilah Inggris didukung sebisanya lewat glosarium di `initial_prompt`. Jika tetap tidak akurat, cukup bahasa Indonesia | Setting ASR, teks kalibrasi, aturan ground truth, kategori error "istilah Inggris" |
| D2 | Hardware | Konfigurasi default harus aman untuk CPU tanpa GPU, dengan menerima sedikit penurunan akurasi demi real-time | NFR-06, parameter `device` |
| D3 | Ukuran model Whisper | Two-pass, `int8` di CPU: `base` untuk partial, `small` untuk final. Konsekuensinya, latency final sekitar 2,8 s (di atas target NFR-02 2 s) dan dibahas sebagai trade-off. GPU dicatat sebagai future improvement | Trade-off akurasi vs latency (eksperimen X1) |
| D4 | Framework UI | FastAPI (backend + WebSocket) dan React + Tailwind CSS (frontend, Vite) | Bagian 7.1, 9.1, 9.2 |
| D5 | Target user | Notulis atau sekretaris dari organisasi mahasiswa mana pun, tidak terikat satu organisasi | Bagian 3.1, rekrutmen user testing |
| D6 | Mikrofon | Mic bawaan laptop | Eksperimen E3 dan E4, risiko noise ketikan (Bagian 15) |
| D7 | Penulisan angka di ground truth | Digit, dengan normalisasi kata ke digit di script WER | Bagian 10.4 |
| D8 | Laptop demo | Laptop Axel (spesifikasi di NFR-06), dipakai untuk pengembangan, pengukuran latency, dan demo | Semua angka latency dan RTF di laporan |

---

## 15. Risiko dan Mitigasi

| Risiko | Dampak | Mitigasi |
|---|---|---|
| Laptop tanpa GPU terlalu lambat | Latency tinggi, nilai komponen 30% turun | Default `base` int8 di CPU. Ukur RTF di setiap laptop. Jika masih lambat, turun ke `tiny`. Kurangi `step` partial. Pakai laptop terkuat untuk demo |
| Whisper berhalusinasi pada noise atau hening | Teks palsu di notulen | VAD sebelum ASR, `no_speech_threshold`, filter frasa halusinasi, catat kasusnya di error analysis |
| Speaker tertukar pada suara mirip | Notulen salah atribusi | Kalibrasi lebih panjang, margin rule, label "Unknown", edit manual. Dibahas sebagai weakness dengan data E2 |
| Pergantian bicara tanpa jeda | Dua orang tergabung dalam satu utterance | `min_silence` lebih kecil (X5), FR-23 jika sempat |
| Campur bahasa Indonesia–Inggris | WER naik pada istilah Inggris | Glosarium di `initial_prompt` (X3), dibahas di error analysis |
| Sulit mengumpulkan 5 notulis | Tidak memenuhi syarat user testing | Mulai rekrut sejak awal, hubungi beberapa organisasi sekaligus |
| Ground truth makan waktu lebih lama | Eksperimen terlambat | Mulai segera setelah sesi pertama direkam, batasi durasi per sesi 5 menit |
| Instalasi CUDA/cuDNN di Windows bermasalah | Waktu terbuang | Default sudah CPU. GPU (MX450) hanya dicoba sebagai eksperimen tambahan |
| Mic bawaan laptop menangkap suara ketikan, kipas, dan getaran meja | Insertion palsu, VAD terpicu, WER naik | Laptop diletakkan di tengah meja di atas alas, notulis tidak mengetik di laptop yang sama saat sesi rekaman data. Dampaknya dibahas sebagai keterbatasan, dan mic eksternal ditulis sebagai future improvement |
| Demo live gagal (mic, ruangan, laptop) | Nilai aplikasi turun | Rekam video demo cadangan, siapkan replay mode dengan file rekaman |

---

## 16. Glosarium

| Istilah | Arti |
|---|---|
| ASR | Automatic Speech Recognition, mengubah suara menjadi teks |
| Utterance | Satu potongan bicara dari satu orang di antara dua jeda |
| VAD | Voice Activity Detection, mendeteksi ada atau tidaknya suara manusia |
| Partial transcript | Teks sementara saat orang masih bicara, bisa berubah |
| Final transcript | Teks akhir setelah utterance selesai |
| Committed / tentative | Bagian partial yang sudah stabil / masih bisa berubah |
| LocalAgreement | Strategi menstabilkan partial: kata yang sama di dua hipotesis berturut-turut dianggap stabil |
| Log-Mel spectrogram | Representasi energi suara per pita frekuensi skala Mel per waktu, input Whisper |
| Speaker embedding | Vektor angka yang mewakili ciri suara seseorang |
| Enrollment / kalibrasi | Merekam suara peserta untuk membuat profil embedding-nya |
| Centroid | Rata-rata beberapa embedding, dipakai sebagai profil |
| Cosine similarity | Ukuran kemiripan dua vektor dari sudutnya (−1 sampai 1) |
| Speaker identification | Menentukan siapa pembicara dari daftar orang yang sudah dikenal |
| Diarization | Menentukan "siapa bicara kapan" tanpa tahu identitasnya sebelumnya |
| WER / CER | Word / Character Error Rate |
| DER | Diarization Error Rate |
| RTF | Real-Time Factor = waktu proses / durasi audio. Di bawah 1 berarti lebih cepat dari real-time |
| p50 / p90 | Median / persentil ke-90 |
| Replay mode | Memutar file rekaman ke pipeline dengan kecepatan seperti mikrofon, untuk eksperimen yang bisa diulang |
| Halusinasi (ASR) | Model menghasilkan teks yang tidak pernah diucapkan |

---

## 17. Referensi

Gunakan sebagai titik awal bab Fundamentals. Cek ulang setiap sitasi sebelum dimasukkan ke laporan.

- Radford, A. et al. (2022). *Robust Speech Recognition via Large-Scale Weak Supervision* (Whisper). arXiv:2212.04356
- Macháček, D., Dabre, R., Bojar, O. (2023). *Turning Whisper into Real-Time Transcription System* (whisper_streaming, LocalAgreement). arXiv:2307.14743
- Desplanques, B., Thienpondt, J., Demuynck, K. (2020). *ECAPA-TDNN: Emphasized Channel Attention, Propagation and Aggregation in TDNN Based Speaker Verification*. Interspeech 2020. arXiv:2005.07143
- Snyder, D. et al. (2018). *X-Vectors: Robust DNN Embeddings for Speaker Recognition*. ICASSP 2018
- Ravanelli, M. et al. (2021). *SpeechBrain: A General-Purpose Speech Toolkit*. arXiv:2106.04624
- Silero Team. *Silero VAD*. https://github.com/snakers4/silero-vad
- SYSTRAN. *faster-whisper*. https://github.com/SYSTRAN/faster-whisper
- ufal. *whisper_streaming*. https://github.com/ufal/whisper_streaming
- Brooke, J. (1996). *SUS: A "quick and dirty" usability scale*
- jiwer. https://github.com/jitsi/jiwer
