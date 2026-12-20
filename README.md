# Notulen Live

Aplikasi notulen rapat real-time. Aplikasi menampilkan transkrip saat orang sedang bicara, memberi label siapa yang bicara lewat kalibrasi suara, lalu notulennya bisa diedit dan diekspor. Semua model berjalan **lokal** di laptop, tanpa external Speech Recognition API.

Final project COMP6822001 Speech Recognition.

| Komponen | Model / library |
|---|---|
| Deteksi suara (VAD) | Silero VAD |
| Transkripsi | faster-whisper, two-pass: `base` untuk partial (preview cepat), `small` untuk final (teks notulen) |
| Identifikasi pembicara | SpeechBrain ECAPA-TDNN (embedding 192 dimensi + cosine similarity) |
| Backend | FastAPI + WebSocket |
| Frontend | React + Vite + Tailwind CSS, mikrofon lewat browser (AudioWorklet) |

**Dokumentasi:**
- [`docs/Requirements_Notulen_Live.md`](docs/Requirements_Notulen_Live.md): requirements dan rencana eksperimen.
- [`docs/Penjelasan_Pipeline.md`](docs/Penjelasan_Pipeline.md): cara kerja VAD, Whisper, dan ECAPA, beserta keputusan teknis dan hasil ujinya.
- [`docs/Penjelasan_Sistem.md`](docs/Penjelasan_Sistem.md): frontend, backend, WebSocket, penyimpanan data, apa yang tetap tersimpan setelah app ditutup, dan alasan memilih ngrok.
- [`docs/ai_usage_log.md`](docs/ai_usage_log.md): AI Usage Log.

---

## Menjalankan

Lakukan [Setup](#setup-sekali-per-laptop) dulu jika belum. Semua perintah dijalankan dari folder `notulen-live`.

### Di laptop sendiri

```powershell
.\.venv\python.exe -m uvicorn app.server:app --port 8000           # .venv dari conda
.\.venv\Scripts\python.exe -m uvicorn app.server:app --port 8000   # .venv dari python -m venv
```

Buka **http://localhost:8000**, lalu tunggu status di bawah berubah dari "Memuat model..." menjadi **"Siap"** (sekitar 1 menit). Tekan **Ctrl+C** di terminal untuk mematikan server.

### Online lewat ngrok (orang lain mencoba dari laptopnya sendiri)

Laptopmu tetap menjalankan semuanya, sedangkan ngrok memberi link HTTPS publik ke `localhost:8000`.

**Sekali per laptop:** pasang ngrok (`winget install ngrok.ngrok` atau dari Microsoft Store), daftar di ngrok.com, lalu jalankan `ngrok config add-authtoken <TOKEN>`.

**Setiap kali demo:**

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\start_public.ps1
```

Setelah muncul tulisan hijau "Server jalan. Membuka ngrok.", bagikan link di baris **Forwarding**. Akun gratis memakai domain yang sama setiap kali dijalankan. Biarkan terminal terbuka selama demo, lalu tekan **Ctrl+C** untuk mematikan ngrok dan server sekaligus.

Di mode ini setiap browser datanya dipisah, hanya mikrofon browser yang bisa dipakai, dan hanya **satu orang** yang bisa memakai app sekaligus. Orang berikutnya melihat "Server sedang dipakai" dan tersambung otomatis begitu server kosong. Penjelasan dan alasannya ada di [`docs/Penjelasan_Sistem.md`](docs/Penjelasan_Sistem.md) Bagian 8 dan 11.

**Checklist sebelum demo:**
- Colokkan charger, pilih mode daya *Best performance*, atur sleep ke *Never*, lalu tutup aplikasi yang berat. Dengan baterai dan mode *Balanced*, teks final bisa terlambat sekitar 5 detik.
- Coba dulu sekali dari HP atau laptop lain.
- Kalau mendemokan dari laptop server sendiri, buka `http://localhost:8000`, lalu tutup tab itu saat orang lain mencoba lewat link.

**Untuk penguji:** klik **Visit Site** di halaman peringatan ngrok, pakai Chrome atau Edge, lalu klik **Allow** saat browser meminta izin mikrofon.

---

## Cara pakai

1. **Kalibrasi.** Di panel kiri, ketik nama peserta, pilih durasi (15 detik), klik **Rekam suara**, lalu bacakan teks yang muncul. Ulangi untuk setiap peserta.
2. **Pilih peserta.** Centang siapa saja yang ikut rapat.
3. **Start**, lalu bicara bergantian. Nama yang miring dengan tanda **?** adalah label sementara.
4. **Stop.** Area transkrip berubah menjadi editor notulen.
5. **Edit** judul, teks, atau nama pembicara, tandai poin penting (★), klik **Simpan**, lalu unduh **.md**, **.txt**, atau **.docx**.

Identifikasi pembicara baru bermakna jika minimal **2 orang** sudah dikalibrasi. Dengan satu profil, semua suara akan berlabel orang itu atau "Unknown".

Profil suara tetap tersimpan setelah tab atau server ditutup. Notulen sesi lama **tidak** bisa dibuka lagi dari UI setelah server restart, jadi export dulu sebelum menutup tab. Rinciannya ada di [`docs/Penjelasan_Sistem.md`](docs/Penjelasan_Sistem.md) Bagian 7.

---

## Setup (sekali per laptop)

Butuh **Python 3.11** dan **Node.js LTS** (20 atau lebih baru). Python 3.13 belum disarankan karena kompatibilitas PyTorch dan SpeechBrain.

```powershell
# 1. Environment Python (pilih salah satu)
py -3.11 -m venv .venv; .\.venv\Scripts\Activate.ps1           # Python dari python.org
conda create -p .\.venv python=3.11 pip; conda activate .\.venv  # Anaconda/Miniconda

# 2. Library Python (PyTorch versi CPU dulu, jauh lebih kecil dari versi CUDA)
pip install torch torchaudio --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements.txt

# 3. Frontend (ulangi npm run build setiap kali kode frontend berubah)
cd frontend; npm install; npm run build; cd ..
```

Cek environment: `python -c "import sys, websockets, faster_whisper; print(sys.executable)"` harus mencetak path di dalam `.venv`.

Model Whisper, Silero VAD, dan ECAPA diunduh otomatis saat pertama kali server dijalankan (sekitar 700 MB). Setelah itu aplikasi bisa jalan tanpa internet, kecuali saat memakai ngrok.

---

## Perintah lain

Perintah `python` di bawah mengasumsikan environment `.venv` sudah aktif.

```powershell
# Mode development: frontend auto-reload di http://localhost:5173 (contoh tampilan tanpa backend: /?demo)
python -m uvicorn app.server:app --reload --port 8000    # terminal 1
cd frontend; npm run dev                                  # terminal 2

# Uji pipeline di terminal dengan mikrofon laptop atau file (menampilkan latency, RTF, dan notulen)
python scripts/live_transcribe.py --mic --all-profiles
python scripts/live_transcribe.py --replay rekaman.wav --profiles Andi Budi

# Kalibrasi lewat terminal
python scripts/enroll.py --name Andi --record 15
python scripts/enroll.py --name Andi --wav andi.wav --max-seconds 5   # eksperimen durasi kalibrasi (X2)
python scripts/enroll.py --list

# Benchmark kecepatan Whisper (hasil di results/)
python scripts/benchmark_asr.py --audio rekaman.wav --models tiny base small
```

---

## Setting yang paling sering diubah

Semua parameter ada di [`config/default.yaml`](config/default.yaml). Restart server setelah mengubahnya.

| Parameter | Default | Pengaruh |
|---|---|---|
| `asr.final_model` | `small` | Model untuk teks final. `base` lebih cepat tapi kurang akurat. Pakai `base` kalau laptop lambat saat demo |
| `asr.partial_step_s` | 0.8 | Interval update teks partial. Lebih kecil terasa lebih responsif, tapi CPU lebih berat |
| `asr.glossary` | rundown, budget, ... | Istilah yang sering muncul. Membantu ejaan dan mencegah kalimat Inggris diterjemahkan |
| `vad.min_silence_ms` | 600 | Jeda yang dianggap akhir kalimat. Lebih kecil: final lebih cepat, tapi kalimat bisa terpecah |
| `speaker.threshold` | 0.45 | Batas kemiripan suara. Terlalu banyak "Unknown": turunkan. Sering salah orang: naikkan |
| `audio.input_device` | null | Mikrofon untuk script terminal (`python -m sounddevice` untuk daftar). UI web memakai mikrofon browser |

---

## Data

Semua data disimpan sebagai file di folder `data/` di laptop server dan **tidak di-commit**, karena berisi rekaman dan profil suara (data pribadi, NFR-07). Struktur lengkapnya ada di [`docs/Penjelasan_Sistem.md`](docs/Penjelasan_Sistem.md) Bagian 6.

| Folder | Isi |
|---|---|
| `data/profiles/` | Profil suara (`.npy` + `.json`). Mode publik: `data/profiles/web/<id-browser>/` |
| `data/enroll/` | Rekaman kalibrasi asli. Mode publik: `data/enroll/web/<id-browser>/` |
| `data/sessions/<id>/` | `audio.wav`, `events.jsonl` (log asli untuk evaluasi), `session.json`, `transcript.json` (hasil edit) |

Setelah user testing, hapus `data/profiles/web/`, `data/enroll/web/`, dan folder sesi yang `session.json`-nya punya `owner`.

---

## Troubleshooting

| Masalah | Solusi |
|---|---|
| Status tetap "Memuat model..." | Pertama kali, model sedang diunduh. Cek output terminal server |
| "Backend tidak terhubung" | Server belum jalan atau sudah mati. Jalankan ulang |
| Log server: `GET /ws 404` atau `No supported WebSocket library detected` | Yang terpanggil Python sistem, bukan `.venv`. Pakai path lengkap `.\.venv\python.exe` atau aktifkan environment |
| Halaman kosong atau 404 | Frontend belum di-build: `cd frontend; npm run build` |
| "Izin mikrofon ditolak" | Klik ikon gembok di address bar, izinkan mikrofon, lalu refresh |
| "Browser hanya mengizinkan mikrofon di halaman HTTPS" | Buka lewat `http://localhost:8000` atau link ngrok `https://`, bukan lewat IP laptop |
| "Server sedang dipakai" | Ada tab lain yang masih terbuka. Tutup tab itu, lalu tunggu beberapa detik |
| ngrok: `ERR_NGROK_334` (endpoint sudah online) | ngrok masih jalan di jendela lain. Tutup jendela itu, atau jalankan `Stop-Process -Name ngrok` |
| Port 8000 sudah dipakai | Server lama masih jalan. Tutup terminalnya, atau cari dengan `Get-NetTCPConnection -LocalPort 8000` lalu `Stop-Process -Id <OwningProcess>` |
| Banyak label "Unknown" | Kalibrasi ulang dengan mic dan jarak yang sama seperti saat rapat, atau turunkan `speaker.threshold` |
| Dua orang sering tertukar | Cek peringatan "suara mirip" di panel kiri. Kalibrasi lebih lama (20–30 detik) |
| Teks final lambat | Colokkan charger dan pilih mode *Best performance*. Kalau masih lambat: `asr.final_model: base` |

---

## Struktur

```
config/default.yaml        semua parameter
app/
  server.py                FastAPI: WebSocket, API notulen, mode publik, sajikan frontend
  pipeline.py              thread processing, ASR partial, ASR final, speaker
  audio/                   sumber audio: mikrofon browser, mikrofon server, replay file
  vad/  asr/  speaker/     Silero VAD, Whisper two-pass, kalibrasi dan identifikasi pembicara
  recorder.py              simpan audio dan log sesi
  export/notulen.py        edit dan export notulen
frontend/
  src/                     App, hooks (useSession, micCapture), komponen UI
  public/pcm-worklet.js    ubah audio mic menjadi PCM 16 kHz
scripts/                   start_public.ps1 (demo ngrok), live_transcribe, enroll, benchmark_asr
eval/                      kerangka script evaluasi (belum diimplementasi)
results/                   hasil benchmark
docs/                      requirements, penjelasan pipeline dan sistem, AI Usage Log
```

## Status

| Bagian | Status |
|---|---|
| Pipeline real-time (VAD, Whisper two-pass, speaker ID), edit dan export notulen | Selesai |
| Mikrofon browser dan demo online lewat ngrok | Selesai |
| Tuning threshold speaker dengan suara asli (eksperimen X4) | Belum |
| Script evaluasi WER, akurasi speaker, latency (`eval/`) | Belum |

## Aturan tim

- Semua parameter diubah lewat `config/default.yaml`, bukan hard-coded.
- Jangan commit isi `data/`: rekaman dan profil suara adalah data pribadi peserta (NFR-07).
- Minta persetujuan (consent) sebelum merekam siapa pun.
- Setiap bantuan AI yang dipakai dicatat di `docs/ai_usage_log.md`, termasuk cara verifikasinya.
