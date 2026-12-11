# AGENTS.md: Panduan AI Agent untuk Menjalankan & Mengembangkan LAVA

File ini adalah instruksi standar lintas-agen (Antigravity, Codex, Cursor, Claude Code, GitHub Copilot, dan Gemini CLI) agar AI dapat menyiapkan, menjalankan, menguji, dan memelihara proyek **LAVA** (Asisten Informasi Kebencanaan Geologi PVMBG / MAGMA Indonesia melalui WhatsApp dan Dashboard Admin Web) secara aman dan tanpa kesalahan konfigurasi.

Kami menyarankan menginstal dan menjalankan LAVA menggunakan **AI coding agent** bersama Docker Compose melalui panduan di file ini agar penyiapan `.env`, pembuatan API key Groq, pembuatan instance Evolution API, dan penautan WhatsApp dipandu secara terstruktur.

## 1. Ringkasan Arsitektur & Layanan

Stack dijalankan melalui [`docker-compose.yml`](docker-compose.yml) (6 container, tanpa n8n):

| Layanan Compose | Container | Port Lokal Host | Peran |
| :-- | :-- | :-- | :-- |
| `lava-db` | `lava-postgres` | `127.0.0.1:5435` | PostgreSQL 15 utama (sesi WA, lokasi opt-in, peringatan, laporan warga, token MAGMA, konfigurasi AI terenkripsi, tabel RAG `rag_documents`/`rag_chunks`/`rag_jobs`, sesi admin WA, audit log). |
| `lava-backend` | `lava-backend` | `127.0.0.1:8005` | Python 3.11 + FastAPI + Uvicorn (webhook Evolution API, MAGMA API client, hybrid RAG `/doc`, Whisper STT, Edge TTS, admin REST API, Swagger `/docs`). |
| `lava-frontend` | `lava-frontend` | `127.0.0.1:5175` | React 19 + TypeScript + Vite disajikan lewat Nginx 1.28 (Dashboard Admin, Peta Leaflet, Knowledge Base & preview garis merah `pdfjs-dist`, halaman `/wa-verify`). |
| `lava-evolution-api` | `lava-evolution-api` | `127.0.0.1:8085` | Evolution API `v2.3.7` (gateway WhatsApp Baileys + Evolution Manager UI di `/manager`). |
| `lava-evolution-db` | `lava-evolution-postgres` | Internal `5432` | PostgreSQL khusus Evolution API. |
| `lava-evolution-redis` | `lava-evolution-redis` | Internal `6379` | Redis pendamping Evolution API. |

### Pemisahan Jalur Chatbot (JANGAN UBAH TANPA IZIN)
- **Chat WhatsApp biasa (tanpa slash):** 100% fokus pada **MAGMA Indonesia API** (`AgentRouter.route_and_execute`). Jangan menyisipkan retrieval dokumen otomatis ke chat biasa.
- **Perintah `/doc <pertanyaan>` (alias `/dokumen`):** khusus **Knowledge Base (RAG)** (`AgentRouter.route_document_query`). Bila pengguna menanyakan status gunung api di dalam `/doc`, **MAGMA API tetap menang** (dokumen tidak boleh menggantikan atau mengubah status resmi PVMBG).

## 2. Aturan Ketat (Guardrails Wajib untuk AI Agent)

1. **Nol Kebocoran Kredensial:**
   - **Dilarang keras** mencetak, mencatat ke log, atau meng-commit isi `.env`, `backend/.env`, `SECRET_KEY`, `APP_ID`, `MAGMA_API_TOKEN`, `GROQ_API_KEY`, `GEMINI_API_KEY`, `OPENROUTER_API_KEY`, `MS_KEY`, `JWT_SECRET_KEY`, `EVOLUTION_API_KEY`, atau kata sandi admin.
   - Pastikan `.env` dan `backend/.env` tidak pernah masuk `git add` (hanya `.env.example`, `backend/.env.example`, `frontend/.env.example`).
2. **Lindungi Kuota Login MAGMA API (Maks. 1x Login/Jam):**
   - **Jangan** menghapus volume `lava-postgres-data` atau me-reset tabel `magma_api_tokens` yang menyimpan token aktif.
   - Setiap menjalankan `pytest` di container, **wajib** menimpa kredensial MAGMA dengan nilai kosong (`-e APP_ID="" -e SECRET_KEY="" -e MAGMA_API_TOKEN=""`) agar suite uji tidak memicu login ke server MAGMA asli.
3. **Kepatuhan Atribusi & Keselamatan PVMBG (Bagian 8):**
   - Pertahankan atribusi `MAGMA Indonesia, PVMBG`, timestamp dalam format **WIB (`UTC+7`)**, label `[SIMULASI DEMO]` untuk peringatan uji, dan catatan *"LAVA adalah asisten informasi pendukung, bukan kanal peringatan resmi PVMBG."*
   - LAVA tidak memprediksi bencana dan tidak boleh menyamar sebagai kanal peringatan resmi PVMBG/BMKG.
4. **Keamanan Admin WhatsApp & Dokumen RAG:**
   - Kata sandi admin **tidak pernah** dikirim lewat chat WhatsApp; autentikasi `/login` wajib melalui tautan sekali pakai `/wa-verify`.
   - OCR sengaja tidak diaktifkan: dokumen kosong, hasil scan tanpa teks, berisi gambar saja, rusak, terenkripsi, format tak didukung, atau duplikat wajib ditolak sesuai pesan validasi di `backend/services/rag_parser.py`.

## 3. Alur Menjalankan Proyek dari Nol (Panduan Eksekusi AI)

Ketika pengguna meminta *"jalankan proyek LAVA"* atau *"bantu saya setup LAVA"*, ikuti urutan berikut dan bimbing pengguna untuk kredensial yang hanya dimiliki pengguna:

### Langkah 1: Periksa Prasyarat & Siapkan File `.env`
```sh
docker compose version
test -f .env || cp .env.example .env
test -f backend/.env || cp backend/.env.example backend/.env
```
Minta pengguna mengisi (atau pastikan sudah terisi) pada:
- **`.env` (root):** `EVOLUTION_API_KEY`, `EVOLUTION_INSTANCE` (bawaan `lava-assistant`), `LAVA_FRONTEND_PORT` (bawaan `5175`), dan kata sandi PostgreSQL sebelum inisialisasi pertama.
- **`backend/.env`:**
  - MAGMA API: `BASE_URL=https://vsi.esdm.go.id/data`, `APP_ID`, `SECRET_KEY`, `MAGMA_CREDENTIAL_EXPIRES_AT`.
  - Admin & Auth: `MS_KEY`, `JWT_SECRET_KEY`, `DEFAULT_ADMIN_EMAIL`, `DEFAULT_ADMIN_PASSWORD`.
  - URL Publik (untuk tautan `/login` WA): `PUBLIC_DASHBOARD_URL` (lokal `http://127.0.0.1:5175`; wajib `https://...` saat demo daring).

### Langkah 2: Arahkan Pengguna Membuat & Memasang API Key Groq
Jika `GROQ_API_KEY` belum terpasang, pandu pengguna langkah demi langkah (rujukan lengkap: [`docs/PANDUAN_GROQ.md`](docs/PANDUAN_GROQ.md)):

1. Arahkan pengguna membuka **https://console.groq.com/keys** dan masuk dengan akun GroqCloud.
2. Pilih project yang digunakan, klik **Create API Key**, beri nama (misalnya `lava-hackathon`), lalu salin key (`gsk_...`).
3. Satu API key Groq sudah mencukupi untuk **Chat LLM** (`qwen/qwen3.8-27b`, cadangan `openai/gpt-oss-120b`) **sekaligus transkripsi Voice Note** (`whisper-large-v3`). Balasan suara keluar otomatis memakai `edge-tts` tanpa key tambahan.
4. Pilih salah satu cara pemasangan:
   - **Cara A (Lewat `backend/.env` sebelum/saat startup):**
     ```dotenv
     LLM_PROVIDER=groq
     LLM_FALLBACK_ORDER=groq,gemini,openrouter
     GROQ_API_KEY=<TEMPEL_KEY_GROQ_PENGGUNA>
     GROQ_MODEL=qwen/qwen3.8-27b
     GROQ_FALLBACK_MODEL=openai/gpt-oss-120b
     GROQ_WHISPER_MODEL=whisper-large-v3
     AUTO_VOICE_REPLY_ON_AUDIO=true
     ```
     Lalu muat ulang backend tanpa menghapus DB:
     ```sh
     docker compose up -d --no-deps --force-recreate lava-backend
     ```
   - **Cara B (Lewat Dashboard Admin setelah layanan jalan):**
     1. Login ke Dashboard Admin (`http://127.0.0.1:5175`) → buka menu **Performa AI** (`/ai-monitoring`).
     2. Pada kartu **Groq Cloud**, klik **Tambah Key** atau **Atur / Ganti Key**.
     3. Tempel API key baru, pastikan model utama `qwen/qwen3.8-27b` & cadangan `openai/gpt-oss-120b`, centang **Jadikan provider utama** & **Aktifkan dalam rantai fallback**, lalu klik **Simpan konfigurasi**. Key disimpan terenkripsi *write-only* di database dan langsung aktif tanpa restart container.
     4. Klik **Uji koneksi** untuk memastikan key valid dan melihat sisa kuota Groq.

### Langkah 3: Bangun Image & Jalankan Seluruh Stack
```sh
docker compose config -q
docker compose build
docker compose up -d
docker compose ps
curl -fsS http://127.0.0.1:8005/health
```
Pastikan pada respons `/health`:
- `"status": "ok"`
- `magma_auth.has_token` bernilai `true` (bila kredensial MAGMA valid)
- `llm.providers.groq.configured` bernilai `true`

### Langkah 4: Arahkan Pengguna Membuat Instance Evolution API & Menautkan WhatsApp
Pandu pengguna menghubungkan nomor WhatsApp uji ke Evolution API (`http://127.0.0.1:8085`):

#### Opsi A: Melalui Evolution API Manager (Web UI, Paling Mudah untuk Pengguna)
1. Buka **http://127.0.0.1:8085/manager** di browser.
2. Pada kolom **API Key**, masukkan nilai `EVOLUTION_API_KEY` dari file `.env` di root repo (bawaan template: `lava-hackathon-evolution-key`), lalu masuk.
3. Klik **Create Instance** (atau **Instance +**):
   - **Instance Name:** isi **persis sama** dengan nilai `EVOLUTION_INSTANCE` di `.env` (bawaan: **`lava-assistant`**, huruf kecil, tanpa spasi).
   - **Channel / Integration:** pilih **`Baileys`** (`WHATSAPP-BAILEYS`).
   - Klik **Save / Create**.
4. Klik instance `lava-assistant` yang baru dibuat → klik **Get QR Code** (atau **Connect**).
5. Minta pengguna membuka aplikasi **WhatsApp** di ponsel (gunakan nomor khusus bot/uji) → menu **⋮ (Titik Tiga) → Perangkat tertaut (Linked Devices) → Tautkan perangkat (Link a device)** → pindai QR code hingga status berubah menjadi **Connected / OPEN**.

#### Opsi B: Buat Instance Otomatis Lewat REST API Evolution (Dapat Dijalankan oleh AI Agent)
AI dapat membantu membuat instance langsung melalui API (membaca `EVOLUTION_API_KEY` dan `EVOLUTION_INSTANCE` dari `.env` tanpa mencetak nilainya ke output):
```sh
# Contoh struktur panggilan (ambil key & nama instance dari .env secara aman)
curl -fsS -X POST http://127.0.0.1:8085/instance/create \
  -H "apikey: $EVOLUTION_API_KEY" \
  -H "Content-Type: application/json" \
  -d "{\"instanceName\": \"$EVOLUTION_INSTANCE\", \"integration\": \"WHATSAPP-BAILEYS\", \"qrcode\": true}"
```
Setelah instance terbuat, arahkan pengguna membuka `http://127.0.0.1:8085/manager` pada instance tersebut untuk memindai QR code.

#### Konfigurasi Webhook Otomatis ke Backend LAVA (WAJIB Setelah Instance Terbuat)
Jalankan dari Swagger UI (`http://127.0.0.1:8005/docs` → **Authorize** pakai `MS_KEY` → `POST /api/v1/admin/whatsapp/configure-webhook` dengan body `{}`) **atau** melalui curl menggunakan `MS_KEY` dari `backend/.env`:
```sh
curl -fsS -X POST http://127.0.0.1:8005/api/v1/admin/whatsapp/configure-webhook \
  -H "Authorization: Bearer $MS_KEY" \
  -H "Content-Type: application/json" \
  -d '{}'
```
Pastikan respons memuat `"ok": true` dan URL webhook `http://lava-backend:8000/api/v1/webhook/evolution`, lalu verifikasi status koneksi:
```sh
curl -fsS http://127.0.0.1:8005/api/v1/admin/whatsapp/status \
  -H "Authorization: Bearer $MS_KEY"
```

### Langkah 5: Verifikasi Fungsional Cepat
- **Dashboard Admin:** `http://127.0.0.1:5175` (masuk dengan `DEFAULT_ADMIN_EMAIL` & `DEFAULT_ADMIN_PASSWORD`).
- **Swagger API:** `http://127.0.0.1:8005/docs`.
- **Tes WhatsApp (dari nomor pengguna lain ke nomor bot):**
  1. `/help` → menampilkan daftar perintah publik.
  2. `Bagaimana status Gunung Merapi saat ini?` → dijawab dari MAGMA API + menu lanjutan `1/2/3`.
  3. `/doc` dan `/doc Panduan mitigasi bencana` → dijawab dari Knowledge Base (setelah mengunggah dokumen valid seperti [`docs/Test-RAG/09_panduan_mitigasi_erupsi_valid.pdf`](docs/Test-RAG/09_panduan_mitigasi_erupsi_valid.pdf)).
  4. `/login` → masukkan email admin → buka tautan `/wa-verify` → verifikasi kata sandi → kirim file dokumen langsung di chat WhatsApp.

### Menghentikan Layanan
```sh
docker compose stop
```
*(Gunakan `docker compose stop`, bukan `docker compose down -v`, agar database PostgreSQL, token MAGMA, sesi Evolution WhatsApp, dan dokumen RAG tidak terhapus.)*

## 4. Perintah Pengujian & Audit Keamanan

### Suite Otomatis Backend (`pytest`, 157 tes)
```sh
docker compose run --rm --no-deps \
  -e APP_ID="" -e SECRET_KEY="" -e MAGMA_API_TOKEN="" \
  lava-backend python -m pytest -q tests/
```

### Suite Otomatis Frontend (`tsc` + `vitest`, 13 tes)
```sh
cd frontend && npx tsc --noEmit && npx vitest run
```

### Audit Kerentanan Dependensi (`pip-audit` & `npm audit`, wajib 0 CVE)
```sh
docker compose run --rm --no-deps \
  -e APP_ID="" -e SECRET_KEY="" -e MAGMA_API_TOKEN="" \
  lava-backend sh -c "pip install -q --no-cache-dir pip-audit && pip-audit --format columns --progress-spinner off"

cd frontend && npm audit
```

### Benchmark Multi-Turn 13 Bahasa Daerah (Opsional, Memakai Kuota Groq)
```sh
docker compose exec -T lava-backend python3 - < backend/scripts/benchmark_regional_languages.py
```

### Paket Dokumen Uji RAG Siap Pakai
Gunakan 13 berkas uji di [`docs/Test-RAG/`](docs/Test-RAG/) (kosong, scan tanpa teks, 1 gambar PDF/DOCX, rusak, terenkripsi, format PNG tak didukung, digital valid, campuran teks+gambar untuk verifikasi garis merah, DOCX valid, duplikat lintas Web-WA, serta konflik status + *prompt injection*).

## 5. Peta File Penting

| Area | Lokasi | Fungsi |
| :-- | :-- | :-- |
| Entrypoint & middleware keamanan | [`backend/main.py`](backend/main.py), [`backend/core/security.py`](backend/core/security.py), [`backend/core/config.py`](backend/core/config.py) | Lifespan, worker RAG, HSTS/header keamanan, JWT, bcrypt, rate limiting. |
| Integrasi MAGMA & alert | [`backend/services/magma_auth.py`](backend/services/magma_auth.py), [`backend/services/magma_client.py`](backend/services/magma_client.py), [`backend/services/alert_monitor.py`](backend/services/alert_monitor.py) | Login MAGMA (maks. 1x/jam), cache, polling & push peringatan berbasis lokasi (WIB). |
| Routing chatbot & bahasa | [`backend/services/whatsapp_processor.py`](backend/services/whatsapp_processor.py), [`backend/services/agent_router.py`](backend/services/agent_router.py), [`backend/services/regional_language.py`](backend/services/regional_language.py) | Slash commands, pemisahan jalur MAGMA vs `/doc`, 13 bahasa daerah, STT/TTS, `/laporan`. |
| Pipeline RAG & Admin WA | [`backend/services/rag_parser.py`](backend/services/rag_parser.py), [`backend/services/rag_embeddings.py`](backend/services/rag_embeddings.py), [`backend/services/rag_pipeline.py`](backend/services/rag_pipeline.py), [`backend/services/rag_retrieval.py`](backend/services/rag_retrieval.py), [`backend/services/whatsapp_admin_service.py`](backend/services/whatsapp_admin_service.py) | Validasi isi 9 kondisi, ekstraksi bbox garis merah, embedding 384-dim, hybrid cosine+BM25, `/login` tautan sekali pakai, antrean asinkron & audit log. |
| Dashboard Admin & Viewer | [`frontend/src/features/overview/Dashboard.tsx`](frontend/src/features/overview/Dashboard.tsx), [`frontend/src/features/knowledge-base/KnowledgeBase.tsx`](frontend/src/features/knowledge-base/KnowledgeBase.tsx), [`frontend/src/components/DocumentHighlightViewer.tsx`](frontend/src/components/DocumentHighlightViewer.tsx), [`frontend/src/features/auth/WhatsAppVerify.tsx`](frontend/src/features/auth/WhatsAppVerify.tsx) | Ringkasan grafik 7 hari, manajemen Knowledge Base, preview PDF `pdfjs-dist` + kotak garis merah, verifikasi `/wa-verify`. |
| Dokumentasi lengkap | [`README.md`](README.md), [`docs/USER_GUIDE.md`](docs/USER_GUIDE.md), [`docs/BAHASA_DAERAH.md`](docs/BAHASA_DAERAH.md), [`docs/CARA_MENJALANKAN.md`](docs/CARA_MENJALANKAN.md), [`docs/PANDUAN_GROQ.md`](docs/PANDUAN_GROQ.md), [`docs/SECURITY.md`](docs/SECURITY.md) | Gambaran proyek, User Guide visual 23 gambar, hasil uji 13 bahasa daerah, setup, panduan Groq, dan laporan keamanan. |

## 6. Demo Daring HTTPS

Saat aplikasi didemonstrasikan secara daring, wajib menggunakan **HTTPS** (lihat rincian di [`docs/SECURITY.md`](docs/SECURITY.md#2-kesiapan-dan-panduan-https-untuk-demo-daring)):
1. Atur di `backend/.env`:
   ```dotenv
   APP_ENV=production
   CORS_ALLOW_ORIGINS=https://<domain-demo-anda>
   PUBLIC_DASHBOARD_URL=https://<domain-demo-anda>
   WEBHOOK_SECRET=<rahasia-acak-min-32-karakter>
   ```
2. Muat ulang `lava-backend`: `docker compose up -d --no-deps --force-recreate lava-backend`.
3. Ekspos `http://127.0.0.1:5175` melalui **Cloudflare Tunnel** (`cloudflared tunnel --url http://127.0.0.1:5175`), **Caddy**, atau **Nginx + Let's Encrypt**.
