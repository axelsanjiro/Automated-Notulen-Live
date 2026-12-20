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

Buka **http://localhost:8000** lalu tunggu status di bawah berubah dari "Memuat model..." menjadi **"Siap"** (bisa sampai sekitar 1 menit). Audio direkam lewat mikrofon browser. Klik **Allow** saat browser meminta izin mikrofon.

1. **Kalibrasi.** Di panel kiri, ketik nama peserta, pilih durasi (15 detik), klik **Rekam suara**, lalu bacakan teks yang muncul. Ulangi untuk setiap peserta.
2. **Pilih peserta.** Centang siapa saja yang ikut rapat.
3. **Start**, lalu bicara bergantian. Nama yang miring dengan tanda **?** adalah label sementara.
4. **Stop.** Area transkrip berubah menjadi editor notulen.
5. **Edit** judul, teks, atau nama pembicara, tandai poin penting (★), klik **Simpan**, lalu unduh **.md**, **.txt**, atau **.docx**.

Tekan **Ctrl+C** di terminal untuk mematikan server.

Identifikasi pembicara baru bermakna jika minimal **2 orang** sudah dikalibrasi. Dengan satu profil, semua suara akan berlabel orang itu atau "Unknown".

---

## Demo online lewat ngrok (orang lain mencoba dari laptopnya sendiri)

Laptop pemilik menjalankan semuanya: frontend, backend, dan model. ngrok hanya membuat link HTTPS publik yang meneruskan akses ke `localhost:8000` di laptop itu. Penguji cukup membuka link di browser, tanpa clone atau install. Audio dari mikrofon browser penguji dikirim ke laptop server lewat WebSocket.

```
Browser penguji ──HTTPS/WSS──> link ngrok ──tunnel──> laptop server (FastAPI + Whisper + ECAPA)
```

**Sekali per laptop server:** pasang ngrok (`winget install ngrok.ngrok` atau dari Microsoft Store), daftar di ngrok.com, lalu jalankan `ngrok config add-authtoken <TOKEN>`.

**Setiap kali demo:**

```powershell
cd "C:\Users\axels\Axel Documents\Documents\BINUS\Semester 5\Speech Recognition\AOL\notulen-live"
powershell -ExecutionPolicy Bypass -File .\scripts\start_public.ps1
```

Script ini menjalankan tiga langkah:
1. Menyalakan server dalam mode publik (`NOTULEN_PUBLIC=1`).
2. Menunggu model selesai dimuat (sekitar 1 menit).
3. Membuka ngrok.

Setelah muncul tulisan hijau "Server jalan. Membuka ngrok.", bagikan link di baris **Forwarding**. Untuk laptop Axel, linknya `https://wobbling-dweeb-ion.ngrok-free.dev`. Akun ngrok gratis memakai domain yang sama setiap kali dijalankan. Biarkan jendela terminal terbuka selama demo. Tekan **Ctrl+C** untuk mematikan ngrok dan server sekaligus.

Kalau ingin memakai domain lain dari dashboard ngrok: `.\scripts\start_public.ps1 -Domain nama.ngrok-free.app`.

**Checklist sebelum demo:**
- Colokkan charger dan pilih mode daya *Best performance* (Settings, System, Power). Saat uji dengan baterai dan mode *Balanced*, RTF naik dari sekitar 0,85 menjadi 1,6–2,0, sehingga teks final terlambat sekitar 5 detik.
- Atur sleep ke *Never* saat dicolok, lalu tutup tab Chrome dan aplikasi lain yang berat.
- Jalankan script sekali dan coba dari HP atau laptop lain sebelum dosen mencoba.
- Kalau mendemokan dari laptop server sendiri, buka **http://localhost:8000**. Jangan biarkan tab ini terbuka saat orang lain mencoba lewat link, karena hanya satu browser yang dilayani.

**Catatan untuk penguji:**
- Saat pertama membuka link, ngrok menampilkan halaman peringatan. Klik **Visit Site**.
- Pakai Chrome atau Edge, lalu klik **Allow** saat browser meminta izin mikrofon.
- Kalau muncul "Server sedang dipakai", tunggu saja. Halaman tersambung sendiri begitu server kosong.

**Yang berbeda di mode publik:**

| Perilaku | Mode lokal | Mode publik (`NOTULEN_PUBLIC=1`) |
|---|---|---|
| Sumber audio di UI | Mikrofon browser | Mikrofon browser |
| Mikrofon laptop server dan replay file lewat WebSocket | Boleh | Ditolak |
| Profil suara dan notulen | Satu folder bersama (`data/profiles/`) | Dipisah per browser (`data/profiles/web/<id>/`) |
| Daftar sesi dan export | Semua sesi | Hanya sesi milik browser itu |
| Browser yang terhubung bersamaan | 1 | 1 |

### Alasan desain deploy (bahan tanya jawab demo)

**Kenapa backend dijalankan di laptop sendiri dan bukan di cloud?**
- Whisper `small` dan ECAPA butuh CPU yang cukup kuat untuk real-time. Di laptop uji (i5-1135G7, 4 core), RTF sekitar 0,85, padahal syaratnya < 1 (NFR-04). Tier gratis hosting seperti Hugging Face Spaces atau Render hanya memberi sekitar 2 vCPU tanpa GPU, jadi kemungkinan besar RTF > 1 dan latency terus bertambah selama sesi.
- Requirements proyek menyatakan semua model berjalan lokal tanpa external Speech Recognition API. Dengan cara ini, transkripsi tetap dikerjakan di laptop tim.
- Rekaman dan profil suara (data biometrik, NFR-07) tetap tersimpan di laptop tim, tidak di server penyedia hosting.

**Kenapa memakai ngrok?**
- **HTTPS otomatis.** Browser hanya mengizinkan mikrofon (`getUserMedia`) di halaman HTTPS atau `localhost`. Tanpa HTTPS, penguji dari laptop lain tidak bisa merekam suara.
- **Tidak perlu IP publik atau pengaturan router.** Jaringan kampus dan rumah biasanya berada di balik NAT, jadi port forwarding tidak bisa atau sulit dilakukan. ngrok membuat koneksi keluar dari laptop ke server ngrok, sehingga tetap bisa dipakai dari jaringan seperti itu.
- **Mendukung WebSocket.** Transkrip live dan audio dikirim lewat WebSocket.
- **Link tetap.** Akun gratis mendapat satu domain statis, jadi link yang sudah dibagikan tetap berlaku setiap kali server dinyalakan ulang.
- **Kuota cukup.** Audio dikirim sekitar 32 KB/detik (PCM 16-bit, 16 kHz), atau sekitar 115 MB per jam. Kuota gratis 1 GB per bulan cukup untuk demo dan user testing.

**Alternatif yang dipertimbangkan:**

| Alternatif | Alasan tidak dipilih |
|---|---|
| Cloudflare Quick Tunnel | Fungsinya mirip, tapi link acak berubah setiap kali dijalankan tanpa domain sendiri |
| Port forwarding di router | Butuh akses router dan IP publik, dan tidak ada HTTPS sehingga mikrofon browser diblokir |
| Hosting cloud gratis (Hugging Face Spaces, Render) | CPU terlalu lemah untuk real-time, dan audio peserta tersimpan di server pihak ketiga |
| Frontend di Vercel, backend di laptop | Halaman bisa dibuka kapan saja, tapi tetap tidak berfungsi tanpa laptop menyala. Frontend dan backend jadi beda domain, sehingga cookie id menjadi *third-party cookie* yang diblokir Safari dan Firefox, CORS harus dibuka, dan halaman peringatan ngrok bisa memblokir request. Vercel juga tidak bisa menjalankan Whisper, karena fungsi serverless tidak cocok untuk proses berat yang berjalan lama dengan WebSocket |
| Paket installer (.exe) | Ukuran sekitar 1–1,5 GB, hanya Windows, dan kecepatan bergantung pada laptop penguji |

**Kenapa hanya satu orang yang bisa memakai app sekaligus?**
- **CPU sudah penuh untuk satu sesi.** Satu sesi menjalankan 4 thread (processing, ASR partial, ASR final, speaker) dan memakai CPU dengan RTF sekitar 0,85. Dua sesi bersamaan akan berebut 4 core yang sama, sehingga RTF kedua sesi > 1. Audio akan menumpuk di antrian, dan latency terus bertambah sampai transkrip tidak lagi real-time (melanggar NFR-04 dan NFR-05).
- **Model dimuat sekali dan dipakai bersama.** Whisper `base`, Whisper `small`, dan ECAPA dimuat satu kali ke RAM saat server menyala. `SessionManager` di `app/server.py` hanya menyimpan satu pipeline, satu riwayat event, dan satu status. Untuk banyak sesi, state ASR per utterance, riwayat, dan perekam harus dipisah per sesi, dan butuh beberapa instance model atau penjadwalan inference. Ini perubahan arsitektur besar yang tidak menambah nilai untuk skenario utama.
- **Sesuai skenario penggunaan.** Requirements (Bagian 3.5) menggambarkan satu laptop notulis di tengah meja untuk satu rapat. Satu sesi per server sudah sesuai skenario itu.
- **Cara kerjanya.** Browser kedua ditolak dengan kode WebSocket `4409` dan melihat "Server sedang dipakai". Halamannya mencoba tersambung lagi setiap 5 detik. Ini bukan antrean berurutan: siapa yang mencoba pertama setelah server kosong, dia yang masuk. Menutup tab otomatis menghentikan sesi atau kalibrasi orang itu, supaya server tidak terkunci oleh browser yang sudah pergi.

**Kenapa mikrofon direkam di browser?**
Sebelumnya, audio direkam di server dengan `sounddevice`. Kalau diakses dari laptop lain, yang terekam adalah mikrofon laptop server, bukan suara penguji. Sekarang alurnya seperti ini:
1. Browser merekam dengan `getUserMedia`.
2. AudioWorklet (`frontend/public/pcm-worklet.js`) mengubah audio menjadi PCM int16 16 kHz mono.
3. Audio dikirim per 100 ms sebagai frame biner WebSocket.
4. `app/audio/browser_source.py` memotong ulang audio menjadi blok 512 sampel, ukuran yang sama dengan mikrofon dan replay.

Karena antarmukanya sama, pipeline VAD, ASR, dan speaker tidak berubah sama sekali. Noise suppression, echo cancellation, dan auto gain bawaan browser dimatikan supaya audio yang masuk mirip dengan kondisi saat pipeline diuji.

**Kenapa tanpa login, dan bagaimana data penguji dipisah?**
- Supaya penguji tidak perlu akun atau password, setiap browser otomatis diberi id acak 128-bit (`POST /api/client`).
- Id disimpan di cookie `HttpOnly`, `SameSite=Strict`, dan `Secure` (di HTTPS), lalu ditandatangani HMAC. Kuncinya ada di `data/.cookie_secret`, jadi id tidak bisa dipalsukan dan tetap berlaku setelah server restart.
- Profil dan rekaman kalibrasi disimpan di `data/profiles/web/<id>/` dan `data/enroll/web/<id>/`. Setiap sesi mencatat `owner` di `session.json`. Sesi milik browser lain dijawab `404`, seolah tidak ada.

**Pengamanan lain di mode publik:**
- **Replay file ditolak.** Perintah `start` dengan `source: replay` menerima path file. Kalau dibuka ke publik, pengunjung bisa menyuruh server membaca file apa pun di laptop.
- **Mikrofon laptop server ditolak**, supaya pengunjung tidak bisa merekam ruangan tempat laptop server berada.
- **Origin WebSocket dicek**, supaya situs lain tidak bisa membuka WebSocket memakai cookie pengunjung (*cross-site WebSocket hijacking*).
- **Info sensitif disembunyikan.** `/api/health` tidak menampilkan nama profil dan id sesi. Ukuran frame audio dibatasi 64 KB.

**Keterbatasan yang perlu diakui:**
- **Laptop harus menyala**, terhubung internet, dan script harus berjalan. Kalau tidak, link tidak bisa dibuka.
- **Latency bertambah** karena audio dan event harus melewati internet dan server ngrok.
- **ngrok bisa melihat lalu lintas.** Koneksi browser ke ngrok terenkripsi (HTTPS), tapi TLS diakhiri di server ngrok, jadi secara teknis ngrok bisa melihat isinya. Untuk data rapat sungguhan, sebaiknya app dijalankan lokal tanpa tunnel.
- **Siapa pun yang punya link bisa memakai app.** Bagikan link hanya ke penguji. Kalau penguji menghapus cookie atau memakai browser lain, dia mendapat id baru dan profil lamanya tidak terlihat lagi.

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
| `audio.input_device` | null | Mikrofon server untuk script terminal (`live_transcribe.py --mic`, `enroll.py --record`). Lihat daftar dengan `python -m sounddevice`. UI web memakai mikrofon yang dipilih di browser |
| `NOTULEN_PUBLIC` (environment variable) | tidak di-set | `1` = mode publik untuk ngrok. Diset otomatis oleh `scripts/start_public.ps1` |

---

## Data yang dihasilkan

Semua tersimpan di `data/` dan **tidak di-commit**, karena berisi rekaman suara dan profil suara peserta (data pribadi, NFR-07).

```
data/
  sessions/<id>/
    audio.wav          rekaman mentah 16 kHz mono
    events.jsonl       semua event (partial, final, speaker, status) dengan timestamp, untuk evaluasi
    session.json       peserta, sumber audio, config yang dipakai, owner (id browser, mode publik)
    transcript.json    hasil edit notulen (terpisah dari log asli)
  profiles/<nama>.npy  profil suara (centroid embedding) + .json metadata
  profiles/web/<id>/   profil suara penguji mode publik, satu folder per browser
  enroll/              rekaman kalibrasi asli (untuk eksperimen durasi kalibrasi)
  enroll/web/<id>/     rekaman kalibrasi penguji mode publik
  benchmark/           rekaman benchmark
  .cookie_secret       kunci tanda tangan cookie id browser (mode publik). Jangan dibagikan
```

Untuk menghapus semua data penguji setelah user testing (NFR-07), hapus folder `data/profiles/web/` dan `data/enroll/web/`, serta folder sesi di `data/sessions/` yang `session.json`-nya punya `owner`.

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
  audio/                   sumber audio: mikrofon server, mikrofon browser (WebSocket), replay file
  vad/segmenter.py         Silero VAD + pemotongan utterance
  asr/streaming_asr.py     Whisper two-pass + LocalAgreement + filter halusinasi
  speaker/                 kalibrasi (enroll.py) dan pencocokan pembicara (identify.py)
  pipeline.py              thread processing, ASR partial, ASR final, speaker
  recorder.py              simpan audio dan log sesi
  export/notulen.py        susun, simpan edit, dan export notulen
  server.py                FastAPI: WebSocket + API notulen + sajikan frontend
frontend/src/              App, hooks/useSession.js, components (dialog, kalibrasi, editor, status)
scripts/                   live_transcribe, enroll, benchmark_asr, start_public.ps1 (demo ngrok)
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
| Mikrofon dari browser + mode publik lewat ngrok | Selesai |
| Script evaluasi (`eval/`) | Belum (masih kerangka) |

## Aturan tim

- Semua parameter diubah lewat `config/default.yaml`, bukan hard-coded.
- Jangan commit isi `data/`: rekaman dan profil suara adalah data pribadi peserta (NFR-07).
- Minta persetujuan (consent) sebelum merekam siapa pun.
- Setiap bantuan AI yang dipakai dicatat di `docs/ai_usage_log.md`, termasuk cara verifikasinya.
