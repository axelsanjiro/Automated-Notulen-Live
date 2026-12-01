# Notulen Live

Aplikasi notulen rapat real-time. Aplikasi menampilkan transkrip saat orang sedang bicara, memberi label siapa yang bicara lewat kalibrasi suara, lalu notulennya bisa diedit dan diekspor. Semua model berjalan **lokal** di laptop, tanpa external Speech Recognition API.

Final project COMP6822001 Speech Recognition. Requirements dan rencana eksperimen ada di [`docs/Requirements_Notulen_Live.md`](docs/Requirements_Notulen_Live.md). Penjelasan cara kerja setiap tahap pipeline (model, tujuan, alasan, dan hasil uji) ada di [`docs/Penjelasan_Pipeline.md`](docs/Penjelasan_Pipeline.md).

| Komponen | Model / library |
|---|---|
| Deteksi suara (VAD) | Silero VAD |
| Transkripsi | faster-whisper, two-pass: `base` untuk partial (preview cepat), `small` untuk final (teks notulen) |
| Identifikasi pembicara | SpeechBrain ECAPA-TDNN (embedding 192 dimensi + cosine similarity) |
| Backend | FastAPI + WebSocket |
| Frontend | React + Vite + Tailwind CSS |

---

## Cara mencoba (setelah setup)

```powershell
cd notulen-live
cd frontend; npm run build; cd ..   # cukup sekali, ulangi jika kode frontend berubah

# Jalankan server dengan Python dari .venv (pilih sesuai cara .venv dibuat):
.\.venv\python.exe -m uvicorn app.server:app --port 8000           # .venv dibuat dengan conda
.\.venv\Scripts\python.exe -m uvicorn app.server:app --port 8000   # .venv dibuat dengan python -m venv
```

> **Penting:** jangan jalankan dengan `python` biasa kecuali environment sudah aktif (`conda activate .\.venv` atau `.\.venv\Scripts\Activate.ps1`). Kalau tidak, yang terpanggil adalah Python sistem. Gejalanya: log server menampilkan `GET /ws 404` dan `No supported WebSocket library detected`, lalu UI menampilkan "Backend tidak terhubung".
>
> Semua perintah `python ...` di bawah juga mengasumsikan environment sudah aktif. Kalau belum, ganti `python` dengan path di atas.

Buka **http://localhost:8000** lalu tunggu status di bawah berubah dari "Memuat model..." menjadi **"Siap"** (bisa sampai sekitar 1 menit).

1. **Kalibrasi.** Di panel kiri, ketik nama peserta, pilih durasi (15 detik), klik **Rekam suara**, lalu bacakan teks yang muncul. Ulangi untuk setiap peserta.
2. **Pilih peserta.** Centang siapa saja yang ikut rapat.
3. **Start**, lalu bicara bergantian. Nama yang miring dengan tanda **?** adalah label sementara.
4. **Stop.** Area transkrip berubah menjadi editor notulen.
5. **Edit** judul, teks, atau nama pembicara, tandai poin penting (★), klik **Simpan**, lalu unduh **.md**, **.txt**, atau **.docx**.

Tekan **Ctrl+C** di terminal untuk mematikan server.

Identifikasi pembicara baru bermakna jika minimal **2 orang** sudah dikalibrasi. Dengan satu profil, semua suara akan berlabel orang itu atau "Unknown".

---

## Setup (sekali per laptop)

Butuh **Python 3.11** dan **Node.js LTS** (20 atau lebih baru). Python 3.13 belum disarankan karena kompatibilitas PyTorch dan SpeechBrain.

### 1. Environment Python

Pilih salah satu:

```powershell
# a) Python 3.11 dari python.org
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1

# b) Anaconda/Miniconda
conda create -p .\.venv python=3.11 pip
conda activate .\.venv
```

Tanpa aktivasi, panggil Python langsung: `.\.venv\Scripts\python.exe` (venv) atau `.\.venv\python.exe` (conda).

Cek environment sudah benar:

```powershell
python -c "import sys, websockets, faster_whisper; print(sys.executable)"
```

Path yang tercetak harus berada di dalam folder `.venv`. Jika muncul `ModuleNotFoundError` atau path ke Python sistem, environment belum aktif.

Jika `conda activate` tidak dikenali di terminal VS Code, jalankan sekali `conda init powershell` lalu buka terminal baru, atau pakai path langsung di atas.

### 2. Library Python

```powershell
# PyTorch versi CPU dulu (jauh lebih kecil dari versi CUDA)
pip install torch torchaudio --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements.txt
```

Model Whisper, Silero VAD, dan ECAPA diunduh otomatis saat pertama kali dipakai (sekitar 700 MB total). Setelah itu aplikasi bisa jalan tanpa internet.

### 3. Frontend

```powershell
cd frontend
npm install
npm run build
```

---

## Perintah lain

### Mode development (frontend auto-reload)

```powershell
# Terminal 1: backend
python -m uvicorn app.server:app --reload --port 8000

# Terminal 2: frontend
cd frontend
npm run dev
```

Buka http://localhost:5173. Contoh tampilan tanpa backend: http://localhost:5173/?demo

### Uji pipeline di terminal (tanpa UI)

```powershell
python scripts/live_transcribe.py --mic                          # bicara, Ctrl+C untuk berhenti
python scripts/live_transcribe.py --mic --all-profiles           # dengan identifikasi pembicara
python scripts/live_transcribe.py --mic --profiles Andi Budi     # hanya profil tertentu
python scripts/live_transcribe.py --replay rekaman.wav           # putar file dengan ritme real-time
python scripts/live_transcribe.py --replay rekaman.wav --final-model base   # bandingkan setting
```

Di akhir sesi, script menampilkan ringkasan latency, RTF, dan notulen berlabel.

### Kalibrasi suara lewat terminal

```powershell
python scripts/enroll.py --name Andi --record 15                 # rekam dari mikrofon
python scripts/enroll.py --name Andi --wav andi.wav              # dari file
python scripts/enroll.py --name Andi --wav andi.wav --max-seconds 5   # eksperimen durasi kalibrasi (X2)
python scripts/enroll.py --list                                  # daftar profil + peringatan suara mirip
```

### Benchmark kecepatan Whisper

```powershell
python scripts/benchmark_asr.py --record 25                      # rekam sambil membaca teks, uji tiny/base/small
python scripts/benchmark_asr.py --audio rekaman.wav --models base small
python scripts/benchmark_asr.py --audio rekaman.wav --device cuda   # GPU NVIDIA (butuh CUDA 12 + cuDNN 9)
```

Hasil benchmark disimpan di `results/`.

---

## Setting yang paling sering diubah

Semua parameter ada di [`config/default.yaml`](config/default.yaml). Restart server setelah mengubahnya.

| Parameter | Default | Pengaruh |
|---|---|---|
| `asr.model` / `asr.final_model` | `base` / `small` | Model partial / final. Final `base` lebih cepat (~1,6 s) tapi kurang akurat |
| `asr.partial_step_s` | 0.8 | Interval update teks partial. Lebih kecil terasa lebih responsif, tapi CPU lebih berat |
| `asr.glossary` | rundown, budget, ... | Istilah dan nama yang sering muncul. Membantu ejaan dan mencegah kalimat Inggris diterjemahkan |
| `vad.min_silence_ms` | 600 | Jeda yang dianggap akhir kalimat. Lebih kecil: final lebih cepat, tapi kalimat bisa terpecah |
| `speaker.threshold` | 0.45 | Batas kemiripan suara. Terlalu banyak "Unknown": turunkan. Sering salah orang: naikkan |
| `speaker.enroll_target_s` | 15 | Durasi kalibrasi default |
| `audio.input_device` | null | Mikrofon yang dipakai. Lihat daftar dengan `python -m sounddevice` |

---

## Data yang dihasilkan

Semua tersimpan di `data/` dan **tidak di-commit**, karena berisi rekaman suara dan profil suara peserta (data pribadi, NFR-07).

```
data/
  sessions/<id>/
    audio.wav          rekaman mentah 16 kHz mono
    events.jsonl       semua event (partial, final, speaker, status) dengan timestamp, untuk evaluasi
    session.json       peserta, sumber audio, config yang dipakai
    transcript.json    hasil edit notulen (terpisah dari log asli)
  profiles/<nama>.npy  profil suara (centroid embedding) + .json metadata
  enroll/              rekaman kalibrasi asli (untuk eksperimen durasi kalibrasi)
  benchmark/           rekaman benchmark
```

Teks asli dari sistem selalu tetap di `events.jsonl`. WER dan akurasi speaker dihitung dari file ini, bukan dari hasil edit manual.

---

## Troubleshooting

| Masalah | Solusi |
|---|---|
| Status tetap "Memuat model..." | Pertama kali, model sedang diunduh. Cek output terminal server |
| "Backend tidak terhubung" | Server belum jalan atau sudah mati. Jalankan ulang perintah `uvicorn` |
| Log server: `GET /ws 404` dan `No supported WebSocket library detected` | `python` yang terpanggil bukan Python dari `.venv`. Aktifkan environment, atau jalankan langsung `.\.venv\python.exe -m uvicorn app.server:app --port 8000` (conda) / `.\.venv\Scripts\python.exe ...` (venv) |
| Halaman http://localhost:8000 kosong / 404 | Frontend belum di-build: `cd frontend; npm run build` |
| Mikrofon salah atau tidak terdeteksi | `python -m sounddevice`, lalu isi nomor device di `audio.input_device` |
| Banyak label "Unknown" | Kalibrasi ulang di ruangan dan jarak mic yang sama dengan rapat, atau turunkan `speaker.threshold` |
| Dua orang sering tertukar | Cek peringatan "suara mirip" di panel kiri. Kalibrasi lebih lama (20-30 detik) |
| Teks final terasa lambat (~3 s) | Wajar di CPU dengan model `small`. Untuk lebih cepat: `asr.final_model: base` (akurasi turun) |

---

## Struktur

```
config/default.yaml        semua parameter pipeline
app/
  audio/                   sumber audio: mikrofon dan replay file
  vad/segmenter.py         Silero VAD + pemotongan utterance
  asr/streaming_asr.py     Whisper two-pass + LocalAgreement + filter halusinasi
  speaker/                 kalibrasi (enroll.py) dan pencocokan pembicara (identify.py)
  pipeline.py              thread processing, ASR partial, ASR final, speaker
  recorder.py              simpan audio dan log sesi
  export/notulen.py        susun, simpan edit, dan export notulen
  server.py                FastAPI: WebSocket + API notulen + sajikan frontend
frontend/src/              App, hooks/useSession.js, components (dialog, kalibrasi, editor, status)
scripts/                   live_transcribe, enroll, benchmark_asr
eval/                      WER/CER, akurasi speaker, latency (masih kerangka)
results/                   hasil benchmark dan eksperimen
docs/                      requirements dan AI Usage Log
```

## Status

| Bagian | Status |
|---|---|
| Audio capture (mic + replay), VAD, streaming ASR two-pass, recorder | Selesai |
| Backend FastAPI + WebSocket | Selesai |
| Frontend: transkrip live, status, latency, RTF, kontrol | Selesai |
| Kalibrasi dan identifikasi pembicara | Selesai. Threshold perlu di-tuning dengan suara asli (eksperimen X4) |
| Edit dan export notulen (.md, .txt, .docx) | Selesai |
| Script evaluasi (`eval/`) | Belum (masih kerangka) |

## Aturan tim

- Semua parameter diubah lewat `config/default.yaml`, bukan hard-coded.
- Jangan commit isi `data/`: rekaman dan profil suara adalah data pribadi peserta (NFR-07).
- Minta persetujuan (consent) sebelum merekam siapa pun.
- Setiap bantuan AI yang dipakai dicatat di `docs/ai_usage_log.md`, termasuk cara verifikasinya.
