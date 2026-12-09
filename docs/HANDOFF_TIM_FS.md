# HANDOFF TIM FS — Proyek LAVA (Hackathon PVMBG / MAGMA Indonesia)

> **Dokumen ini adalah panduan serah terima (handoff) dari Backend & WhatsApp AI ke Tim Fullstack / Frontend (FS)** untuk membangun **Web Dashboard Administrator LAVA**.
>
> **Status saat ini:** Seluruh arsitektur **Backend FastAPI + Database PostgreSQL + WhatsApp Gateway (Evolution API tanpa n8n) + Dataset MAGMA + AI (Teks, Voice Note Tunanetra, 13+ Bahasa Daerah, & Sistem Peringatan Berbasis Lokasi)** sudah **selesai, berjalan live di Docker, dan teruji end-to-end via WhatsApp asli**.

---

## 1. Ringkasan Proyek & Batasan Lingkup

**LAVA** adalah asisten informasi kebencanaan geologi berbasis AI melalui **WhatsApp** yang terintegrasi dengan **MAGMA Indonesia (PVMBG)** dan **BMKG**.

### Batasan Penting (Scope)
- **TIDAK membuat chatbot publik di web** — interaksi masyarakat difokuskan 100% di **WhatsApp** (teks, voice note, bahasa daerah, dan share location).
- **Fokus Tim FS adalah Web Dashboard Administrator** untuk memantau kondisi kebencanaan geologi, peta sebaran subscriber lokasi, log percakapan WA, serta memicu / memantau sistem peringatan kebencanaan otomatis.
- **Tanpa n8n** — Evolution API v2 mengirim webhook langsung ke FastAPI backend agar latensi rendah, mudah di-debug, dan stabil untuk demo.

```mermaid
flowchart LR
    WA["Masyarakat (WhatsApp)<br/>Teks / Voice Note / Share Location"] <--> EVO["Evolution API v2<br/>:8085 (Direct Webhook)"]
    EVO <--> BE["LAVA Backend (FastAPI)<br/>:8005"]
    BE <--> PG["PostgreSQL 15<br/>:5435"]
    BE <--> AI["LLM (Groq/Gemini/OpenRouter)<br/>Whisper STT + Edge Neural TTS"]
    BE <--> DATA["MAGMA API + BMKG Live<br/>+ Dataset Lokal (/data)"]
    FE["Web Dashboard Admin<br/>(TUGAS TIM FS)<br/>disarankan :3005 / :5175"] <-->|"REST API + JWT Bearer"| BE
```

---

## 2. Fitur Backend & WhatsApp yang Sudah Selesai & Live

Seluruh fitur berikut **sudah berjalan aktif** di backend (`http://localhost:8005`):

### A. Asisten WhatsApp Kebencanaan Geologi (Teks & Konteks Multi-Turn)
- Terintegrasi dengan **MAGMA Stakeholder API** (siap pakai saat kredensial hackathon diberikan) + **BMKG TEWS Live** (`autogempa.json`, `gempaterkini.json`) + **fallback otomatis ke dataset lokal resmi PVMBG** di folder `/data`.
- Dataset lokal aktif saat ini memuat **2.590 record terstruktur (18 kategori)** dari `magma_indonesia_2026-12-09.csv`, `ven_observations.json`, dan `eruptions.json`:
  - Status Gunung Api (68 gunung terpantau: Normal, Waspada, Siaga, Awas) & riwayat perubahan status.
  - Laporan Aktivitas Gunung Api (**VAR** — 357 laporan beserta rekomendasi radius bahaya resmi).
  - Laporan Erupsi (**VEN** — 308 laporan + 41 data erupsi historis Ibu, Semeru, Karangetang, Marapi).
  - **VONA** (Volcano Observatory Notice for Aviation).
  - Kajian **Gempa Bumi & Tsunami** (761 data PVMBG + real-time BMKG).
  - Laporan Tanggapan **Gerakan Tanah / Longsor** (214 laporan PVMBG).
  - **CCTV** (93), **Seismograf** (167), **Peta KRB** (69), **Klasifikasi Tipe Gunung Api** (127), **Statistik Letusan**, **Glosarium Kebencanaan** (170 istilah), & **Pedoman Level Aktivitas**.
- Memahami konteks percakapan sebelumnya (multi-turn memory tersimpan di PostgreSQL) dan follow-up alami (*"iya"*, *"boleh"*, *"nggih"*, *"muhun"*).
- Penanda status konsisten di WhatsApp: `🟢 Level I (Normal)`, `🟡 Level II (Waspada)`, `🟠 Level III (Siaga)`, `🔴 Level IV (Awas)`.

### B. Aksesibilitas Voice Note (Ramah Penyandang Tunanetra)
- **Speech-to-Text (STT):** Menerima voice note WhatsApp (`.ogg/opus`), ditranskripsi dengan **Groq `whisper-large-v3`** (mendukung Bahasa Indonesia & dialek daerah).
- **Text-to-Speech (TTS):** Jika pengguna mengirim voice note (atau mengaktifkan mode suara lewat perintah `suara aktif`), LAVA **otomatis membalas dengan teks + Voice Note Neural** (Edge TTS: `id-ID-GadisNeural`, `jv-ID-SitiNeural`, `su-ID-TutiNeural`).
- Peringatan darurat otomatis juga dapat dikirim beserta **voice note** ke subscriber yang mengaktifkan `voice_alert_enabled`.

### C. Dukungan 13+ Bahasa Daerah Indonesia
- Mendukung **Bahasa Indonesia (`id`)** serta **13 bahasa daerah**: Jawa (`jv`), Sunda (`su`), Bali (`ban`), Minangkabau (`min`), Madura (`mad`), Bugis (`bug`), Batak (`bbc`), Aceh (`ace`), Banjar (`bjn`), Makassar (`mak`), Betawi (`bew`), Palembang (`pal`), dan Sasak (`sas`).
- Deteksi otomatis dari kata daerah dalam chat (*"Gunung Merapi saiki piye?"*, *"Gunung Ibu aman teu?"*, *"Baa laporan longsor di Natuna?"*) maupun permintaan eksplisit (*"jelaskan pakai bahasa Jawa"*), atau set permanen via perintah `bahasa jawa` / `bahasa sunda`.
- **Peringatan otomatis berbasis lokasi ikut diterjemahkan** ke `preferred_language` masing-masing subscriber tanpa mengubah angka, koordinat, nama gunung, atau level status resmi.

### D. Fitur Unggulan: Peringatan Kebencanaan Otomatis Berbasis Lokasi (Consent-Based)
1. Pengguna kirim **Share Location** di WhatsApp (atau kirim nama wilayah/koordinat).
2. LAVA langsung menampilkan **status gunung api & potensi kebencanaan di sekitar lokasi pengguna** dan **meminta persetujuan (consent)** terlebih dahulu sebelum menyimpan lokasi ke database.
3. Jika pengguna menyetujui (*"ya setuju"*, *"nggih setuju"*, *"muhun"*), lokasi + preferensi bahasa + preferensi voice note disimpan di tabel `user_locations` (PostgreSQL). Pengguna bisa berhenti kapan saja (`stop peringatan` / `hapus lokasi`).
4. **Background Alert Monitor** (`alert_monitor.py`) berjalan berkala memeriksa eskalasi status gunung api, erupsi baru (VEN), gempa signifikan (M ≥ 5.0), dan gerakan tanah.
5. Ketika ada kejadian resmi dalam radius aman (default: gunung api 50 km, gempa 150 km, longsor 40 km) atau wilayah kabupaten/provinsi yang sama, LAVA **otomatis mendorong (push) pesan peringatan WhatsApp** ke pengguna terdampak tanpa menunggu ditanya.

### E. Multi-Provider AI & Infrastruktur Siap Demo
- Mendukung `groq` (aktif saat ini: `qwen/qwen3.8-27b` + fallback `openai/gpt-oss-120b`), `gemini`, dan `openrouter` dengan auto-fallback.
- Seluruh layanan berjalan dalam 5 container Docker yang ringan dan terisolasi.

---

## 3. Cara Menjalankan Backend & Informasi Port

### Port yang Dipakai Sistem (Jangan Bentrok!)
| Service | URL / Port Host | Keterangan |
|---|---|---|
| **LAVA Backend API** | `http://localhost:8005` | Base URL untuk Dashboard Web |
| **Swagger / OpenAPI Docs** | `http://localhost:8005/docs` | Dokumentasi interaktif semua endpoint |
| **Health Check** | `http://localhost:8005/health` | Cek status backend, monitor & LLM |
| **Evolution API (WA Gateway)** | `http://localhost:8085` | Manager UI di `http://localhost:8085/manager` |
| **PostgreSQL LAVA** | `127.0.0.1:5435` | Database `lava_db` (internal backend) |
| **Web Dashboard Admin (Tim FS)** | **Disarankan `3005` atau `5175`** | Hindari port `5000`, `5173`, `5432`, `5679`, `8081`, `8082` (dipakai proyek lain di host) |

### Menjalankan Backend Stack
```bash
cd /mnt/DataKosong/Hackton
docker compose up -d
docker compose ps
```
> **CORS sudah dibuka (`allow_origins=["*"]`)** di `backend/main.py`, sehingga Next.js / Vite / React lokal bisa langsung memanggil `http://localhost:8005/api/v1/...` tanpa masalah CORS.

### Kredensial Admin Default (Development)
Saat backend start, akun admin otomatis dibuat (seeded) di database:
- **Email:** `admin@lava.pvmbg.go.id`
- **Password:** `lavaadmin123`
- **JWT Expiry:** 480 menit (8 jam)

---

## 4. Kontrak API Lengkap untuk Dashboard Admin

**Base URL:** `http://localhost:8005/api/v1`

Semua endpoint `/admin/*` dan `/auth/me` wajib menyertakan header autentikasi:
```http
Authorization: Bearer <access_token_dari_login>
```
*(Untuk pengujian cepat di Swagger/curl saja, backend juga menerima `MS_KEY` lokal dari `backend/.env`, namun **frontend wajib menggunakan JWT dari `/auth/login`**.)*

---

### 4.1 Autentikasi Admin (`/api/v1/auth`)

| Method | Endpoint | Auth | Deskripsi |
|---|---|---|---|
| `POST` | `/api/v1/auth/login` | Publik | Login admin & dapatkan JWT `access_token` |
| `POST` | `/api/v1/auth/register` | Publik | Daftar akun admin baru (password min. 6 karakter) |
| `GET` | `/api/v1/auth/me` | Bearer JWT | Cek sesi admin yang sedang login |

**Request `POST /api/v1/auth/login`:**
```json
{
  "email": "admin@lava.pvmbg.go.id",
  "password": "lavaadmin123"
}
```

**Response `200 OK`:**
```json
{
  "status": "success",
  "access_token": "eyJhbGciOiJIUzI1NiIs...",
  "token_type": "bearer",
  "user": {
    "id": "uuid-string",
    "name": "Admin PVMBG",
    "email": "admin@lava.pvmbg.go.id",
    "role": "admin"
  }
}
```

---

### 4.2 Ringkasan KPI & Analitik (`GET /api/v1/admin/overview`)

Digunakan untuk **Kartu KPI & Grafik Utama** di halaman utama dashboard.

**Response `200 OK`:**
```json
{
  "status": "success",
  "generated_at": "2026-12-09T15:30:00.000000",
  "kpi": {
    "total_whatsapp_users": 5,
    "active_location_subscribers": 2,
    "voice_alert_subscribers": 1,
    "total_disaster_alerts": 3,
    "total_alert_deliveries": 4,
    "total_messages": 28,
    "total_user_messages": 14,
    "by_input_type": {
      "text": 10,
      "voice": 2,
      "location": 2
    },
    "by_language": {
      "id": 7,
      "jv": 3,
      "su": 2,
      "ban": 1,
      "min": 1
    },
    "by_intent": {
      "VOLCANO_STATUS": 5,
      "VOLCANO_ERUPTION": 4,
      "GROUND_MOVEMENT": 2,
      "LOCATION_CONSENT_ACCEPTED": 2,
      "PROACTIVE_ALERT:VOLCANO_ERUPTION": 1
    }
  },
  "llm": {
    "primary_provider": "groq",
    "fallback_order": ["groq", "gemini", "openrouter"],
    "providers": {
      "groq": { "configured": true, "model": "qwen/qwen3.8-27b", "fallback_model": "openai/gpt-oss-120b" },
      "gemini": { "configured": false, "model": "gemini-2.5-flash" },
      "openrouter": { "configured": false, "model": "openrouter/free" }
    }
  }
}
```

---

### 4.3 Monitoring Data Kebencanaan MAGMA (`GET /api/v1/admin/disasters/summary`)

Digunakan untuk **Peta Sebaran Gunung Api**, **Kartu Ringkasan Level Aktivitas**, **Feed Erupsi/Gempa/Longsor Terbaru**, dan **Statistik Dataset PVMBG**.

**Response `200 OK` (ringkas):**
```json
{
  "status": "success",
  "fetched_at": "2026-12-09T15:33:40.451405",
  "volcanoes": {
    "total_monitored": 68,
    "by_level": {
      "normal": 41,
      "waspada": 24,
      "siaga": 3,
      "awas": 0
    },
    "elevated": [
      {
        "code": "MER",
        "name": "Merapi",
        "status_level": 3,
        "province": "Daerah Istimewa Yogyakarta dan Jawa Tengah",
        "regency": "Boyolali",
        "latitude": -7.542,
        "longitude": 110.442
      }
    ]
  },
  "latest_eruptions": [
    {
      "id": "ven-obs-IBU-2026-12-09-1",
      "code_ga": "IBU",
      "nama_gunung_api": "Ibu",
      "lokasi": "Jailolo, Maluku Utara",
      "latitude": 1.488,
      "longitude": 127.63,
      "local_datetime": "2026-12-09 22:32:00",
      "time_zone": "WIT",
      "tingkat_aktivitas": "Level II (Waspada)",
      "deskripsi": { "visual": "Terjadi erupsi Gunung Ibu..." },
      "rekomendasi": "Hindari radius bahaya resmi PVMBG...",
      "kolom_abu": { "teramati": false, "tinggi_di_atas_puncak_m": null, "warna": null, "arah": [] },
      "seismogram": { "amplitudo_maksimum_mm": 28, "durasi_sementara_detik": 53 }
    }
  ],
  "latest_earthquake": {
    "source": "BMKG",
    "judul": "Gempa Mag 4.6 di Pusat gempa berada di laut 82 km Selatan Tanggamus",
    "datetime": "09 Des 2026 19:03:12 WIB",
    "magnitude": "4.6",
    "kedalaman": "8 km",
    "latitude": -6.2,
    "longitude": 104.83,
    "tsunami": false,
    "rekomendasi": "Gempa ini dirasakan untuk diteruskan pada masyarakat"
  },
  "recent_earthquakes": [ "...maks 10 item..." ],
  "latest_ground_movement": {
    "source": "Badan Geologi (PVMBG / MAGMA)",
    "judul": "Laporan Pemeriksaan Lahan Relokasi...",
    "datetime": "2026-11-25",
    "lokasi": "BATAHAN III, BATAHAN",
    "latitude": 0.347016,
    "longitude": 99.196242,
    "rekomendasi": "..."
  },
  "recent_ground_movements": [ "...maks 10 item..." ],
  "local_eruption_dataset": {
    "data_dir_available": true,
    "magma_csv_loaded": "magma_indonesia_2026-12-09.csv",
    "total_magma_csv_rows": 2590,
    "magma_csv_categories": { "VAR": 357, "VEN": 308, "gempa_bumi_tsunami": 761, "gerakan_tanah": 214, "...": "..." },
    "public_ven_records": 10,
    "historical_eruption_records": 41,
    "eruptions_by_volcano": { "Ibu": 12, "Semeru": 12, "Karangetang": 12, "Marapi": 5 },
    "max_ash_column_m": 1000,
    "avg_ash_column_m": 568.0,
    "avg_duration_seconds": 72.1
  }
}
```

---

### 4.4 Manajemen Subscriber Lokasi (`GET /api/v1/admin/subscribers` & `DELETE`)

Menampilkan pengguna WhatsApp yang telah membagikan lokasi & memberikan consent peringatan otomatis. Nomor telepon **otomatis dimasking** (`phone_masked`) demi privasi.

- **`GET /api/v1/admin/subscribers`**
```json
{
  "status": "success",
  "total": 1,
  "items": [
    {
      "id": "uuid-subscriber",
      "phone_masked": "6281****234",
      "display_name": "Budi Santoso",
      "latitude": -8.1335,
      "longitude": 113.0246,
      "locality_name": "Lumajang, Jawa Timur",
      "regency": "Lumajang",
      "province": "Jawa Timur",
      "consent_given": true,
      "consent_given_at": "2026-12-09T14:20:00",
      "alert_active": true,
      "alert_radius_km": 50.0,
      "preferred_language": "jv",
      "voice_alert_enabled": true,
      "updated_at": "2026-12-09T14:20:00"
    }
  ]
}
```
- **`DELETE /api/v1/admin/subscribers/{subscriber_id}`** → Menghapus data lokasi subscriber (`{"status": "success", "deleted_id": "..."}`).

---

### 4.5 Sistem Peringatan Otomatis & Simulasi Live Demo (`/api/v1/admin/alerts/*`)

Bagian ini adalah **bintang utama saat presentasi ke juri**.

| Method | Endpoint | Fungsi |
|---|---|---|
| `GET` | `/api/v1/admin/alerts?limit=30` | Riwayat seluruh peringatan & detail status pengiriman (`sent`, `dry_run`, `failed`, `voice_sent`, `distance_km`, `language_used`) |
| `POST` | `/api/v1/admin/alerts/trigger` | **Trigger peringatan manual / simulasi kustom** (pilih tipe bencana, koordinat, radius, atau `broadcast_all`) |
| `POST` | `/api/v1/admin/alerts/replay-dataset` | **1-klik Replay kejadian erupsi nyata dari `/data`** (`IBU`, `SMR`, `KAR`, `MAR`) untuk langsung mendorong peringatan WA ke subscriber di sekitar gunung |
| `POST` | `/api/v1/admin/alerts/check-now?dry_run=false` | Paksa jalankan 1 siklus polling MAGMA & BMKG saat itu juga |

**Request `POST /api/v1/admin/alerts/trigger`:**
```json
{
  "disaster_type": "volcano_eruption",
  "title": "Simulasi Erupsi Gunung Semeru",
  "severity": "warning",
  "summary": "Teramati kolom abu setinggi 800 meter di atas puncak condong ke arah tenggara.",
  "recommendation": "Masyarakat dilarang beraktivitas dalam radius 8 km dari puncak dan mewaspadai awan panas guguran di sepanjang Besuk Kobokan.",
  "latitude": -8.108,
  "longitude": 112.922,
  "radius_km": 50,
  "affected_regency": "Lumajang",
  "affected_province": "Jawa Timur",
  "volcano_code": "SMR",
  "volcano_name": "Semeru",
  "is_simulation": true,
  "broadcast_all": false,
  "dry_run": false
}
```
- Nilai `disaster_type`: `volcano_eruption` | `volcano_status` | `earthquake` | `ground_movement` | `manual`
- Nilai `severity`: `info` | `advisory` | `warning` | `critical`
- Set `dry_run: true` untuk uji kecocokan radius tanpa benar-benar mengirim pesan WA; set `dry_run: false` untuk **benar-benar mengirim pesan WA (+ voice note jika aktif)** ke HP peserta/juri!

**Request `POST /api/v1/admin/alerts/replay-dataset`:**
```json
{
  "volcano_code": "SMR",
  "radius_km": 50,
  "broadcast_all": false,
  "dry_run": false
}
```
*(Pilihan `volcano_code` dengan data historis lengkap: `SMR` Semeru, `IBU` Ibu, `KAR` Karangetang, `MAR` Marapi, atau `null` untuk VEN terbaru).*

**Response `trigger` & `replay-dataset`:**
```json
{
  "status": "success",
  "alert_id": "uuid-alert",
  "external_event_id": "replay-SMR-a1b2c3d4",
  "title": "Erupsi Gunung Semeru (...)",
  "duplicate": false,
  "matched_users": 1,
  "delivered": 1,
  "failed": 0,
  "deliveries": [
    {
      "phone_number": "6281234567890",
      "locality": "Lumajang, Jawa Timur",
      "distance_km": 11.06,
      "match_reason": "radius (11.1 km <= 50 km)",
      "language": "jv",
      "voice_sent": true,
      "status": "sent",
      "error": null
    }
  ]
}
```

---

### 4.6 Log Percakapan & Status WhatsApp Gateway

| Method | Endpoint | Deskripsi |
|---|---|---|
| `GET` | `/api/v1/admin/conversations?limit=50` | Log percakapan WA terbaru (`chat_id`, `phone_masked`, `role`, `input_type`, `detected_language`, `intent`, `message`, `created_at`) |
| `GET` | `/api/v1/admin/whatsapp/status` | Cek status koneksi Evolution API (`data.instance.state === "open"` berarti terkoneksi) |
| `POST` | `/api/v1/admin/whatsapp/configure-webhook` | Re-registrasi webhook Evolution API secara 1-klik (body `{}` untuk pakai URL default) |
| `POST` | `/api/v1/whatsapp/analyze` | *(Opsional / Debug)* Simulasi pesan WA langsung lewat API tanpa HP |

---

## 5. Roadmap Tugas Selanjutnya untuk Tim FS (Web Dashboard Admin)

Disarankan menggunakan **Next.js (App Router) / React + Vite + Tailwind CSS + Leaflet/MapLibre + Recharts/Chart.js**.

### Prioritas P0 — Wajib Selesai untuk Demo Juri
1. **Halaman Login Admin (`/login`)**
   - Integrasi `POST /api/v1/auth/login`, simpan JWT di storage/cookie aman, pasang interceptor `Authorization: Bearer <token>`, auto-redirect jika `401`.
2. **Halaman Overview & Analitik (`/`)**
   - **5 Kartu KPI** dari `GET /api/v1/admin/overview`: Total Pengguna WA, Subscriber Lokasi Aktif, Subscriber Voice Alert (Tunanetra), Total Peringatan Terkirim, & Total Pesan.
   - **2 Grafik Ringkas**:
     - Distribusi **Bahasa Daerah** (`kpi.by_language`) → menonjolkan fitur inklusivitas bahasa daerah.
     - Distribusi **Tipe Input** (`kpi.by_input_type`: `text` vs `voice` vs `location`) → menonjolkan aksesibilitas tunanetra & lokasi.
   - **Status Badge Live**: Status koneksi WhatsApp Gateway (`GET /admin/whatsapp/status`: `Connected / Open`) + Provider AI aktif (`overview.llm`).
3. **Peta Interaktif Kebencanaan & Subscriber (`/map` atau bagian utama Overview)**
   - Menggunakan **Leaflet / MapLibre** (OpenStreetMap).
   - Plot marker gunung api dari `disasters/summary` → `volcanoes.elevated` dengan warna sesuai level:
     - Level 4 (Awas): Merah `#DC2626`
     - Level 3 (Siaga): Oranye `#EA580C`
     - Level 2 (Waspada): Kuning `#EAB308`
     - Level 1 (Normal): Hijau `#16A34A`
   - Plot marker **gempa terbaru** (`latest_earthquake`) & **gerakan tanah terbaru** (`latest_ground_movement`).
   - Plot pin **Subscriber Lokasi Terdaftar** (`GET /admin/subscribers`) lengkap dengan **lingkaran radius peringatan (`alert_radius_km`)** dan popup info (`locality_name`, `preferred_language`, ikon speaker jika `voice_alert_enabled`).
4. **Panel Trigger & Simulasi Peringatan Darurat (`/alerts`) — KUNCI DEMO HACKATHON!**
   - **Tab 1 — Quick Replay Dataset (1-Klik Demo):** Pilih gunung (`SMR`, `IBU`, `KAR`, `MAR`), atur radius km, toggle `Dry Run` / `Broadcast All`, klik **"Kirim Peringatan Sekarang"** → panggil `POST /api/v1/admin/alerts/replay-dataset`.
   - **Tab 2 — Form Peringatan Manual / Simulasi:** Form input `disaster_type`, `severity`, `title`, `summary`, `recommendation`, klik titik koordinat di peta (`latitude`, `longitude`), `radius_km` → panggil `POST /api/v1/admin/alerts/trigger`.
   - **Tombol "Cek MAGMA Sekarang"**: Panggil `POST /api/v1/admin/alerts/check-now`.
   - **Tabel Riwayat Peringatan & Detail Delivery**: Dari `GET /api/v1/admin/alerts`, tampilkan berapa user yang cocok radiusnya, status terkirim (`sent`/`failed`/`dry_run`), jarak km, bahasa daerah yang digunakan saat dikirim, dan badge apakah voice note ikut terkirim.

### Prioritas P1 — Nilai Tambah Besar
5. **Halaman Monitoring Kebencanaan MAGMA (`/disasters`)**
   - Ringkasan 4 kartu level gunung api (`Normal`, `Waspada`, `Siaga`, `Awas`).
   - Tab/Tabel: **Gunung Api Status Meningkat**, **Laporan Erupsi (VEN)**, **Gempa Bumi Terkini**, dan **Gerakan Tanah**.
   - Kartu statistik dataset PVMBG (`local_eruption_dataset`: 2.590 record, 18 kategori, rata-rata tinggi kolom abu & durasi erupsi).
6. **Halaman Manajemen Subscriber (`/subscribers`)**
   - Tabel daftar pengguna yang sudah memberikan **Consent Lokasi** (`consent_given`, `consent_given_at`), wilayah, bahasa pilihan, status voice alert, dan tombol **Hapus / Cabut** (`DELETE /api/v1/admin/subscribers/{id}`) dengan modal konfirmasi.
7. **Halaman Monitoring Percakapan WhatsApp (`/conversations`)**
   - Tampilan log percakapan terbaru dari `GET /api/v1/admin/conversations` dengan filter klien menurut **Bahasa (`id`, `jv`, `su`, `ban`, `min`, ...)**, **Tipe Input (`text`, `voice`, `location`, `alert`)**, dan **Intent**.

### Prioritas P2 — Polishing (Jika Waktu Tersisa)
- Auto-refresh polling setiap 15–30 detik di halaman Overview & Alerts (agar saat juri mengirim chat/lokasi ke WA LAVA, angka & pin peta di dashboard langsung muncul secara otomatis!).
- Tombol **Re-configure Webhook** (`POST /api/v1/admin/whatsapp/configure-webhook`) di halaman Settings/System Health.
- Dark mode / tema warna resmi **ESDM / PVMBG** (gelap charcoal + aksen kuning-oranye magma).

---

## 6. Skenario Demo End-to-End (Untuk Latihan Tim)

Alur yang paling kuat saat presentasi 5 menit di depan juri:
1. **Tanya via WhatsApp (Bahasa Daerah):** Kirim teks/voice note *"Gunung Merapi saiki status e piye?"* → LAVA balas pakai **Bahasa Jawa** (+ **Voice Note** untuk tunanetra). Tunjukkan log-nya langsung masuk di Dashboard `/conversations` & grafik bahasa naik.
2. **Share Location + Consent:** Kirim lokasi (misal area Lumajang dekat Semeru) di WA → LAVA minta persetujuan → Balas *"Nggih setuju"* → Refresh Dashboard, **pin subscriber baru + radius 50 km muncul di Peta**.
3. **Live Proactive Alert dari Dashboard Admin:** Admin klik **"Replay Erupsi Semeru"** (`dry_run: false`) di Dashboard → Dalam beberapa detik, **HP yang tadi share location langsung menerima pesan peringatan darurat WhatsApp dalam Bahasa Jawa + Voice Note**, dan status `sent` + jarak `~11 km` tercatat di Log Alert Dashboard!

---

## 7. Transisi ke Hari-H Hackathon (MAGMA Stakeholder API)

Tim FS **tidak perlu mengubah satu baris kode pun** saat kredensial resmi MAGMA API diberikan oleh panitia PVMBG:
- Backend cukup mengisi `APP_ID` dan `SECRET_KEY` di `backend/.env` lalu restart `docker compose restart lava-backend`.
- Seluruh format JSON endpoint `/api/v1/admin/*` tetap **100% identik** antara mode dataset lokal dan mode MAGMA Stakeholder API live.

---

## 8. Catatan Keamanan & Aturan Kerja Tim

- **Jangan hardcode `MS_KEY` atau `GROQ_API_KEY` di kode frontend.** Gunakan alur login JWT (`/api/v1/auth/login`).
- **Jangan commit file `.env`** yang berisi API key ke Git (`.gitignore` sudah mengecualikannya).
- Simpan kode frontend di folder terpisah di root repo ini, misalnya `/mnt/DataKosong/Hackton/frontend/`.
- Jika membutuhkan field tambahan atau filter query baru di endpoint `/api/v1/admin/*`, koordinasikan dengan tim backend — semua endpoint mudah diperluas di `backend/routes/v1/admin.py`.
