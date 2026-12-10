# 🌋 LAVA — Asisten AI Informasi Kebencanaan Geologi via WhatsApp (MAGMA PVMBG)

**LAVA** adalah asisten informasi kebencanaan geologi berbasis AI melalui **WhatsApp** yang terintegrasi langsung dengan **MAGMA API (PVMBG — Badan Geologi, Kementerian ESDM)**.

### Fitur Utama LAVA
1. **Direct WhatsApp Integration (Tanpa n8n)** — Arsitektur langsung `Evolution API v2 → FastAPI Backend → Evolution API v2` yang ringan, cepat, dan siap produksi.
2. **Data Resmi MAGMA Real-Time** — Status 69+ gunung api Indonesia (Level I–IV), laporan erupsi (VEN), rekomendasi resmi (VAR), gempa bumi & tsunami (MAGMA + fallback BMKG), serta gerakan tanah (longsor).
3. **Teks & Voice Note Inklusif (Ramah Tunanetra)** — Transkripsi Voice Note masuk menggunakan Groq Whisper (`whisper-large-v3`) dan balasan Voice Note otomatis melalui Edge Neural TTS (`id-ID-GadisNeural`, `jv-ID-SitiNeural`, `su-ID-TutiNeural`).
4. **Dukungan Bahasa Daerah Indonesia** — Deteksi otomatis & perintah `/bahasa` (Jawa, Sunda, Bali, Minang, Madura, Bugis, Batak, Aceh, Banjar, Makassar). Pertanyaan diterjemahkan ke Bahasa Indonesia untuk akurasi pencarian MAGMA, lalu jawabannya dilokalisasi kembali tanpa mengubah angka & status resmi PVMBG.
5. **Peringatan Kebencanaan Otomatis Berbasis Lokasi (Fitur Unggulan)** — Pengguna mengirim *Share Location* via WhatsApp dan memberikan persetujuan (*consent*) eksplisit (`SETUJU`) agar lokasi disimpan di PostgreSQL. Background monitor berkala memantau MAGMA API dan otomatis mengirim peringatan WhatsApp (teks + voice note) saat ada bencana di wilayah terdaftar pengguna.
6. **Multi-Provider LLM** — Mendukung **Groq**, **Google Gemini**, dan **OpenRouter** dengan fallback otomatis yang cukup diatur dari `.env`.
7. **Admin Dashboard API Ready** — Endpoint khusus administrator (`/api/v1/admin/*`) untuk memantau kondisi bencana, daftar subscriber terdaftar (nomor tersamarkan), log pengiriman alert, dan trigger **Simulasi Alert** untuk demo langsung.

---

## Struktur Proyek

```text
.
├── docker-compose.yml        # Standalone stack (PostgreSQL:5435, FastAPI:8005, Evolution API:8085)
├── frontend/               # Dashboard admin React + TypeScript
└── backend/
    ├── main.py               # FastAPI entrypoint + background alert monitor
    ├── core/                 # Config (.env) & JWT/API key security
    ├── db/                   # Async/Sync SQLAlchemy engine
    ├── models/               # AdminUser, WhatsAppSession, UserLocation, ChatHistory, DisasterAlert, AlertDelivery
    ├── routes/v1/            # /webhook/evolution, /whatsapp/analyze, /auth/*, /admin/*
    ├── services/             # LLM client, Evolution client, MAGMA client, AgentRouter, RegionalLang, AlertMonitor, STT/TTS
    ├── utils/                # Geocoder Indonesia, Haversine, Query Normalizer, Volcano Extractor
    └── tests/                # Pytest end-to-end test suite
```

---

## Cara Menjalankan (Standalone Docker)

### 1. Siapkan `.env`
```bash
cp backend/.env.example backend/.env
```
Isi kredensial di `backend/.env`:
- **MAGMA API**: `BASE_URL`, `APP_ID`, `SECRET_KEY`
- **LLM & Voice STT**: minimal salah satu dari `GROQ_API_KEY` (disarankan, sekalian untuk Whisper STT), `GEMINI_API_KEY`, atau `OPENROUTER_API_KEY`
- Ubah `LLM_PROVIDER=groq` / `gemini` / `openrouter` sesuai kebutuhan.

### 2. Jalankan stack termasuk frontend
```bash
docker compose up -d --build
```

Port bawaan:
- **LAVA Admin**: `http://127.0.0.1:5175`. Set `LAVA_FRONTEND_PORT` di `.env` root jika port ini sudah dipakai.
- **LAVA Backend API & Swagger Docs**: `http://localhost:8005/docs`
- **Health Check**: `http://localhost:8005/health`
- **Evolution API Manager (QR WhatsApp)**: `http://localhost:8085/manager`
- **PostgreSQL LAVA**: `127.0.0.1:5435`

### 3. Tautkan WhatsApp & Aktifkan Direct Webhook (Tanpa n8n)
1. Buka `http://localhost:8085/manager`, login dengan API key (`EVOLUTION_API_KEY` di `.env`).
2. Buat instance bernama `lava-assistant` (sesuai `EVOLUTION_INSTANCE`) lalu scan QR WhatsApp.
3. Aktifkan webhook langsung ke FastAPI cukup dengan 1 panggilan API (atau lewat Swagger `/api/v1/admin/whatsapp/configure-webhook`):
```bash
curl -X POST http://localhost:8005/api/v1/admin/whatsapp/configure-webhook \
  -H "Authorization: Bearer lava-dev-api-key-change-me" \
  -H "Content-Type: application/json" \
  -d '{}'
```

---

## Perintah WhatsApp Pengguna LAVA

| Perintah / Aksi | Fungsi |
| :--- | :--- |
| Kirim pertanyaan teks / Voice Note | Tanya status gunung api, erupsi, gempa, longsor, atau mitigasi |
| Kirim **Share Location** | Cek jarak bahaya gunung api terdekat + tawaran aktivasi peringatan otomatis |
| Balas `SETUJU` / `TIDAK` | Berikan atau tolak persetujuan penyimpanan lokasi untuk peringatan otomatis |
| `/lokasi` | Lihat wilayah terdaftar, radius pantau, bahasa, & status peringatan |
| `/ubah-lokasi` | Panduan mengganti lokasi terdaftar |
| `/henti-peringatan` | Menonaktifkan peringatan otomatis |
| `/hapus-lokasi` | Menghapus permanen data lokasi & persetujuan dari database |
| `/bahasa <bahasa>` | Pilih bahasa daerah (`auto`, `indonesia`, `jawa`, `sunda`, `bali`, `minang`, `madura`, `bugis`, `batak`, dll) |
| `/voice` / `/text` | Aktifkan atau matikan balasan Voice Note di setiap jawaban & peringatan |
| `/help` | Tampilkan panduan lengkap |

---

## Demo Simulasi Peringatan Otomatis (Untuk Presentasi Hackathon)

Setelah pengguna mengirim Share Location dan membalas `SETUJU`, picu simulasi peringatan dini ke wilayah tersebut lewat API Admin:

```bash
curl -X POST http://localhost:8005/api/v1/admin/alerts/trigger \
  -H "Authorization: Bearer lava-dev-api-key-change-me" \
  -H "Content-Type: application/json" \
  -d '{
    "disaster_type": "volcano_eruption",
    "title": "Simulasi Erupsi Gunung Merapi",
    "severity": "critical",
    "summary": "Teramati awan panas guguran sejauh 4 km ke arah barat daya.",
    "recommendation": "Masyarakat dalam radius 7 km agar segera mengungsi mengikuti arahan PVMBG dan BPBD.",
    "latitude": -7.5407,
    "longitude": 110.4457,
    "radius_km": 30,
    "volcano_code": "MER",
    "volcano_name": "Merapi",
    "is_simulation": true
  }'
```
Sistem akan mencocokkan semua pengguna yang terdaftar dalam radius/wilayah terdampak, melokalisasi pesan ke bahasa daerah masing-masing pengguna, dan **otomatis mengirim pesan WhatsApp (+ Voice Note jika mode suara aktif)**!
