# Penjelasan Pipeline Notulen Live

Dokumen ini menjelaskan cara kerja aplikasi **sesuai kode yang sudah dibuat**: setiap tahap pipeline, model atau library yang dipakai, tujuannya, dan alasan pemilihannya. Isinya bisa dipakai sebagai bahan bab *Speech Recognition Fundamentals*, *System Design*, dan *Implementation* di laporan, dan sebagai persiapan jika dosen bertanya saat demo.

Semua angka pengukuran berasal dari uji yang benar-benar dijalankan di laptop demo (HP Pavilion 14, Intel i5-1135G7 4 core, RAM 16 GB, CPU saja). Angka ini **belum** hasil eksperimen resmi, karena belum ada ground truth dari sesi rapat sungguhan. Untuk laporan, ukur ulang lewat eksperimen di requirements Bagian 11.

---

## Daftar Isi

1. [Gambaran besar](#1-gambaran-besar)
2. [Tahap 1: Input audio](#2-tahap-1-input-audio)
3. [Tahap 2: Voice Activity Detection (VAD) dan segmentasi](#3-tahap-2-voice-activity-detection-vad-dan-segmentasi)
4. [Tahap 3: Transkripsi (ASR) dengan Whisper](#4-tahap-3-transkripsi-asr-dengan-whisper)
5. [Tahap 4: Kalibrasi suara (enrollment)](#5-tahap-4-kalibrasi-suara-enrollment)
6. [Tahap 5: Identifikasi pembicara](#6-tahap-5-identifikasi-pembicara)
7. [Tahap 6: Orkestrasi thread (pipeline)](#7-tahap-6-orkestrasi-thread-pipeline)
8. [Tahap 7: Penyimpanan sesi](#8-tahap-7-penyimpanan-sesi)
9. [Tahap 8: Server dan tampilan](#9-tahap-8-server-dan-tampilan)
10. [Tahap 9: Edit dan export notulen](#10-tahap-9-edit-dan-export-notulen)
11. [Cara mengukur: latency, RTF, WER](#11-cara-mengukur-latency-rtf-wer)
12. [Keputusan teknis dan buktinya](#12-keputusan-teknis-dan-buktinya)
13. [Keterbatasan yang sudah diketahui](#13-keterbatasan-yang-sudah-diketahui)
14. [Ringkasan model dan library](#14-ringkasan-model-dan-library)
15. [Glosarium](#15-glosarium)
16. [Referensi](#16-referensi)

---

## 1. Gambaran besar

**Masalah yang diselesaikan:** notulis rapat harus mendengar, mencatat isi, dan mencatat siapa yang bicara sekaligus. Aplikasi ini menuliskan isi rapat secara otomatis saat orang bicara, lengkap dengan nama pembicaranya.

**Alur singkat:** sebelum rapat, setiap peserta direkam suaranya sekitar 15 detik untuk dibuat "sidik suara". Saat rapat, audio mikrofon dipotong per giliran bicara, ditranskripsi oleh Whisper, dan dicocokkan dengan sidik suara untuk menentukan siapa yang bicara.

```
                      SEBELUM RAPAT
  Peserta bicara 15 s ──► VAD ──► ECAPA ──► profil suara per orang
                                                     │
                      SAAT RAPAT                     │
  Mikrofon ──► blok 32 ms ──► VAD + segmenter ──► utterance (satu giliran bicara)
     │                                              │
     │                       ┌──────────────────────┼─────────────────────┐
     │                       ▼                      ▼                     ▼
     │             Whisper base (partial)   Whisper small (final)   ECAPA + cocokkan profil
     │             teks sementara,          teks akhir notulen      nama pembicara
     │             tiap 0,8 s                                       (sementara + final)
     │                       └──────────────────────┼─────────────────────┘
     ▼                                              ▼
  audio.wav + events.jsonl  ◄──────────── event (partial / final / speaker / status)
                                                    │ WebSocket
                                                    ▼
                                    Browser (React): dialog live, status, latency
                                                    │ setelah Stop
                                                    ▼
                                    Editor notulen ──► export .md / .txt / .docx
```

Semua model berjalan **lokal** di laptop. Tidak ada audio yang dikirim ke internet, sesuai syarat tugas (tidak boleh memakai external Speech Recognition API).

**Tidak ada model yang di-training.** Semua model memakai versi *pretrained*. Pekerjaan project ini adalah merangkai pipeline, memilih dan men-tuning parameter, mengukur, dan menguji dengan user.

---

## 2. Tahap 1: Input audio

**File:** `app/audio/mic_source.py`, `app/audio/replay_source.py`

### Definisi
Mengambil suara dari mikrofon secara **streaming**, yaitu potongan kecil yang terus mengalir, bukan rekaman utuh yang baru diproses setelah selesai.

### Library
- **sounddevice**: membuka mikrofon dan memanggil fungsi *callback* setiap kali satu blok audio siap.
- **faster-whisper `decode_audio`** (berbasis PyAV/FFmpeg): membaca file audio format apa pun untuk replay mode, sekaligus resample ke 16 kHz mono.

### Parameter

| Parameter | Nilai | Alasan |
|---|---|---|
| Sample rate | 16.000 Hz | Whisper, Silero VAD, dan ECAPA semuanya dilatih pada audio 16 kHz |
| Channel | Mono | Satu mikrofon. Semua model menerima mono |
| Format | float32 (−1 sampai 1) | Format yang diharapkan model |
| Ukuran blok | 512 sampel = 32 ms | Silero VAD versi 5 ke atas mewajibkan frame 512 sampel pada 16 kHz |

### Cara kerja
- **Mode mikrofon:** callback hanya **menyalin** blok ke antrian (`queue`), tidak memproses apa pun. Jika callback ikut memproses (misalnya menjalankan model), driver audio bisa kehabisan buffer dan audio hilang (*input overflow*). Jumlah overflow dihitung dan ditampilkan di akhir sesi terminal.
- **Mode replay:** file audio dipotong menjadi blok 512 sampel dan dikirim dengan ritme **1x real-time** (satu blok setiap 32 ms). Jadwal kirim dihitung dari waktu mulai, bukan `sleep` tetap per blok, supaya tidak terjadi *drift*. Di akhir file ditambahkan 1 detik hening supaya kalimat terakhir sempat ditutup oleh VAD.

### Tujuan replay mode
Eksperimen bisa **diulang dengan input yang sama persis**. Satu rekaman rapat bisa diputar berkali-kali dengan parameter berbeda (misalnya model `base` vs `small`), sehingga perbedaan hasil hanya berasal dari parameter yang diubah. Pipeline yang dipakai sama persis dengan mode mikrofon, jadi angka latency-nya tetap bermakna.

---

## 3. Tahap 2: Voice Activity Detection (VAD) dan segmentasi

**File:** `app/vad/segmenter.py`

### Definisi
**VAD** menentukan apakah sebuah potongan audio berisi suara manusia atau tidak. **Segmentasi** memakai hasil VAD untuk memotong aliran audio menjadi **utterance**, yaitu satu giliran bicara di antara dua jeda.

### Model: Silero VAD (silero-vad 6.3)
- Neural network kecil (sekitar 2 MB) yang memberi **probabilitas 0–1** bahwa sebuah frame 32 ms berisi suara manusia.
- Sangat cepat di CPU, jadi bisa dijalankan untuk setiap blok.
- Dibatasi memakai **1 thread CPU** supaya sisa core dipakai Whisper.

### State machine segmenter

```
              prob ≥ 0,5 selama ≥ 250 ms
   SILENCE ───────────────────────────────► SPEECH   (utterance baru dimulai)
      ▲                                       │
      │    prob < 0,35 selama ≥ 600 ms        │
      └───────────────────────────────────────┘      (utterance selesai → final)

   Saat SPEECH dan durasi ≥ 15 s → potong paksa, langsung mulai utterance baru
```

| Parameter | Nilai | Fungsi |
|---|---|---|
| `threshold_on` | 0,5 | Probabilitas minimal untuk dianggap mulai bicara |
| `threshold_off` | 0,35 | Probabilitas di bawah ini dihitung sebagai hening. Lebih rendah dari `threshold_on` (*hysteresis*) supaya status tidak bolak-balik pada suara yang naik-turun |
| `min_speech_ms` | 250 | Bunyi lebih pendek dari ini diabaikan (batuk, ketukan meja) |
| `min_silence_ms` | 600 | Jeda selama ini dianggap akhir kalimat. Lebih kecil: teks final keluar lebih cepat, tapi satu kalimat bisa terpecah |
| `pre_roll_ms` | 300 | Audio 300 ms sebelum titik deteksi ikut disimpan supaya awal kata tidak terpotong |
| `max_utterance_s` | 15 | Batas panjang utterance supaya beban Whisper tidak terus naik saat monolog |

Hening di akhir utterance dipangkas dan hanya disisakan 200 ms.

### Waktu yang dicatat per utterance
- `audio_start`: awal utterance, termasuk pre-roll.
- `speech_onset`: perkiraan awal bicara sebenarnya (tanpa pre-roll), dipakai untuk mengukur latency.
- `audio_end`: akhir bicara, tanpa hening penutup.

Semua waktu memakai **jam audio**, yaitu jumlah sampel sejak sesi mulai dibagi 16.000. Jam ini tepat dan tidak terpengaruh beban CPU.

### Kenapa VAD penting
1. Whisper hanya dijalankan pada audio yang berisi suara, jadi beban CPU jauh berkurang.
2. Whisper dikenal sering **berhalusinasi** pada audio hening atau noise, misalnya muncul teks "Terima kasih telah menonton". VAD mencegah sebagian besar kasus ini.
3. Batas utterance menjadi batas **giliran bicara**, yang juga dipakai untuk menentukan siapa yang bicara.

---

## 4. Tahap 3: Transkripsi (ASR) dengan Whisper

**File:** `app/asr/streaming_asr.py`

### Definisi
**ASR (Automatic Speech Recognition)** mengubah suara menjadi teks.

### Model: OpenAI Whisper lewat faster-whisper

**Whisper** adalah model ASR open-source dari OpenAI (Radford dkk., 2022).

- **Arsitektur:** *encoder-decoder Transformer*.
  - Audio diubah menjadi **log-Mel spectrogram** 80 pita frekuensi (window 25 ms, hop 10 ms). Representasi ini meniru telinga manusia yang lebih peka terhadap frekuensi rendah.
  - **Encoder** membaca spectrogram dan menghasilkan representasi akustik.
  - **Decoder** menghasilkan teks token demi token (*autoregressive*). Setiap token memperhatikan output encoder lewat *cross-attention* dan token-token sebelumnya.
- **Data latih:** sekitar 680.000 jam audio multibahasa (*weakly supervised*), termasuk bahasa Indonesia. Karena itu Whisper bisa langsung dipakai tanpa fine-tuning.
- **Input selalu 30 detik:** audio yang lebih pendek di-*padding* sampai 30 detik. Akibatnya, waktu kerja encoder hampir sama berapa pun panjang audionya.

**faster-whisper** (versi 1.2.1) adalah implementasi ulang Whisper di atas **CTranslate2**, mesin inferensi yang sekitar 4x lebih cepat dari implementasi asli. CTranslate2 mendukung **kuantisasi int8**: bobot model disimpan sebagai bilangan bulat 8-bit, sehingga lebih cepat di CPU dengan penurunan akurasi kecil.

| Ukuran | Parameter | Dipakai untuk |
|---|---|---|
| `tiny` | 39 juta | Tidak dipakai (WER terlalu tinggi) |
| `base` | 74 juta | **Partial** (preview cepat) |
| `small` | 244 juta | **Final** (teks notulen) |

### Masalah: Whisper bukan model streaming
Whisper memproses satu potongan audio sekaligus. Ia tidak bisa menghasilkan kata demi kata saat audio masih masuk. Perilaku real-time dibuat dengan tiga strategi di bawah.

### Strategi 1: incremental re-decoding
Selama orang masih bicara, **setiap 0,8 detik** seluruh audio utterance dari awal sampai saat itu ditranskripsi ulang. Hasilnya adalah **partial transcript** yang terus bertambah.

```
Andi bicara : |"Oke jadi untuk minggu depan kita bagi tugas ya"|  hening 600 ms
Buffer      : [0,8 s] → [1,6 s] → [2,4 s] → ... → [3,9 s]        → FINAL
Partial     : "oke"     "oke jadi" "oke jadi untuk minggu" ...    teks akhir (small)
```

### Strategi 2: LocalAgreement-2 (stabilisasi teks partial)
Karena seluruh buffer didecode ulang, kata-kata di hipotesis baru bisa berbeda dari sebelumnya, sehingga teks di layar "berkedip". Solusinya (Macháček dkk., 2023):

- Kata yang **sama di dua hipotesis terakhir** (*longest common prefix*) dianggap **committed**. Kata committed tidak pernah ditarik kembali dan ditampilkan hitam.
- Sisanya **tentative**: masih bisa berubah dan ditampilkan abu-abu.
- Perbandingan mengabaikan huruf besar dan tanda baca.

### Strategi 3: two-pass (dua model)
- **Partial:** `base`, beam 1 (*greedy decoding*: selalu ambil kata paling mungkin). Tujuannya cepat, sebagai preview saat orang bicara.
- **Final:** `small`, beam 5 (*beam search*: menyimpan 5 kandidat kalimat terbaik sekaligus). Tujuannya akurat, karena teks final inilah yang masuk notulen.

Desain ini umum di sistem ASR streaming: model cepat untuk tampilan sementara, model akurat untuk hasil akhir. Buktinya ada di [Bagian 12](#12-keputusan-teknis-dan-buktinya).

**Fallback ke model cepat:** final memakai `base` jika:
- utterance lebih pendek dari 1,5 detik (kata pendek seperti "oke" tidak butuh model besar), atau
- sudah ada 2 atau lebih final yang mengantre (supaya antrean tidak menumpuk saat orang bergantian bicara cepat).

Model yang dipakai dicatat di log (`final_model`, `fast_reason`) supaya bisa dianalisis.

### Setting decode

| Setting | Partial | Final | Alasan |
|---|---|---|---|
| `language` | `id` | `id` | Bahasa dikunci ke Indonesia (keputusan D1). Deteksi bahasa otomatis per potongan bisa salah memilih bahasa |
| `beam_size` | 1 | 5 | Partial butuh cepat, final butuh akurat |
| `initial_prompt` | glosarium + nama peserta | sama | Lihat di bawah |
| `condition_on_previous_text` | False | False | Tidak memakai teks sebelumnya sebagai konteks, karena bisa memicu halusinasi berulang |
| `without_timestamps` | False | False | Mode tanpa timestamp memotong teks setelah kalimat pertama (Bagian 12) |
| `temperature` | [0,0] | [0,0; 0,4] | Membatasi *temperature fallback* (lihat di bawah) |
| `vad_filter` | False | False | VAD sudah dilakukan di Tahap 2 |
| `no_speech_threshold` | 0,6 | 0,6 | Segmen yang diprediksi tidak berisi bicara dibuang |

**`initial_prompt`** adalah teks yang "diperlihatkan" ke decoder seolah-olah sudah diucapkan sebelumnya. Isinya:

```
Rapat organisasi. Axel, Budi, rundown, budget, deadline, follow up.
```

Prompt ini membantu ejaan nama orang dan istilah, dan **mencegah kalimat bahasa Inggris diterjemahkan** ke bahasa Indonesia (Bagian 12). Nama peserta yang terkalibrasi dimasukkan otomatis. Glosarium diatur di `asr.glossary` pada config.

**Temperature fallback:** jika hasil decode kurang yakin (misalnya teksnya berulang-ulang), Whisper mengulang decode dengan *temperature* lebih tinggi, yaitu pemilihan kata yang lebih acak. Default faster-whisper mengulang sampai 6 kali (0,0 sampai 1,0), sehingga satu decode bisa memakan waktu berlipat. Di aplikasi ini partial tidak boleh mengulang, dan final maksimal satu kali ulang.

### Filter halusinasi
Hasil final dibuang, dan alasannya dicatat di `dropped_reason`, jika:
- kosong atau hanya tanda baca (`empty`);
- probabilitas "tidak ada bicara" > 0,6 dan rata-rata log-probabilitas < −1,0 (`no_speech`);
- berupa frasa halusinasi umum seperti "terima kasih telah menonton" dengan log-probabilitas rendah (`known_hallucination`).

---

## 5. Tahap 4: Kalibrasi suara (enrollment)

**File:** `app/speaker/enroll.py`, panel kiri UI, `scripts/enroll.py`

### Definisi
**Kalibrasi (enrollment)** adalah merekam contoh suara setiap peserta sebelum rapat, lalu mengubahnya menjadi **profil suara**: sebuah vektor angka yang mewakili ciri suara orang itu.

### Model: ECAPA-TDNN dari SpeechBrain
- **Sumber:** `speechbrain/spkrec-ecapa-voxceleb` (SpeechBrain 1.1.2), dilatih pada dataset **VoxCeleb** (ribuan orang dari video wawancara) untuk tugas *speaker verification*: memeriksa apakah dua rekaman berasal dari orang yang sama.
- **Output:** **speaker embedding** berupa vektor 192 angka per potongan audio. Model dilatih supaya embedding orang yang sama saling berdekatan dan embedding orang berbeda saling berjauhan.
- **Arsitektur** (Desplanques dkk., 2020):
  - Input: *filterbank* (Fbank) 80 dimensi, representasi spektral mirip log-Mel.
  - *TDNN (Time Delay Neural Network)*: konvolusi 1D sepanjang waktu untuk menangkap pola suara dari beberapa frame berurutan.
  - Blok *Res2Net* dengan *Squeeze-Excitation*: memberi bobot lebih besar ke channel fitur yang paling informatif.
  - *Multi-layer feature aggregation*: menggabungkan fitur dari beberapa lapisan.
  - *Attentive statistics pooling*: meringkas audio sepanjang apa pun menjadi satu vektor berukuran tetap, dengan bobot lebih besar ke frame yang informatif.
- **Kecepatan di laptop demo:** 0,16 s untuk audio 1,5 s dan 0,40 s untuk audio 5 s.

### Kenapa embedding, bukan pitch
**Pitch** (frekuensi dasar, F0) hanya mengukur tinggi-rendahnya nada. Pitch antarorang sering tumpang tindih, terutama sesama jenis kelamin, dan berubah sesuai intonasi (bertanya, antusias, capek). Embedding menangkap **warna suara** (*timbre*) secara lebih lengkap: resonansi saluran suara, cara artikulasi, dan pola spektral lain yang dipelajari model dari ribuan orang.

### Prosedur kalibrasi
1. Peserta membaca teks pendek selama durasi yang dipilih (default 15 detik). Rekaman asli disimpan di `data/enroll/`, supaya eksperimen durasi kalibrasi (X2) bisa dijalankan tanpa merekam ulang.
2. Hanya bagian berisi suara yang diambil, memakai VAD yang sama dengan pipeline. Kalibrasi **ditolak** jika suara kurang dari 60% durasi rekaman.
3. Audio suara dipotong menjadi **window 3 detik** yang bergeser setiap **1,5 detik**. Rekaman 15 detik menghasilkan sekitar 8 window.
4. Setiap window diubah menjadi embedding, lalu dinormalisasi (*L2-normalize*: panjang vektor dijadikan 1).
5. Embedding semua window **dirata-rata** lalu dinormalisasi lagi. Hasilnya adalah **centroid**, yang menjadi profil suara orang itu.
6. **Kualitas kalibrasi** = rata-rata kemiripan setiap window ke centroid. Nilai mendekati 1 berarti suaranya konsisten. Di UI, kualitas di bawah 0,75 ditandai kuning.
7. Setelah kalibrasi, semua pasangan profil dibandingkan. Jika dua profil memiliki kemiripan ≥ 0,6, UI memberi peringatan bahwa label keduanya bisa tertukar.

Kalibrasi hanya berupa **perhitungan rata-rata vektor**. Tidak ada training neural network di tahap ini, jadi prosesnya hanya beberapa detik.

Profil disimpan di `data/profiles/<nama>.npy` (vektor) dan `<nama>.json` (kualitas, durasi bicara, jumlah window).

---

## 6. Tahap 5: Identifikasi pembicara

**File:** `app/speaker/identify.py`, bagian `speaker` di `app/pipeline.py`

### Definisi
**Speaker identification** adalah menentukan siapa yang bicara dari daftar orang yang sudah dikenal (sudah dikalibrasi). Ini berbeda dari **diarization**, yang mengelompokkan suara tanpa tahu identitas orangnya ("Speaker 1", "Speaker 2"). Project ini memakai identification karena lebih akurat, lebih sederhana, dan langsung menghasilkan nama asli.

### Ukuran kemiripan: cosine similarity
Kemiripan dua vektor diukur dari sudut di antara keduanya, dengan nilai −1 sampai 1. Karena semua embedding sudah dinormalisasi, cosine similarity cukup dihitung sebagai *dot product*:

```
s_i = embedding_utterance · profil_i      untuk setiap peserta i
```

### Aturan keputusan

```
best   = peserta dengan s tertinggi
second = skor tertinggi kedua

label = nama[best]   jika  s_best ≥ 0,45  dan  (s_best − s_second) ≥ 0,05
        "Unknown"    jika tidak
```

| Parameter | Nilai | Fungsi |
|---|---|---|
| `threshold` | 0,45 | Skor minimal untuk dianggap cocok. Di bawah ini: suara tidak dikenal (`below_threshold`) |
| `margin` | 0,05 | Selisih minimal dengan kandidat kedua. Mencegah tebakan saat dua profil sama-sama mirip (`low_margin`) |

Label "Unknown" lebih baik daripada menebak salah, karena notulis bisa memperbaikinya di editor.

### Label sementara dan label final
- **Label sementara:** setelah orang bicara **1,5 detik**, embedding dihitung dari audio yang sudah ada. Di UI, nama ditampilkan miring dengan tanda "?".
- **Label final:** saat utterance selesai, embedding dihitung ulang dari seluruh utterance. Label ini lebih akurat karena audionya lebih panjang.

Alasan menunggu 1,5 detik: embedding dari audio kurang dari 1 detik cenderung tidak stabil.

### Utterance pendek dan relabel berdasarkan konteks
Kata pendek seperti "oke", "iya", atau "sure" terlalu pendek untuk dikenali dari suaranya.

- Utterance **< 0,8 detik** tidak dihitung embedding-nya dan langsung berlabel Unknown (`too_short`).
- Utterance Unknown yang **≤ 2 detik** disimpan sebagai "tertunda", lalu diputuskan setelah utterance **berikutnya** punya label yang yakin:
  - **Kandidat:** pembicara sebelum dan sesudah utterance itu, selama jedanya ≤ 1,5 detik.
  - **Pilihan:** kandidat dengan skor kemiripan tertinggi terhadap utterance itu sendiri. Jika utterance terlalu pendek sehingga tidak punya skor, pembicara berikutnya yang diutamakan.
  - Label hasil relabel dikirim sebagai event `speaker` baru dengan `reason: "context"` dan `relabel: true`.

Contoh dari uji: David berkata "Okay everyone, let's start...", lalu Zira berkata "Sure.", lalu Zira melanjutkan "I already finished the rundown...". "Sure." terlalu pendek. Jika sekadar mewarisi pembicara **sebelumnya**, labelnya salah (David). Dengan memilih tetangga yang skornya tertinggi, labelnya benar (Zira).

---

## 7. Tahap 6: Orkestrasi thread (pipeline)

**File:** `app/pipeline.py`

### Definisi
Pipeline menjalankan semua tahap di atas secara bersamaan memakai beberapa **thread**, supaya proses yang lambat (Whisper) tidak menghambat proses yang harus cepat (menangkap audio).

| Thread | Tugas | Aturan antrian |
|---|---|---|
| Callback audio (sounddevice) | Menyalin blok 32 ms ke antrian | Tidak boleh memproses apa pun |
| `processing` | Menyimpan audio, menjalankan VAD + segmenter, membuat pekerjaan untuk worker | - |
| `asr-partial` | Whisper `base` untuk teks partial | Hanya pekerjaan **terbaru** yang dikerjakan. Pekerjaan lama yang belum sempat dikerjakan langsung diganti |
| `asr-final` | Whisper `small` untuk teks final | Dikerjakan **berurutan** dan tidak pernah dibuang |
| `speaker` | ECAPA + pencocokan profil | Berurutan. Label sementara dilewati jika label final sudah diminta |

**Kenapa partial dan final dipisah ke dua thread:** saat masih satu thread, final harus menunggu partial yang sedang berjalan selesai dulu. Dengan dua thread, final bisa langsung dikerjakan, dan partial untuk kalimat berikutnya tetap berjalan.

**Kenapa partial usang dibuang:** jika CPU sedang sibuk, lebih berguna menampilkan transkripsi buffer terbaru daripada menyelesaikan antrean hasil lama.

### Event yang dihasilkan

| Event | Isi utama | Dari |
|---|---|---|
| `partial` | `utt_id`, `committed`, `tentative`, `latency_s` | `asr-partial` |
| `final` | `utt_id`, `text`, `audio_start`, `audio_end`, `final_model`, `dropped_reason` | `asr-final` |
| `speaker` | `utt_id`, `speaker`, `speaker_conf`, `speaker_final`, `reason`, `scores` | `speaker` |
| `status` | `state` (listening, speech, paused, stopped), `last_latency_s`, `rtf` | semua |

Teks dan nama pembicara dikirim sebagai event terpisah, lalu **digabung berdasarkan `utt_id`** di sisi penerima (UI dan script evaluasi). Dengan begitu teks tidak perlu menunggu nama, dan sebaliknya.

### Pause, resume, stop
- **Pause:** utterance yang sedang berjalan langsung difinalkan, lalu audio selama pause dibuang. Jam audio digeser supaya pengukuran latency tetap benar setelah resume.
- **Stop:** sumber audio dihentikan, sisa utterance difinalkan, semua worker menyelesaikan antriannya, lalu status `stopped` dikirim dan file sesi ditutup.

---

## 8. Tahap 7: Penyimpanan sesi

**File:** `app/recorder.py`

Setiap sesi disimpan di `data/sessions/<id>/`:

| File | Isi | Dipakai untuk |
|---|---|---|
| `audio.wav` | Rekaman mentah 16 kHz mono 16-bit | Replay, membuat ground truth |
| `events.jsonl` | Semua event, satu JSON per baris, langsung ditulis ke disk | Evaluasi WER, akurasi speaker, latency |
| `session.json` | Waktu mulai, sumber audio, peserta, **seluruh config yang dipakai** | Reproducibility: tahu persis setting tiap sesi |
| `transcript.json` | Hasil edit notulen oleh user | Export notulen |

Folder `data/` tidak di-commit ke GitHub karena berisi rekaman suara dan profil suara peserta (data pribadi).

---

## 9. Tahap 8: Server dan tampilan

**File:** `app/server.py`, `frontend/src/`

### Backend: FastAPI + WebSocket
- **FastAPI**: web framework Python. **Uvicorn**: server yang menjalankannya.
- **WebSocket** (`/ws`): koneksi dua arah yang tetap terbuka. Server bisa mengirim event ke browser kapan saja tanpa browser bertanya berulang-ulang (*polling*). Ini penting untuk teks yang diperbarui beberapa kali per detik.
- Model Whisper (dua ukuran) dan ECAPA **dimuat sekali** saat server menyala, lalu dipakai ulang untuk setiap sesi dan kalibrasi.
- Hanya satu sesi atau satu kalibrasi yang boleh berjalan pada satu waktu.
- Nama profil dibatasi huruf, angka, spasi, `-`, dan `_` (maksimal 30 karakter), karena nama dipakai sebagai nama file.
- Jika browser di-refresh, server mengirim ulang semua event sesi berjalan, jadi transkrip tidak hilang.

**Perintah dari browser:** `start` (dengan daftar peserta), `pause`, `resume`, `stop`, `enroll`, `delete_profile`.

### Frontend: React + Vite + Tailwind CSS
- **React**: library untuk membangun tampilan dari komponen. **Vite**: build tool. **Tailwind CSS**: styling lewat class utilitas.
- `hooks/useSession.js` mengelola koneksi WebSocket (tersambung ulang otomatis jika server restart) dan menggabungkan event berdasarkan `utt_id`. Partial yang datang terlambat tidak boleh menimpa final, dan label sementara tidak boleh menimpa label final.
- Komponen:
  - `EnrollPanel`: daftar peserta, kualitas profil, peringatan suara mirip, dan perekaman kalibrasi dengan indikator level mic.
  - `DialogView`: dialog live. Teks committed hitam, tentative abu-abu, label sementara miring dengan "?".
  - `StatusBar`: status, latency terakhir, dan RTF.
  - `NotulenEditor`: editor setelah sesi berhenti.
- Untuk demo, hasil build frontend disajikan langsung oleh FastAPI, jadi aplikasi cukup dijalankan dengan satu perintah.

---

## 10. Tahap 9: Edit dan export notulen

**File:** `app/export/notulen.py`, `frontend/src/components/NotulenEditor.jsx`

- Setelah Stop, notulen disusun dari `events.jsonl`: semua final yang tidak dibuang, digabung dengan label speaker final **terakhir** (sehingga hasil relabel ikut terpakai).
- User bisa mengisi judul, memperbaiki teks, mengganti nama pembicara, menandai poin penting (★), dan menghapus baris.
- Hasil edit disimpan di `transcript.json`. **Log asli tidak diubah**, dan teks serta label asli ikut disimpan sebagai `original_text` dan `original_speaker`. Dengan begitu WER dan akurasi speaker selalu dihitung dari output sistem, bukan dari hasil koreksi manual.
- Export: **Markdown**, **TXT**, dan **DOCX** (library `python-docx`).
- API menolak session id yang bisa keluar dari folder `data/sessions` (misalnya `../`) dan format export yang tidak dikenal.

---

## 11. Cara mengukur: latency, RTF, WER

### Latency
Selisih waktu antara kejadian di audio dan munculnya hasil di layar:

```
latency = emitted_at − (t0 + posisi_audio)
```

- `t0`: waktu jam dinding (*wall-clock*) saat jam audio = 0.
- `posisi_audio`: posisi di jam audio yang menjadi acuan.

| Metrik | Acuan | Arti |
|---|---|---|
| First partial latency | awal bicara | Berapa lama sampai teks pertama muncul setelah orang mulai bicara |
| Final latency | akhir bicara | Berapa lama sampai teks final muncul setelah orang berhenti bicara |
| Speaker label latency | awal bicara | Berapa lama sampai nama pembicara pertama muncul |

Laporkan **median (p50)** dan **persentil 90 (p90)**, bukan hanya rata-rata, karena latency sering punya "ekor panjang" (sesekali sangat lambat).

Final latency selalu minimal 0,6 detik karena VAD harus menunggu hening 600 ms sebelum yakin kalimat selesai.

### RTF (Real-Time Factor)

```
RTF = total waktu decode Whisper / durasi audio
```

RTF < 1 berarti pemrosesan lebih cepat dari audio yang masuk. Pipeline ini menjalankan dua model, jadi RTF di sini adalah gabungan partial + final.

### WER dan CER

```
WER = (S + D + I) / N
```

- S = substitusi (kata salah), D = deletion (kata hilang), I = insertion (kata tambahan).
- N = jumlah kata di ground truth (transkrip yang benar, ditulis manual).
- CER memakai rumus yang sama per karakter. CER lebih adil untuk bahasa Indonesia yang banyak imbuhan.

WER dihitung dari teks **final**, setelah normalisasi: huruf kecil, tanda baca dihapus, angka ditulis sebagai digit, filler (eh, em) dihapus. Script evaluasinya belum dibuat (`eval/`).

---

## 12. Keputusan teknis dan buktinya

Setiap keputusan di bawah diambil berdasarkan uji yang dijalankan di laptop demo. Detailnya juga tercatat di `docs/ai_usage_log.md`.

### 12.1 Ukuran model: `base` untuk partial, `small` untuk final

Benchmark dari dua rekaman suara Axel (25 detik, CPU int8, `results/benchmark_asr_cpu_*.csv`):

| Model | Decode partial (1,6 s audio) | Decode final (25 s audio) | WER indikatif |
|---|---|---|---|
| `tiny` | 0,30–0,36 s | 0,8–0,9 s | 31–33% |
| `base` | 0,57–0,61 s | 1,5–1,7 s | 21–24% |
| `small` | 1,75 s | 4,3–4,8 s | ~17% |

Lalu 14 kalimat dari rekaman mic didecode ulang dengan `base` dan `small` (`results/prelim_final_decode_base_vs_small_prompt_mic_20261130.txt`). Contoh:

| Diucapkan | `base` | `small` |
|---|---|---|
| Nama aku Budi | Namah aku budi. | Nama aku, Budi. |
| ...aku turut ayah ke kota | ...hutan ayah kekota. | ...aku turut ayah ke kota |
| naik delman istimewa | naik, belman istimewa. | naik delman istimewa |

`small` jelas lebih akurat, tapi decode partial-nya 1,75 s sehingga terlalu lambat untuk dijalankan setiap 0,8 s. Kesimpulannya: two-pass.

Hasil replay rekaman mic (56,5 s):

| Setting | First partial p50 | Final p50 / p90 | RTF |
|---|---|---|---|
| `base` saja | 1,66 s | 1,59 s / 1,83 s | 0,33 |
| Two-pass (`base` + `small`) | 1,68 s | 2,80 s / 3,02 s | 0,55 |

**Trade-off:** teks final muncul sekitar 1,2 detik lebih lambat, sebagai ganti teks notulen yang lebih akurat. Ini melewati target awal NFR-02 (≤ 2 s). Penyebab utamanya tidak ada GPU, dan ini dibahas sebagai keterbatasan.

### 12.2 `without_timestamps = False`
Gejala: kalimat "Ketiga, bendahara..." muncul di partial tapi hilang di final. Delapan kombinasi setting dibandingkan pada potongan audio yang sama. Kombinasi **mode tanpa timestamp + `initial_prompt`** membuat Whisper berhenti setelah kalimat pertama. Mode dengan timestamp memberi teks lengkap dengan waktu decode hampir sama (0,98 s vs 1,09 s).

### 12.3 Glosarium dipertahankan
Tanpa glosarium, `small` **menerjemahkan** kalimat Inggris: "What's your name? My name is Axel" menjadi "Bagaimana namanya? Nama saya Axel", dan "Nice to meet you" menjadi "Selamat jumpa!". Dengan glosarium, kalimat Inggris tetap ditulis dalam bahasa Inggris.

### 12.4 Membatasi temperature fallback
Saat tiga orang bergantian bicara cepat, final latency p90 mencapai **10,7 s**. Penelusuran log menunjukkan satu decode `small` memakan 7,6 s untuk audio 2,3 s, akibat temperature fallback. Setelah dibatasi (`[0,0; 0,4]`), final latency p90 turun ke **3,8 s**.

### 12.5 Worker partial dan final dipisah
Dengan satu thread ASR, final p50 2,95 s. Setelah dipisah, final p50 2,80 s.

### 12.6 Preview kalimat lengkap: ditolak
Dicoba: saat kalimat selesai, `base` langsung menampilkan preview kalimat lengkap sambil menunggu `small`. Hasilnya beban CPU bertambah sehingga final melambat ke 3,14 s, dan teks preview sering salah lalu berubah lagi. Ide ini dibatalkan.

### 12.7 Jumlah thread CPU dan beam size
Decode `small` pada satu kalimat 3,9 s: `cpu_threads` 4 tercepat (2,08 s, dibanding 2,44 s untuk 2 thread dan 2,52 s untuk 8 thread). Beam size 1, 2, atau 5 hampir tidak berpengaruh (1,99–2,14 s), karena waktu didominasi encoder yang selalu memproses 30 detik. Config saat ini masih memakai `cpu_threads: 0` (default CTranslate2). Nilai 4 bisa dicoba sebagai eksperimen.

### 12.8 Relabel berdasarkan konteks
Uji dengan 3 suara TTS Windows (David, Zira, Heami) dalam dialog 9 kalimat:
- Profil: kualitas 0,86–0,91, kemiripan antarprofil 0,22–0,28.
- Tanpa relabel: 2 utterance pendek ("Sure.", "Good.") berlabel Unknown.
- Dengan relabel: **11 dari 11** utterance berlabel benar.

Suara sintetis jauh lebih mudah dibedakan daripada suara orang sungguhan, jadi angka ini hanya membuktikan alurnya berjalan, bukan akurasi sebenarnya. Uji awal dengan suara Axel lewat mic laptop: kualitas profil 0,82, skor kalimat Axel 0,46–0,74, dan beberapa kalimat Axel sendiri masih berlabel Unknown. Ini tanda threshold 0,45 perlu di-tuning dengan data asli (eksperimen X4).

---

## 13. Keterbatasan yang sudah diketahui

| Keterbatasan | Penyebab | Kemungkinan perbaikan |
|---|---|---|
| Teks final ~2,8–4 s setelah bicara selesai | `small` di CPU tanpa GPU. Dua model Whisper dan ECAPA berbagi 4 core, jadi latency bervariasi antar-run | GPU, model distilasi yang lebih cepat, atau `final_model: base` jika kecepatan lebih penting |
| Dua orang bicara bersamaan tidak bisa dipisahkan | Satu mikrofon, satu utterance diberi satu label | *Speech separation* atau multi-mic (future work) |
| Pergantian pembicara tanpa jeda tergabung dalam satu utterance | VAD baru memotong setelah hening 600 ms | `min_silence_ms` lebih kecil (eksperimen X5), deteksi pergantian di dalam utterance (FR-23) |
| Kalimat Inggris penuh kadang diterjemahkan | Bahasa dikunci `id` | Glosarium berisi istilah Inggris. Istilah Inggris di tengah kalimat Indonesia umumnya aman |
| Nama orang sering salah eja ("Axel Sanjiro" menjadi "Excel Sanjiroyang") | Nama tidak umum di data latih Whisper | Nama peserta otomatis masuk `initial_prompt`, edit manual di editor |
| Mic laptop menangkap suara ketikan dan kipas | Mic bawaan, jarak ke pembicara bervariasi | Mic eksternal, laptop di tengah meja |
| Kata pendek ("oke", "iya") sulit dikenali pembicaranya | Embedding tidak stabil untuk audio < 1 s | Relabel berdasarkan konteks (sudah ada), edit manual |

---

## 14. Ringkasan model dan library

| Fungsi | Model / library | Versi | Catatan |
|---|---|---|---|
| Capture mikrofon | sounddevice | - | 16 kHz mono, blok 32 ms |
| Baca file audio | faster-whisper `decode_audio` (PyAV) | 1.2.1 | Resample ke 16 kHz mono |
| Voice Activity Detection | Silero VAD | 6.3 | Probabilitas suara per frame 32 ms |
| ASR partial | Whisper `base` via faster-whisper (CTranslate2) | 1.2.1 / 4.9.1 | int8, beam 1, tiap 0,8 s |
| ASR final | Whisper `small` via faster-whisper | 1.2.1 | int8, beam 5 |
| Speaker embedding | ECAPA-TDNN, SpeechBrain `spkrec-ecapa-voxceleb` | 1.1.2 | Vektor 192 dimensi |
| Deep learning runtime | PyTorch (CPU) | 2.15 | Untuk Silero VAD dan ECAPA |
| Backend | FastAPI + Uvicorn (WebSocket) | - | Satu proses, model dimuat sekali |
| Frontend | React 19 + Vite 6 + Tailwind CSS 4 | - | Disajikan oleh FastAPI saat demo |
| Export DOCX | python-docx | - | Selain Markdown dan TXT |
| Python | 3.11 (environment conda di `.venv`) | 3.11.18 | |

---

## 15. Glosarium

| Istilah | Arti |
|---|---|
| ASR | Automatic Speech Recognition, mengubah suara menjadi teks |
| Utterance | Satu giliran bicara dari satu orang di antara dua jeda |
| VAD | Voice Activity Detection, mendeteksi ada atau tidaknya suara manusia |
| Partial / final transcript | Teks sementara saat orang masih bicara / teks akhir setelah utterance selesai |
| Committed / tentative | Bagian teks partial yang sudah stabil / yang masih bisa berubah |
| LocalAgreement | Kata yang sama di dua hipotesis berturut-turut dianggap stabil |
| Log-Mel spectrogram | Energi suara per pita frekuensi skala Mel per waktu, input Whisper |
| Encoder-decoder Transformer | Arsitektur dengan bagian pembaca input (encoder) dan bagian penghasil output token demi token (decoder) |
| Beam search | Menyimpan beberapa kandidat kalimat terbaik sekaligus saat decode. Beam 1 = greedy |
| Temperature | Tingkat keacakan pemilihan kata saat decode. 0 = selalu pilih yang paling mungkin |
| Kuantisasi int8 | Bobot model disimpan sebagai bilangan bulat 8-bit supaya lebih cepat |
| initial_prompt | Teks konteks yang diberikan ke decoder Whisper sebelum decode |
| Halusinasi (ASR) | Model menghasilkan teks yang tidak pernah diucapkan |
| Speaker embedding | Vektor angka yang mewakili ciri suara seseorang |
| Enrollment / kalibrasi | Merekam suara peserta untuk membuat profil suaranya |
| Centroid | Rata-rata beberapa embedding, dipakai sebagai profil |
| L2-normalize | Mengubah panjang vektor menjadi 1 tanpa mengubah arahnya |
| Cosine similarity | Kemiripan dua vektor dari sudutnya, −1 sampai 1 |
| Speaker identification | Menentukan siapa pembicara dari daftar orang yang sudah dikenal |
| Diarization | Menentukan "siapa bicara kapan" tanpa tahu identitasnya |
| Two-pass | Model cepat untuk preview, model akurat untuk hasil akhir |
| WER / CER | Word / Character Error Rate |
| RTF | Real-Time Factor = waktu proses / durasi audio |
| p50 / p90 | Median / persentil ke-90 |
| Ground truth | Transkrip yang benar, ditulis manual, sebagai kunci jawaban evaluasi |
| Replay mode | Memutar file rekaman ke pipeline dengan kecepatan seperti mikrofon |
| WebSocket | Koneksi dua arah yang tetap terbuka antara browser dan server |

---

## 16. Referensi

Cek ulang setiap sitasi sebelum dimasukkan ke laporan.

- Radford, A. dkk. (2022). *Robust Speech Recognition via Large-Scale Weak Supervision*. arXiv:2212.04356 (Whisper)
- Macháček, D., Dabre, R., Bojar, O. (2023). *Turning Whisper into Real-Time Transcription System*. arXiv:2307.14743 (LocalAgreement)
- Desplanques, B., Thienpondt, J., Demuynck, K. (2020). *ECAPA-TDNN: Emphasized Channel Attention, Propagation and Aggregation in TDNN Based Speaker Verification*. Interspeech 2020. arXiv:2005.07143
- Ravanelli, M. dkk. (2021). *SpeechBrain: A General-Purpose Speech Toolkit*. arXiv:2106.04624
- Nagrani, A., Chung, J. S., Zisserman, A. (2017). *VoxCeleb: A Large-Scale Speaker Identification Dataset*. Interspeech 2017
- Silero Team. *Silero VAD*. https://github.com/snakers4/silero-vad
- SYSTRAN. *faster-whisper*. https://github.com/SYSTRAN/faster-whisper
- OpenNMT. *CTranslate2*. https://github.com/OpenNMT/CTranslate2
