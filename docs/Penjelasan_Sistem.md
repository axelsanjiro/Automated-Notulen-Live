# Penjelasan Sistem Notulen Live: Frontend, Backend, dan Penyimpanan

Dokumen ini menjelaskan bagaimana aplikasi disusun, bagaimana frontend dan backend berkomunikasi, di mana data disimpan, dan data apa yang tetap ada setelah tab atau server ditutup. Cara kerja model (VAD, Whisper, ECAPA) dijelaskan terpisah di [`Penjelasan_Pipeline.md`](Penjelasan_Pipeline.md). Alasan memilih ngrok, batas satu pengguna, dan alternatif yang ditolak ada di Bagian 11.

## Daftar Isi

1. [Gambaran besar](#1-gambaran-besar)
2. [Backend](#2-backend)
3. [Frontend](#3-frontend)
4. [Komunikasi frontend dan backend](#4-komunikasi-frontend-dan-backend)
5. [Alur penggunaan dari sisi sistem](#5-alur-penggunaan-dari-sisi-sistem)
6. [Penyimpanan data](#6-penyimpanan-data)
7. [Apa yang tetap tersimpan setelah ditutup?](#7-apa-yang-tetap-tersimpan-setelah-ditutup)
8. [Mode lokal dan mode publik](#8-mode-lokal-dan-mode-publik)
9. [Build dan cara menjalankan](#9-build-dan-cara-menjalankan)
10. [Keterbatasan sistem](#10-keterbatasan-sistem)
11. [Keputusan deploy (bahan tanya jawab demo)](#11-keputusan-deploy-bahan-tanya-jawab-demo)

---

## 1. Gambaran besar

Aplikasi terdiri dari dua bagian yang berjalan di satu laptop server:

- **Backend** (Python, FastAPI): memuat model, menjalankan pipeline transkripsi dan identifikasi pembicara, menyimpan data ke disk, dan menyediakan API.
- **Frontend** (React): tampilan di browser. Frontend merekam mikrofon, mengirim audio ke backend, lalu menampilkan transkrip yang dikirim balik.

```
┌──────────────────────── Browser ────────────────────────┐
│  React UI (App.jsx, komponen)                           │
│  useSession.js  ── state aplikasi + koneksi WebSocket   │
│  micCapture.js + pcm-worklet.js ── rekam mic → PCM16    │
└───────────┬───────────────────────────────▲─────────────┘
            │ audio biner + perintah JSON   │ event JSON (partial, final, speaker, status)
            │ (WebSocket /ws)               │
            │ HTTP /api/... (notulen)       │
┌───────────▼───────────────────────────────┴─────────────┐
│  FastAPI (app/server.py)                                │
│   SessionManager ── satu sesi atau satu kalibrasi aktif │
│   BrowserSource  ── audio browser → blok 512 sampel     │
│   Pipeline       ── VAD → Whisper → ECAPA (4 thread)    │
│   SessionRecorder── tulis audio.wav + events.jsonl      │
│   notulen.py     ── edit + export md/txt/docx           │
└───────────┬─────────────────────────────────────────────┘
            ▼
        folder data/ di laptop server (profil, rekaman, sesi)
```

Frontend dan backend disajikan dari **satu alamat yang sama**. FastAPI menyajikan hasil build React (`frontend/dist`) di `/`, API di `/api/...`, dan WebSocket di `/ws`. Karena itu tidak perlu hosting frontend terpisah, dan tidak ada masalah CORS atau cookie lintas domain.

---

## 2. Backend

### 2.1 Teknologi

| Kebutuhan | Pilihan | Alasan |
|---|---|---|
| Web framework | FastAPI | Mendukung HTTP dan WebSocket dalam satu aplikasi, dan berbasis asyncio |
| Server | Uvicorn | Server ASGI standar untuk FastAPI |
| Model | faster-whisper, Silero VAD, SpeechBrain ECAPA | Lihat `Penjelasan_Pipeline.md` |
| Export Word | python-docx | Membuat file .docx tanpa Microsoft Word |
| Config | PyYAML, `config/default.yaml` | Semua parameter di satu file (FR-43) |

### 2.2 File dan tugasnya

| File | Tugas |
|---|---|
| `app/server.py` | Endpoint HTTP dan WebSocket, `SessionManager`, mode publik, dan cookie id browser |
| `app/audio/browser_source.py` | Menerima audio PCM int16 dari browser, lalu memotongnya menjadi blok 512 sampel float32 |
| `app/audio/mic_source.py` | Mikrofon laptop server (dipakai script terminal dan mode lokal lewat perintah manual) |
| `app/audio/replay_source.py` | Memutar file WAV dengan ritme real-time (untuk eksperimen) |
| `app/pipeline.py` | Thread processing, ASR partial, ASR final, dan speaker |
| `app/recorder.py` | Menulis `audio.wav`, `events.jsonl`, dan `session.json` per sesi |
| `app/speaker/enroll.py` | Kalibrasi, serta simpan dan muat profil suara |
| `app/export/notulen.py` | Menyusun notulen dari log, menyimpan hasil edit, dan export |
| `app/config.py` | Membaca `config/default.yaml` |

Ketiga sumber audio punya antarmuka yang sama: `start()`, `stop()`, dan antrian `blocks` berisi blok 512 sampel. Karena itu, pipeline tidak perlu tahu audio datang dari mikrofon browser, mikrofon server, atau file.

### 2.3 SessionManager

`SessionManager` adalah satu objek global di `app/server.py` yang memegang seluruh state server:

| Atribut | Isi | Disimpan di |
|---|---|---|
| `asr`, `encoder` | Model Whisper dan ECAPA, dimuat sekali saat server menyala | RAM |
| `profiles` | Profil suara milik browser yang sedang terhubung | RAM, dimuat dari disk |
| `owner_ws`, `owner_id` | WebSocket dan id browser yang sedang memakai app | RAM |
| `pipeline` | Pipeline sesi yang sedang berjalan (paling banyak satu) | RAM |
| `session_id`, `history` | Id sesi terakhir dan semua event-nya, untuk ditampilkan ulang saat browser tersambung lagi | RAM |
| `status` | Status terakhir (`loading`, `idle`, `listening`, dan seterusnya) | RAM |
| `enrolling` | Nama peserta yang sedang dikalibrasi | RAM |
| `audio_sink` | Tujuan frame audio dari browser: sesi atau kalibrasi | RAM |

Aturan yang dijaga `SessionManager`:
- Hanya **satu browser** yang terhubung. Browser lain ditolak dengan kode `4409`.
- Hanya **satu sesi atau satu kalibrasi** yang berjalan pada satu waktu.
- Kalau browser pemilik terputus, sesi yang memakai audio browser dihentikan dan kalibrasi dibatalkan, karena audionya tidak akan datang lagi.
- Kalau browser yang masuk berbeda dari browser sebelumnya, `session_id` dan `history` dikosongkan, lalu profil dimuat dari folder browser baru. Dengan begitu, pengguna baru tidak melihat transkrip pengguna sebelumnya.

### 2.4 Status aplikasi

```
loading ──(model dimuat)──> idle ──Start──> listening ⇄ speech
                                              │   ▲
                                         Pause│   │Resume
                                              ▼   │
                                             paused
                              Stop (dari listening/speech/paused)
                                              ▼
                                           stopped ──Start──> listening ...
error: model gagal dimuat
```

`listening` berarti menunggu suara, sedangkan `speech` berarti VAD sedang mendeteksi orang bicara. Frontend menambahkan status `disconnected` sendiri saat WebSocket putus.

### 2.5 Endpoint

| Endpoint | Fungsi |
|---|---|
| `POST /api/client` | Memberi browser id acak lewat cookie (mode publik). Di mode lokal tidak melakukan apa-apa |
| `GET /api/health` | Cek server hidup dan model sudah dimuat |
| `GET /api/sessions` | Daftar sesi milik browser ini |
| `GET /api/sessions/{id}/transcript` | Notulen: hasil edit jika ada, jika belum disusun dari log |
| `PUT /api/sessions/{id}/transcript` | Simpan hasil edit |
| `GET /api/sessions/{id}/export?format=md\|txt\|docx` | Unduh notulen |
| `WS /ws` | Perintah, audio, dan event real-time |
| `/` | File frontend hasil build |

Semua endpoint `/api/sessions/...` menolak sesi yang sedang berjalan (`409`), id sesi yang tidak valid seperti `../` (`400`), dan sesi milik browser lain di mode publik (`404`).

---

## 3. Frontend

### 3.1 Teknologi

| Kebutuhan | Pilihan | Alasan |
|---|---|---|
| Library UI | React 19 | Komponen dan state yang mudah diperbarui saat event masuk terus-menerus |
| Build tool | Vite 6 | Dev server cepat dan build menjadi file statis yang bisa disajikan FastAPI |
| Styling | Tailwind CSS 4 | Styling langsung di komponen tanpa file CSS terpisah |
| Rekam audio | Web Audio API: `getUserMedia` + AudioWorklet | Bawaan browser, tanpa library tambahan |

Frontend tidak memakai library state management, router, atau library WebSocket. State disimpan di satu custom hook (`useSession`).

### 3.2 File dan tugasnya

| File | Tugas |
|---|---|
| `src/main.jsx` | Titik masuk React |
| `src/App.jsx` | Layout utama, tombol Start/Pause/Stop, pilihan peserta, dan layar "Server sedang dipakai" |
| `src/hooks/useSession.js` | Koneksi WebSocket, sambung ulang otomatis, mengolah event menjadi state, dan mengirim perintah |
| `src/hooks/micCapture.js` | Minta izin mikrofon, membuat AudioContext, dan menyambungkan worklet |
| `public/pcm-worklet.js` | Berjalan di thread audio browser. Mengubah audio menjadi PCM int16 16 kHz, lalu mengirim potongan 100 ms |
| `src/components/EnrollPanel.jsx` | Daftar profil, peringatan suara mirip, form kalibrasi, teks bacaan, dan level mic |
| `src/components/DialogView.jsx` | Transkrip live. Teks committed berwarna hitam, tentative abu-abu |
| `src/components/SpeakerBadge.jsx` | Label nama pembicara. Label sementara ditampilkan miring dengan tanda `?` |
| `src/components/StatusBar.jsx` | Status, latency, dan RTF |
| `src/components/NotulenEditor.jsx` | Edit judul, teks, dan pembicara, tandai poin penting, simpan, dan export |

### 3.3 State di `useSession`

| State | Isi |
|---|---|
| `connected`, `busy` | WebSocket tersambung, atau ditolak karena server dipakai orang lain |
| `status` | Event status terakhir dari server |
| `utterances` | Teks per `utt_id`. Partial menimpa partial sebelumnya, lalu diganti final |
| `speakers` | Label pembicara per `utt_id`. Label final tidak bisa ditimpa label sementara yang datang terlambat |
| `sessionId` | Id sesi terakhir, dipakai editor notulen |
| `profiles` | Daftar profil dan pasangan suara yang mirip |
| `enroll` | Progres kalibrasi: detik berjalan dan level mic |

Semua state ini hanya ada di memori tab. Frontend **tidak menyimpan apa pun** di `localStorage`. Yang disimpan browser hanya cookie id (mode publik). Saat tab dibuka lagi, state dibangun ulang dari snapshot yang dikirim server (Bagian 4.3).

### 3.4 Perekaman mikrofon di browser

1. `getUserMedia` meminta izin mikrofon. Noise suppression, echo cancellation, dan auto gain dimatikan supaya audio mirip dengan kondisi saat pipeline diuji.
2. `AudioContext` dibuat dengan sample rate 16 kHz, sehingga Chrome dan Edge melakukan resample sendiri. Kalau browser menolak (misalnya Firefox), AudioContext dibuat dengan sample rate bawaan, lalu worklet menurunkan sample rate dengan merata-rata sampel.
3. `pcm-worklet.js` mengubah float32 menjadi int16 dan mengirim potongan 1.600 sampel (100 ms, 3,2 KB).
4. `useSession` mengirim potongan itu sebagai frame biner WebSocket. Audio hanya dikirim setelah perintah `start` atau `enroll` terkirim.
5. Mikrofon dimatikan saat status menjadi `stopped`, `idle`, atau `error`, saat kalibrasi selesai atau gagal, saat perintah ditolak, dan saat WebSocket putus.

Mikrofon browser hanya bisa dipakai di halaman HTTPS atau `localhost`. Inilah alasan link ngrok harus HTTPS.

---

## 4. Komunikasi frontend dan backend

### 4.1 Kenapa WebSocket

Transkrip harus muncul saat orang masih bicara. Dengan HTTP biasa, frontend harus bertanya ke server berkali-kali (polling). WebSocket membuka satu koneksi dua arah yang terus tersambung, sehingga:
- Server bisa mengirim event partial dan final begitu tersedia.
- Browser bisa mengirim audio terus-menerus di koneksi yang sama.

Notulen (baca, simpan, export) tetap memakai HTTP biasa, karena operasinya sekali jalan dan file export perlu diunduh browser.

### 4.2 Pesan dari browser ke server

| Pesan | Bentuk |
|---|---|
| Mulai sesi | `{"command": "start", "source": "browser", "participants": ["Andi", "Budi"]}` |
| Pause / resume / stop | `{"command": "pause"}`, `{"command": "resume"}`, `{"command": "stop"}` |
| Kalibrasi | `{"command": "enroll", "name": "Andi", "seconds": 15, "source": "browser"}` |
| Hapus profil | `{"command": "delete_profile", "name": "Andi"}` |
| Audio | Frame biner: PCM int16 little-endian, 16 kHz, mono, maksimal 64 KB per frame |

Setiap perintah dijawab dengan `{"type": "ack", "command": ..., "ok": true/false, "error": ...}`. Kalau `ok` bernilai `false`, frontend menampilkan pesan error dan mematikan mikrofon.

### 4.3 Pesan dari server ke browser

| Event | Kapan dikirim |
|---|---|
| `config` | Saat tersambung. Berisi `public: true/false` |
| `profiles` | Saat tersambung, dan setiap kali profil berubah |
| `session` | Saat tersambung (id sesi terakhir), dan saat sesi baru dimulai |
| `partial` | Teks sementara selama orang bicara: `committed` dan `tentative` |
| `final` | Teks final satu utterance |
| `speaker` | Label pembicara, sementara (`speaker_final: false`) atau final |
| `status` | Perubahan status, latency terakhir, dan RTF |
| `enroll_progress`, `enroll_done`, `enroll_error` | Progres dan hasil kalibrasi |
| `ack` | Jawaban setiap perintah |

Saat browser tersambung, server mengirim **snapshot**: `config`, `profiles`, `session`, semua event sesi terakhir (`history`), lalu `status`. Karena itu, me-refresh halaman tidak menghilangkan transkrip sesi yang sedang atau baru berjalan.

Format lengkap event `partial` dan `final` ada di `Requirements_Notulen_Live.md` Bagian 7.3.

### 4.4 Kode penutupan WebSocket

| Kode | Arti | Reaksi frontend |
|---|---|---|
| `4401` | Cookie id tidak ada, tidak valid, atau origin berbeda (mode publik) | Minta id baru lewat `POST /api/client`, lalu sambung ulang |
| `4409` | Server sedang dipakai browser lain | Tampilkan "Server sedang dipakai", lalu coba lagi setiap 5 detik |
| lainnya | Server mati atau jaringan putus | Status "Backend tidak terhubung", lalu coba lagi setiap 2 detik |

---

## 5. Alur penggunaan dari sisi sistem

### 5.1 Server menyala

1. `app/server.py` membaca config dan membuat `SessionManager`.
2. Thread `model-loader` memuat Whisper `base`, Whisper `small`, dan ECAPA (sekitar 1 menit), lalu profil dari disk. Status berubah dari `loading` ke `idle`.
3. Selama model dimuat, server sudah bisa melayani halaman, dan UI menampilkan "Memuat model...".

### 5.2 Browser membuka halaman

1. Browser mengunduh `index.html`, JavaScript, dan CSS dari `frontend/dist`.
2. `useSession` memanggil `POST /api/client`. Di mode publik, server membuat cookie id kalau browser belum punya.
3. `useSession` membuka WebSocket `/ws`. Server mengecek cookie, origin, dan apakah ada browser lain. Kalau lolos, server mengirim snapshot.

### 5.3 Kalibrasi

1. User mengisi nama, lalu klik **Rekam suara**. Browser meminta izin mikrofon, lalu mengirim `enroll`.
2. Server membuat `BrowserSource` dan thread `enroll`. Frame audio yang masuk dikumpulkan sampai durasi tercapai, sambil mengirim `enroll_progress` setiap 200 ms.
3. Kalau tidak ada audio selama 5 detik, kalibrasi gagal dengan pesan "Audio dari browser tidak diterima".
4. Rekaman disimpan sebagai WAV, lalu dihitung profilnya: embedding ECAPA per window, dirata-rata menjadi centroid, ditambah nilai kualitas. Profil disimpan ke disk, lalu `enroll_done` dan `profiles` dikirim.

### 5.4 Sesi rapat

1. User mencentang peserta, lalu klik **Start**. Browser menyalakan mikrofon dan mengirim `start`.
2. Server membuat id sesi (`YYYYMMDD_HHMMSS`), folder sesi, `SessionRecorder`, `BrowserSource`, dan `Pipeline` dengan profil peserta terpilih.
3. Setiap frame audio dari browser masuk ke `BrowserSource`, dipotong menjadi blok 512 sampel, lalu diproses pipeline (VAD, Whisper partial dan final, ECAPA).
4. Setiap event dikirim ke browser dan ditulis ke `events.jsonl`. Audio ditulis ke `audio.wav`.
5. **Stop**: sumber audio dihentikan, utterance terakhir tetap difinalkan, lalu status menjadi `stopped`. Browser mematikan mikrofon, dan area transkrip berubah menjadi editor.

### 5.5 Edit dan export

1. Editor memanggil `GET /api/sessions/{id}/transcript`. Kalau belum pernah diedit, server menyusun notulen dari `events.jsonl`: semua final yang tidak dibuang, ditambah label speaker final terakhir.
2. **Simpan** mengirim `PUT`. Server hanya mengambil field yang boleh diubah (judul, teks, pembicara, poin penting), lalu menulis `transcript.json`. Teks asli tetap disimpan di `original_text` dan `original_speaker`.
3. Tombol export membuka `GET /api/sessions/{id}/export?format=...`. Server membuat file .md, .txt, atau .docx dari `transcript.json`.

---

## 6. Penyimpanan data

### 6.1 Di mana data disimpan

**Semua data disimpan sebagai file di folder `data/` di laptop server.** Tidak ada database, tidak ada cloud storage, dan browser tidak menyimpan data aplikasi. Folder `data/` masuk `.gitignore`, sehingga tidak pernah ter-commit ke GitHub (NFR-07).

```
data/
  profiles/                     profil suara mode lokal
    Andi.npy                    centroid embedding ECAPA (192 angka)
    Andi.json                   {"name", "quality", "enroll_seconds", "n_windows"}
  profiles/web/<id-browser>/    profil suara mode publik, satu folder per browser
  enroll/                       rekaman kalibrasi mode lokal: Andi_20261220_150235.wav
  enroll/web/<id-browser>/      rekaman kalibrasi mode publik
  sessions/<YYYYMMDD_HHMMSS>/   satu folder per sesi rapat (lokal dan publik)
    session.json                waktu mulai, sumber audio, peserta, config, owner (id browser, mode publik)
    audio.wav                   rekaman rapat 16 kHz mono
    events.jsonl                semua event partial, final, speaker, dan status (log asli sistem)
    transcript.json             hasil edit notulen (baru ada setelah klik Simpan)
  .cookie_secret                kunci tanda tangan cookie id browser (mode publik)
```

Profil disimpan per folder browser. Sesi disimpan di satu folder bersama, dengan pemiliknya dicatat di `session.json` (`owner`).

### 6.2 Apa yang hanya ada di memori (RAM)

| Data | Hilang saat |
|---|---|
| Model Whisper dan ECAPA | Server dimatikan (dimuat ulang saat menyala) |
| `session_id` dan `history` sesi terakhir | Server dimatikan, atau browser lain masuk |
| Status dan browser yang terhubung | Server dimatikan |
| State di tab browser (transkrip yang tampil, progres kalibrasi) | Tab ditutup atau di-refresh (dibangun ulang dari snapshot server) |

### 6.3 Kenapa log asli dan hasil edit dipisah

`events.jsonl` adalah output asli sistem dan tidak pernah diubah. `transcript.json` berisi hasil koreksi manual user. Pemisahan ini dibutuhkan untuk evaluasi: WER dan akurasi speaker harus dihitung dari output sistem, bukan dari teks yang sudah dikoreksi manusia.

### 6.4 Kalibrasi ulang dengan nama yang sama

Profil `.npy` dan `.json` dengan nama yang sama **ditimpa** oleh hasil kalibrasi terbaru. Rekaman WAV kalibrasi tidak ditimpa, karena nama filenya memakai timestamp.

---

## 7. Apa yang tetap tersimpan setelah ditutup?

| Kejadian | Profil suara (kalibrasi) | Sesi yang sedang berjalan | Notulen sesi terakhir di UI | File sesi di disk |
|---|---|---|---|---|
| Refresh halaman, server tetap jalan | Tetap | Tetap berjalan, transkrip tampil lagi dari snapshot | Tampil | Tetap |
| Tab ditutup lalu dibuka lagi (browser sama), server tetap jalan | Tetap | **Dihentikan** saat tab ditutup. Audio sampai saat itu tetap tersimpan | Tampil sebagai editor, selama belum ada browser lain yang masuk di antaranya | Tetap |
| Kalibrasi sedang berjalan lalu tab ditutup | Kalibrasi dibatalkan, profil tidak dibuat | - | - | - |
| Browser lain masuk setelah kamu keluar | Tetap (milikmu tidak terlihat oleh dia) | - | Kosong saat kamu kembali | Tetap |
| Server dimatikan (Ctrl+C) lalu dinyalakan lagi | **Tetap**, dimuat dari disk | Dihentikan | **Tidak tampil** (lihat di bawah) | Tetap |
| Laptop restart | Tetap | Dihentikan | Tidak tampil | Tetap |
| Cookie dihapus, mode incognito, atau browser lain (mode publik) | Tidak terlihat (id baru), tapi file lama tetap di disk | - | Tidak tampil | Tetap |
| Berpindah dari mode publik ke mode lokal | Profil mode publik tidak terlihat di mode lokal, dan sebaliknya | - | - | Tetap |

**Jawaban singkat: ya, data kalibrasi tetap tersimpan.** Profil adalah file di `data/profiles/` (mode lokal) atau `data/profiles/web/<id>/` (mode publik). Menutup tab, mematikan server, atau me-restart laptop tidak menghapusnya. Di mode publik, profil muncul lagi selama penguji memakai browser yang sama dan cookie-nya belum dihapus. Cookie berlaku 30 hari, dan tetap valid setelah server restart karena kuncinya disimpan di `data/.cookie_secret`.

**Yang perlu diperhatikan: notulen sesi lama.** File sesi lama tetap ada di disk, tapi UI hanya menampilkan sesi terakhir yang masih diingat server di memori. UI belum punya halaman daftar sesi. Setelah server restart, atau setelah browser lain masuk, sesi lama tidak bisa dibuka lagi dari UI. Saran saat demo dan user testing: **export notulen (.docx) sebelum menutup tab.**

Kalau sesi lama perlu diambil lagi, ketik alamat ini di browser yang sama dengan yang dipakai saat sesi:
- `http://localhost:8000/api/sessions` untuk melihat daftar id sesi.
- `http://localhost:8000/api/sessions/<id>/export?format=docx` untuk mengunduh notulennya.

---

## 8. Mode lokal dan mode publik

Mode dipilih dengan environment variable `NOTULEN_PUBLIC` saat server dinyalakan. `scripts/start_public.ps1` men-set `NOTULEN_PUBLIC=1` lalu membuka ngrok.

| Aspek | Mode lokal | Mode publik |
|---|---|---|
| Cara menjalankan | `.\.venv\python.exe -m uvicorn app.server:app --port 8000` | `.\scripts\start_public.ps1` |
| Diakses dari | `http://localhost:8000` | Link ngrok HTTPS dan `localhost` |
| Cookie id browser | Tidak dipakai | Wajib, dibuat otomatis |
| Folder profil | `data/profiles/` | `data/profiles/web/<id>/` |
| Daftar dan akses sesi | Semua sesi | Hanya sesi dengan `owner` = id browser |
| Sumber audio yang diterima | Browser, mikrofon server, replay file | Hanya browser |
| Cek origin WebSocket | Tidak | Ya |
| Browser bersamaan | 1 | 1 |

Profil tim yang dibuat lewat mode lokal atau `scripts/enroll.py` (misalnya `data/profiles/Axel.npy`) tidak terlihat oleh penguji di mode publik. Begitu juga sebaliknya.

### Cookie id browser

- Dibuat oleh `POST /api/client`: 32 karakter hex acak (128-bit), lalu ditandatangani HMAC-SHA256 dengan kunci di `data/.cookie_secret`.
- Isi cookie: `notulen_client=<id>.<tanda tangan>`, dengan atribut `HttpOnly` (tidak bisa dibaca JavaScript), `SameSite=Strict` (tidak dikirim dari situs lain), dan `Secure` di HTTPS. Masa berlakunya 30 hari.
- Cookie bukan login. Cookie hanya memisahkan data antar browser. Siapa pun yang punya link bisa memakai app.

---

## 9. Build dan cara menjalankan

### 9.1 Build frontend

```powershell
cd frontend
npm install        # sekali
npm run build      # setiap kali kode frontend berubah
```

`vite build` menghasilkan `frontend/dist/` (`index.html`, `assets/*.js`, `assets/*.css`, dan `pcm-worklet.js` yang disalin dari `public/`). FastAPI menyajikan folder ini kalau sudah ada saat server menyala. Kalau folder belum ada, `/` menjawab 404.

### 9.2 Menjalankan

```powershell
# Mode lokal
.\.venv\python.exe -m uvicorn app.server:app --port 8000

# Mode publik + ngrok
powershell -ExecutionPolicy Bypass -File .\scripts\start_public.ps1
```

### 9.3 Mode development

```powershell
python -m uvicorn app.server:app --reload --port 8000   # terminal 1
cd frontend; npm run dev                                 # terminal 2, buka http://localhost:5173
```

Dev server Vite meneruskan `/api` dan `/ws` ke port 8000 (`frontend/vite.config.js`), sehingga perubahan kode frontend langsung terlihat tanpa build ulang.

---

## 10. Keterbatasan sistem

- **Satu pengguna sekaligus.** Alasannya dijelaskan di Bagian 11.4.
- **Belum ada daftar sesi di UI.** Notulen lama hanya bisa diambil lewat alamat API (Bagian 7).
- **Tidak ada penghapusan data otomatis.** Setelah user testing, hapus `data/profiles/web/`, `data/enroll/web/`, dan folder sesi yang `session.json`-nya punya `owner` (NFR-07).
- **Tidak ada login.** Pemisahan data memakai cookie, dan pemilik link bisa memakai app.
- **File-based storage.** Cukup untuk satu pengguna sekaligus, tapi tidak dirancang untuk banyak penulisan bersamaan.
- **Laptop server harus menyala** selama app dipakai, termasuk lewat link ngrok.

---

## 11. Keputusan deploy (bahan tanya jawab demo)

### 11.1 Kenapa backend dijalankan di laptop sendiri dan bukan di cloud?

- **Kebutuhan CPU.** Whisper `small` dan ECAPA butuh CPU yang cukup kuat untuk real-time. Di laptop uji (i5-1135G7, 4 core), RTF sekitar 0,85, padahal syaratnya < 1 (NFR-04). Tier gratis hosting seperti Hugging Face Spaces atau Render hanya memberi sekitar 2 vCPU tanpa GPU, jadi kemungkinan besar RTF > 1 dan latency terus bertambah selama sesi.
- **Model tetap lokal.** Requirements proyek menyatakan semua model berjalan lokal tanpa external Speech Recognition API. Dengan cara ini, transkripsi tetap dikerjakan di laptop tim.
- **Privasi.** Rekaman dan profil suara (data biometrik, NFR-07) tetap tersimpan di laptop tim, tidak di server penyedia hosting.

### 11.2 Kenapa memakai ngrok?

ngrok adalah *tunnel*, bukan hosting. Laptop server menjalankan frontend, backend, dan model. ngrok hanya memberi link HTTPS publik yang meneruskan akses ke `localhost:8000`.

```
Browser penguji ──HTTPS/WSS──> server ngrok ──tunnel──> laptop server (FastAPI + Whisper + ECAPA)
```

- **HTTPS otomatis.** Browser hanya mengizinkan mikrofon (`getUserMedia`) di halaman HTTPS atau `localhost`. Tanpa HTTPS, penguji dari laptop lain tidak bisa merekam suara.
- **Tidak perlu IP publik atau pengaturan router.** Jaringan kampus dan rumah biasanya berada di balik NAT. ngrok membuat koneksi keluar dari laptop ke server ngrok, sehingga tetap bisa dipakai dari jaringan seperti itu.
- **Mendukung WebSocket.** Transkrip live dan audio dikirim lewat WebSocket.
- **Link tetap.** Akun gratis mendapat satu domain statis, jadi link yang sudah dibagikan tetap berlaku setiap kali server dinyalakan ulang.
- **Kuota cukup.** Audio dikirim sekitar 32 KB/detik (PCM 16-bit, 16 kHz), atau sekitar 115 MB per jam. Kuota gratis 1 GB per bulan cukup untuk demo dan user testing.

### 11.3 Alternatif yang dipertimbangkan

| Alternatif | Alasan tidak dipilih |
|---|---|
| Cloudflare Quick Tunnel | Fungsinya mirip, tapi link acak berubah setiap kali dijalankan tanpa domain sendiri |
| Port forwarding di router | Butuh akses router dan IP publik, dan tidak ada HTTPS sehingga mikrofon browser diblokir |
| Hosting cloud gratis (Hugging Face Spaces, Render) | CPU terlalu lemah untuk real-time, dan audio peserta tersimpan di server pihak ketiga |
| Frontend di Vercel, backend di laptop | Halaman bisa dibuka kapan saja, tapi tetap tidak berfungsi tanpa laptop menyala. Frontend dan backend jadi beda domain, sehingga cookie id menjadi *third-party cookie* yang diblokir Safari dan Firefox, CORS harus dibuka, dan halaman peringatan ngrok bisa memblokir request. Vercel juga tidak bisa menjalankan Whisper, karena fungsi serverless tidak cocok untuk proses berat yang berjalan lama dengan WebSocket |
| Paket installer (.exe) | Ukuran sekitar 1–1,5 GB, hanya Windows, dan kecepatan bergantung pada laptop penguji |

### 11.4 Kenapa hanya satu orang yang bisa memakai app sekaligus?

- **CPU sudah penuh untuk satu sesi.** Satu sesi menjalankan sampai 4 thread (processing, ASR partial, ASR final, speaker), dengan RTF sekitar 0,85. Dua sesi bersamaan akan berebut 4 core yang sama, sehingga RTF kedua sesi > 1. Audio akan menumpuk di antrian, dan latency terus bertambah sampai transkrip tidak lagi real-time (melanggar NFR-04 dan NFR-05).
- **Model dimuat sekali dan dipakai bersama.** Whisper `base`, Whisper `small`, dan ECAPA dimuat satu kali ke RAM. `SessionManager` hanya menyimpan satu pipeline, satu riwayat event, dan satu status (Bagian 2.3). Untuk banyak sesi, state ASR, riwayat, dan perekam harus dipisah per sesi, dan butuh beberapa instance model atau penjadwalan inference. Ini perubahan arsitektur besar yang tidak menambah nilai untuk skenario utama.
- **Sesuai skenario penggunaan.** Requirements (Bagian 3.5) menggambarkan satu laptop notulis di tengah meja untuk satu rapat.
- **Cara kerjanya.** Browser kedua ditolak dengan kode WebSocket `4409` dan melihat "Server sedang dipakai". Halamannya mencoba tersambung lagi setiap 5 detik. Ini bukan antrean berurutan: siapa yang mencoba pertama setelah server kosong, dia yang masuk. Menutup tab otomatis menghentikan sesi atau kalibrasi orang itu, supaya server tidak terkunci oleh browser yang sudah pergi.

### 11.5 Kenapa mikrofon direkam di browser?

Sebelumnya, audio direkam di server dengan `sounddevice`. Kalau app diakses dari laptop lain, yang terekam adalah mikrofon laptop server, bukan suara penguji. Sekarang browser merekam audio dan mengirimnya ke server (Bagian 3.4). `BrowserSource` punya antarmuka yang sama dengan mikrofon dan replay, sehingga pipeline VAD, ASR, dan speaker tidak berubah sama sekali.

### 11.6 Kenapa tanpa login?

Supaya penguji tidak perlu membuat akun atau mengingat password. Data tetap dipisah lewat cookie id acak yang ditandatangani (Bagian 8).

### 11.7 Pengamanan di mode publik

- **Replay file ditolak.** Perintah `start` dengan `source: replay` menerima path file. Kalau dibuka ke publik, pengunjung bisa menyuruh server membaca file apa pun di laptop.
- **Mikrofon laptop server ditolak**, supaya pengunjung tidak bisa merekam ruangan tempat laptop server berada.
- **Origin WebSocket dicek**, supaya situs lain tidak bisa membuka WebSocket memakai cookie pengunjung (*cross-site WebSocket hijacking*).
- **Sesi milik browser lain dijawab `404`**, seolah tidak ada.
- **Info sensitif disembunyikan.** `/api/health` tidak menampilkan nama profil dan id sesi, dan ukuran frame audio dibatasi 64 KB.

### 11.8 Keterbatasan deploy

- **Laptop harus menyala**, terhubung internet, dan script harus berjalan. Kalau tidak, link tidak bisa dibuka.
- **Latency bertambah** karena audio dan event harus melewati internet dan server ngrok.
- **ngrok bisa melihat lalu lintas.** Koneksi browser ke ngrok terenkripsi (HTTPS), tapi TLS diakhiri di server ngrok, jadi secara teknis ngrok bisa melihat isinya. Untuk data rapat sungguhan, sebaiknya app dijalankan lokal tanpa tunnel.
- **Siapa pun yang punya link bisa memakai app.** Bagikan link hanya ke penguji.
- **Performa bergantung pada kondisi laptop.** Saat uji dengan baterai dan mode daya *Balanced*, RTF naik dari sekitar 0,85 menjadi 1,6–2,0, dan teks final terlambat sekitar 5 detik.
