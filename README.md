# Notulen Live

Aplikasi notulen meeting real-time: transkripsi lokal (faster-whisper) dan identifikasi pembicara lewat kalibrasi suara (SpeechBrain ECAPA). Final project COMP6822001 Speech Recognition.

Requirements lengkap, pipeline, dan rencana eksperimen: [`docs/Requirements_Notulen_Live.md`](docs/Requirements_Notulen_Live.md).

## Status

| Bagian | Status |
|---|---|
| Config (`config/default.yaml`) | Selesai, berisi nilai awal dari requirements |
| Benchmark kecepatan ASR (`scripts/benchmark_asr.py`) | Selesai, bisa dipakai |
| Audio capture (mic + replay), VAD, streaming ASR two-pass (`base` partial, `small` final), recorder | Selesai, diuji dengan mic dan replay rekaman |
| Backend FastAPI + WebSocket (`app/server.py`) | Selesai: start/pause/resume/stop, event partial/final/status |
| Frontend React + Tailwind (`frontend/`) | Transkrip live, status, latency, RTF, tombol kontrol |
| Kalibrasi dan identifikasi speaker (ECAPA) | Selesai: kalibrasi dari UI/terminal, label sementara + final, relabel utterance pendek dari konteks |
| Edit dan export notulen | Selesai: setelah Stop, edit teks/nama/judul, tandai poin penting, unduh .md/.txt/.docx. Teks asli tetap di log untuk evaluasi |
| Script evaluasi (`eval/`) | Kerangka |

## Setup

Butuh **Python 3.11** dan **Node.js LTS** (20 atau lebih baru).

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

### 2. Library Python

```powershell
# PyTorch versi CPU dulu (lebih kecil dari versi CUDA)
pip install torch torchaudio --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements.txt
```

Model (Whisper, Silero VAD, ECAPA) diunduh otomatis saat pertama kali dipakai. Setelah itu aplikasi bisa jalan tanpa internet.

### 3. Frontend

```powershell
cd frontend
npm install
```

## Menjalankan

### Benchmark kecepatan Whisper (lakukan di laptop masing-masing)

```powershell
# Rekam 25 detik sambil membaca teks yang ditampilkan, lalu uji tiny, base, small
python scripts/benchmark_asr.py --record 25

# Atau pakai file audio yang sudah ada
python scripts/benchmark_asr.py --audio path\ke\rekaman.wav --models base small

# Coba GPU NVIDIA (butuh CUDA 12 + cuDNN 9)
python scripts/benchmark_asr.py --audio path\ke\rekaman.wav --device cuda
```

Hasil disimpan di `results/`. Rekaman disimpan di `data/benchmark/` (tidak di-commit).

### Uji pipeline di terminal (tanpa UI)

```powershell
python scripts/live_transcribe.py --mic                 # bicara, Ctrl+C untuk berhenti
python scripts/live_transcribe.py --replay rekaman.wav  # putar file dengan ritme real-time
```

Audio dan log event setiap sesi tersimpan di `data/sessions/<id>/`.

### Kalibrasi suara lewat terminal

```powershell
python scripts/enroll.py --name Andi --record 15   # rekam dari mikrofon
python scripts/enroll.py --name Andi --wav andi.wav # dari file
python scripts/enroll.py --list
python scripts/live_transcribe.py --mic --all-profiles
```

### Aplikasi (mode development)

Dua terminal:

```powershell
# Terminal 1: backend
python -m uvicorn app.server:app --reload --port 8000

# Terminal 2: frontend
cd frontend
npm run dev
```

Buka http://localhost:5173. Untuk melihat contoh tampilan tanpa data asli: http://localhost:5173/?demo

### Aplikasi (mode demo, satu perintah)

```powershell
cd frontend; npm run build; cd ..
python -m uvicorn app.server:app --port 8000
```

Buka http://localhost:8000. FastAPI menyajikan hasil build frontend.

## Struktur

```
config/default.yaml     semua parameter pipeline
app/                    backend: audio, vad, asr, speaker, transcript, recorder, export, server
frontend/               React + Vite + Tailwind
eval/                   WER/CER, akurasi speaker, latency, grafik
scripts/                benchmark dan utilitas
data/                   audio, profil suara, ground truth (TIDAK di-commit, data pribadi)
results/                hasil eksperimen
docs/                   requirements dan AI Usage Log
```

## Aturan tim

- Semua parameter diubah lewat `config/default.yaml`, bukan hard-coded.
- Jangan commit isi `data/`: audio dan profil suara adalah data pribadi peserta (NFR-07).
- Setiap bantuan AI yang dipakai dicatat di `docs/ai_usage_log.md`, termasuk cara verifikasinya.
