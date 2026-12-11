# Keamanan Aplikasi dan Hasil Pemindaian Dependensi LAVA

Dokumen ini merangkum implementasi keamanan aplikasi **LAVA** sesuai persyaratan keamanan MAGMA Indonesia API Hackathon 2026, meliputi manajemen kredensial, kesiapan HTTPS untuk demo daring, validasi masukan dan unggahan media, proteksi autentikasi seluruh fungsi administrasi dan unggah, serta hasil aktual pemindaian kerentanan dependensi (`pip-audit` dan `npm audit`).

Tanggal verifikasi terakhir: **12 Desember 2026**.

---

## Ringkasan Kepatuhan Persyaratan Keamanan

| No | Persyaratan Keamanan | Status | Implementasi Utama & Bukti |
| --: | :-- | :-- | :-- |
| 1 | Bebas Secret Key, token, kata sandi, dan kredensial pada kode sumber & riwayat Git; tersedia `.env.example` | Terpenuhi | 0 secret pada 110 berkas ter-track & riwayat Git; default sandi/kunci dihapus dari [`backend/core/config.py`](../backend/core/config.py); tersedia [`.env.example`](../.env.example), [`backend/.env.example`](../backend/.env.example), dan [`frontend/.env.example`](../frontend/.env.example). |
| 2 | Menggunakan HTTPS untuk aplikasi yang didemonstrasikan secara daring | Siap HTTPS | Header HSTS otomatis saat `X-Forwarded-Proto: https` / `APP_ENV=production` di [`backend/main.py`](../backend/main.py); header CSP/anti-clickjacking/MIME-sniffing di [`frontend/nginx.conf`](../frontend/nginx.conf); panduan reverse proxy TLS (Caddy / Nginx / Cloudflare Tunnel) pada bagian [Deployment HTTPS](#2-kesiapan-dan-panduan-https-untuk-demo-daring). |
| 3 | Validasi seluruh masukan pengguna dan unggahan berkas (jenis & ukuran) | Terpenuhi | Validasi ketat audio base64 & MIME allowlist (maks. 10 MB + anti-spoofing *magic bytes* + sanitasi nama berkas) di [`backend/services/whisper_transcriber.py`](../backend/services/whisper_transcriber.py); validasi berbasis **isi dokumen RAG** (PDF/DOCX/TXT/MD, maks. 10 MB, anti-scan/gambar/kosong/rusak/enkripsi/duplikat + sanitasi *prompt injection*) di [`backend/services/rag_parser.py`](../backend/services/rag_parser.py) & [`backend/services/rag_retrieval.py`](../backend/services/rag_retrieval.py); validasi Pydantic v2 di rute WhatsApp, webhook, dan admin. |
| 4 | Tidak ada fungsi unggah berkas maupun fungsi administrasi tanpa autentikasi | Terpenuhi | Seluruh `/api/v1/admin/*` (termasuk `/documents*` dan `/audit-logs`) dan `POST /api/v1/whatsapp/analyze` wajib Bearer token (JWT Admin HS256 / `MS_KEY` constant-time); `POST /api/v1/auth/register` wajib JWT Admin (`403` utk non-JWT); admin WhatsApp wajib autentikasi `/login` via **tautan verifikasi HTTPS sekali pakai** (`/wa-verify`, hash SHA-256, kata sandi tidak pernah dikirim di chat WA) + cek RBAC & status aktif live; rate limit brute-force login (`429`); opsi `WEBHOOK_SECRET` untuk webhook Evolution API. |
| 5 | Lampiran hasil pemindaian kerentanan dependensi (`pip-audit` & `npm audit`) dan perbaikan temuan | Terpenuhi | **`pip-audit`: 0 kerentanan** pada 70 paket Python (termasuk `pypdf`, `pdfplumber`, `python-docx`, `rank-bm25`); **`npm audit`: 0 kerentanan** pada 528 dependensi frontend (termasuk `pdfjs-dist 6.5.438`). |

---

## 1. Manajemen Kredensial dan Audit Kode Sumber

### Pengendalian Kredensial
- **Pemisahan rahasia lewat environment variable:** Seluruh kredensial (`APP_ID`, `SECRET_KEY` MAGMA, `GROQ_API_KEY`, `GEMINI_API_KEY`, `OPENROUTER_API_KEY`, `MS_KEY`, `JWT_SECRET_KEY`, `EVOLUTION_API_KEY`, `WEBHOOK_SECRET`, serta kata sandi database dan admin) dibaca dari `.env` lokal yang diabaikan oleh [`.gitignore`](../.gitignore).
- **Tanpa nilai rahasia bawaan di kode sumber:** [`backend/core/config.py`](../backend/core/config.py) tidak memuat kata sandi admin, API key, maupun JWT secret statis. Jika `JWT_SECRET_KEY` belum diisi pada pengembangan lokal, aplikasi membuat kunci acak sementara per proses via `secrets.token_urlsafe(32)`.
- **Berkas contoh konfigurasi lengkap:**
  - [`.env.example`](../.env.example) untuk Docker Compose (PostgreSQL, Evolution API, port frontend).
  - [`backend/.env.example`](../backend/.env.example) untuk MAGMA API, AI provider, batas unggahan, CORS, webhook secret, dan autentikasi admin.
  - [`frontend/.env.example`](../frontend/.env.example) untuk proxy pengembangan lokal.
- **Penyimpanan aman token & API key di sisi server:**
  - Login MAGMA API hanya dijalankan dari backend ([`backend/services/magma_auth.py`](../backend/services/magma_auth.py)), token disimpan di tabel `magma_api_tokens` dan dipakai ulang (menghormati batas 1 login/jam), serta tidak pernah dikirim ke browser.
  - API key provider AI yang ditambahkan administrator melalui dashboard disimpan **terenkripsi simetris terautentikasi** (*derived key* + HMAC berbasis `JWT_SECRET_KEY`) di [`backend/services/ai_config_service.py`](../backend/services/ai_config_service.py), bersifat *write-only*, dan tidak pernah dikembalikan oleh API maupun dicetak ke log.
  - Kata sandi admin di-hash dengan `bcrypt` ([`backend/core/security.py`](../backend/core/security.py)); pembandingan kunci internal `MS_KEY` dan `WEBHOOK_SECRET` menggunakan `hmac.compare_digest` (tahan *timing attack*).

### Hasil Audit Repositori & Riwayat Git
Pemindaian pola kredensial terhadap seluruh **110 berkas ter-track** dan **seluruh riwayat commit Git** (`git log --all`) pada 12 Desember 2026 menunjukkan:
- Berkas `.env` rahasia yang ter-track di Git: **0** (hanya `.env.example`, `backend/.env.example`, `frontend/.env.example`).
- Kunci API penyedia AI (`gsk_*`, `AIza*`, `sk-or-v1-*`) dan private key (`BEGIN PRIVATE KEY`) di kode sumber maupun riwayat Git: **0 temuan**.
- Kredensial default hardcoded (`lavaadmin123`, `lava-dev-api-key-change-me`) pada kode sumber & skrip: **0 temuan**.

---

## 2. Kesiapan dan Panduan HTTPS untuk Demo Daring

### Perlindungan Transport dan Header HTTP
- **HSTS otomatis:** `SecurityHeadersMiddleware` di [`backend/main.py`](../backend/main.py) otomatis menambahkan header `Strict-Transport-Security: max-age=31536000; includeSubDomains` saat permintaan diterima melalui HTTPS (`X-Forwarded-Proto: https`, skema `https`, atau `APP_ENV=production`).
- **Header keamanan standar (Backend & Nginx):**
  - `X-Content-Type-Options: nosniff`
  - `X-Frame-Options: DENY`
  - `Referrer-Policy: strict-origin-when-cross-origin`
  - `Permissions-Policy: camera=(), microphone=(), geolocation=()`
  - `Cache-Control: no-store` pada seluruh respons `/api/v1/auth/*` dan `/api/v1/admin/*`
  - `Content-Security-Policy` ketat di [`frontend/nginx.conf`](../frontend/nginx.conf) (mengizinkan aset `self`, web worker lokal `worker-src 'self' blob:` untuk `pdfjs-dist`, peta tile `https://*.tile.openstreetmap.org`, dan tautan gambar `https://magma.esdm.go.id`; `frame-ancestors 'none'`).
  - `server_tokens off;` di Nginx untuk mencegah kebocoran versi server.
- **Pembatasan eksposur & CORS:**
  - Port backend di [`docker-compose.yml`](../docker-compose.yml) diikat hanya ke loopback host (`127.0.0.1:8005:8000`) sehingga seluruh trafik publik masuk lewat reverse proxy HTTPS dan frontend Nginx.
  - `CORSMiddleware` menggunakan daftar origin eksplisit dari `CORS_ALLOW_ORIGINS` (bukan wildcard `*`) dengan metode dan header terbatas (`GET, POST, PUT, DELETE, OPTIONS` dan `Authorization, Content-Type`).

### Konfigurasi HTTPS untuk Demo Daring

Sebelum demonstrasi daring, atur variabel berikut pada `backend/.env`:

```env
APP_ENV=production
CORS_ALLOW_ORIGINS=https://lava.domain-demo.id
PUBLIC_DASHBOARD_URL=https://lava.domain-demo.id
WEBHOOK_SECRET=<ISI_RAHASIA_WEBHOOK_ACAK_MIN_32_KARAKTER>
```

#### Opsi A — Caddy (Otomatis Sertifikat TLS Let's Encrypt)
```caddyfile
lava.domain-demo.id {
    encode gzip zstd
    reverse_proxy 127.0.0.1:5175 {
        header_up X-Forwarded-Proto https
    }
}
```

#### Opsi B — Nginx Reverse Proxy dengan Sertifikat Let's Encrypt (Certbot)
```nginx
server {
    listen 80;
    server_name lava.domain-demo.id;
    return 301 https://$host$request_uri;
}

server {
    listen 443 ssl http2;
    server_name lava.domain-demo.id;

    ssl_certificate     /etc/letsencrypt/live/lava.domain-demo.id/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/lava.domain-demo.id/privkey.pem;
    ssl_protocols       TLSv1.2 TLSv1.3;

    add_header Strict-Transport-Security "max-age=31536000; includeSubDomains" always;

    location / {
        proxy_pass http://127.0.0.1:5175;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto https;
    }
}
```

#### Opsi C — Cloudflare Tunnel (HTTPS Instan Tanpa Port Forwarding)
```sh
cloudflared tunnel --url http://127.0.0.1:5175
```
Cloudflare Tunnel menyediakan endpoint `https://*.trycloudflare.com` (atau domain kustom) berenkripsi TLS penuh yang langsung meneruskan `X-Forwarded-Proto: https` ke `lava-frontend` dan `lava-backend`.

---

## 3. Validasi Masukan Pengguna dan Unggahan Media

### Validasi Unggahan Audio / Voice Note
Seluruh payload audio (baik dari endpoint `POST /api/v1/whatsapp/analyze` maupun webhook Evolution API) divalidasi oleh [`validate_base64_audio_payload`](../backend/services/whisper_transcriber.py) dan [`validate_audio_bytes`](../backend/services/whisper_transcriber.py) sebelum dikirim ke Groq Whisper:

| Kontrol Validasi | Aturan yang Diterapkan |
| :-- | :-- |
| **Batas ukuran berkas** | Maksimal **10 MB** (`MAX_AUDIO_UPLOAD_BYTES=10485760`), diperiksa sebelum dan sesudah dekode base64. Nginx juga membatasi `client_max_body_size 15m;`. |
| **Allowlist tipe MIME** | Hanya menerima `audio/ogg`, `audio/opus`, `audio/mpeg`, `audio/mp3`, `audio/mp4`, `audio/m4a`, `audio/x-m4a`, `audio/wav`, `audio/x-wav`, `audio/webm`, `audio/aac`, `audio/amr`, `audio/flac` (parameter codec seperti `; codecs=opus` dinormalisasi). Tipe lain (`application/pdf`, `text/html`, `image/png`, executable) ditolak dengan HTTP `422`. |
| **Anti-spoofing *magic bytes*** | Memeriksa header biner awal; menolak berkas HTML/script (`<!doctype`, `<html`, `<script`, `<?xml`), PDF (`%PDF-`), binary executable (`MZ`, `\x7fELF`), arsip ZIP (`PK\x03\x04`), maupun gambar (`PNG`, `JPEG`, `GIF`) yang menyamar dengan MIME `audio/*`. |
| **Validasi base64 & nama berkas** | Dekode base64 ketat (`validate=True`); nama berkas multipart disanitasi via `sanitize_audio_filename` untuk mencegah *path traversal* dan injeksi header CRLF. |

### Validasi Unggahan Dokumen Knowledge Base (RAG) & Pertahanan *Prompt Injection*
Seluruh unggahan dokumen melalui dashboard admin maupun WhatsApp melewati validator isi terpadu di [`backend/services/rag_parser.py`](../backend/services/rag_parser.py) dan pipeline atomik di [`backend/services/rag_pipeline.py`](../backend/services/rag_pipeline.py):

| Kontrol Validasi Dokumen | Aturan yang Diterapkan |
| :-- | :-- |
| **Batas ukuran & format** | Maksimal **10 MB** (`MAX_DOCUMENT_UPLOAD_BYTES=10485760`); hanya mengizinkan format digital `.pdf`, `.docx`, `.txt`, `.md`. Berkas executable (`MZ`, `\x7fELF`), HTML/script (`<script`), atau format lain ditolak dengan pesan `Format dokumen tidak didukung.`. |
| **Validasi berbasis isi** | Memeriksa lapisan teks nyata dan integritas berkas: menolak dokumen kosong (`Dokumen kosong dan tidak dapat diproses.`), PDF hasil scan tanpa teks (`Dokumen hasil scan belum didukung oleh fitur ini.`), dokumen berisi gambar saja (`Dokumen tidak mengandung teks yang dapat diekstraksi.`), dokumen rusak (`Dokumen rusak atau tidak dapat dibaca.`), dan dokumen terenkripsi (`Dokumen dilindungi dan tidak dapat diproses.`). |
| **Deduplikasi lintas kanal** | Hash `SHA-256` isi berkas mencegah duplikasi lintas Dashboard Web dan WhatsApp (`Dokumen sudah tersedia dalam sistem.`). |
| **Integritas & rollback DB** | Penyimpanan dokumen, chunk, koordinat, dan embedding berjalan dalam satu transaksi PostgreSQL; kegagalan tahap apa pun memicu rollback otomatis sehingga data tak lengkap tidak pernah menjadi sumber aktif RAG. Penghapusan dokumen memicu `ON DELETE CASCADE` dan penghapusan berkas fisik. |
| **Anti *Prompt Injection* & Prioritas MAGMA** | [`sanitize_rag_chunk_for_prompt`](../backend/services/rag_retrieval.py) menyaring pola instruksi berbahaya (*ignore previous instructions*, *system prompt*, *override status*) sebelum chunk disajikan sebagai referensi data murni. Status kebencanaan resmi selalu diprioritaskan dari MAGMA API dan tidak dapat diubah oleh dokumen Knowledge Base. |

### Keamanan Autentikasi Admin WhatsApp (`/login`)
- **Tanpa kata sandi di chat WhatsApp:** `/login` hanya meminta email terdaftar, lalu menghasilkan tautan verifikasi HTTPS sekali pakai (`/wa-verify?token=...`) dengan `token_hash` SHA-256 dan masa berlaku `WHATSAPP_AUTH_LINK_TTL_MINUTES` (default 10 menit). Kata sandi diverifikasi melalui endpoint terenkripsi terhadap tabel `admin_users` (`bcrypt`) dan tidak pernah dicatat ke log maupun riwayat percakapan.
- **RBAC, masa berlaku, & pencabutan langsung:** Non-admin (`role != "admin"`) ditolak; sesi dibatasi `WHATSAPP_ADMIN_SESSION_MINUTES` (default 480 menit); pencabutan via `/logout` atau penonaktifan akun (`is_active = false`) langsung mengakhiri akses pada perintah berikutnya; pembatasan brute-force berlaku pada endpoint verifikasi; webhook retry dicegah dengan `idempotency_key`; seluruh aktivitas admin terekam di `admin_audit_logs`.

### Validasi Masukan Teks, Koordinat, dan Parameter Admin
- **WhatsApp Analyze ([`backend/routes/v1/whatsapp.py`](../backend/routes/v1/whatsapp.py)):**
  - `phone_number`: panjang 5–64 karakter dengan regex karakter aman `^[0-9A-Za-z@._:+-]{5,64}$`.
  - `user_input`: dibatasi maksimal **4.000 karakter** (sama halnya pada parser webhook di [`backend/routes/v1/webhook.py`](../backend/routes/v1/webhook.py)).
  - `latitude` (`-90.0..90.0`) dan `longitude` (`-180.0..180.0`) wajib diisi berpasangan.
- **Dashboard Admin ([`backend/routes/v1/admin.py`](../backend/routes/v1/admin.py)):**
  - `TriggerAlertRequest`: `disaster_type` dan `severity` memakai tipe `Literal` ketat; `0 < radius_km <= 500`; `title` 3–200 karakter; `summary` 3–2.000 karakter; koordinat tervalidasi.
  - `ConfigureWebhookRequest`: `callback_url` wajib berawalan `http://` atau `https://` (menolak skema berbahaya seperti `javascript:`).
  - `UpdateReportRequest`: `status` dan `priority` memakai `Literal` ketat; `admin_notes` maks. 2.000 karakter.
  - Parameter paginasi `limit` pada endpoint daftar dibatasi `1 <= limit <= 200`.
- **Autentikasi Admin ([`backend/routes/v1/auth.py`](../backend/routes/v1/auth.py)):**
  - `RegisterAdminRequest`: `name` 2–120 karakter, `email` divalidasi `EmailStr`, `password` 8–72 karakter/byte.
  - **Brute-force rate limiter:** Maksimal `AUTH_LOGIN_MAX_ATTEMPTS` (default `10`) kegagalan login per kombinasi IP + email dalam jendela `AUTH_LOGIN_WINDOW_SECONDS` (default `300` detik); percobaan berlebih ditolak dengan HTTP `429`.

---

## 4. Matriks Autentikasi Endpoint

Tidak ada fungsi unggah berkas maupun fungsi administrasi yang dapat diakses tanpa autentikasi.

| Kelompok Endpoint | Metode & Path | Mekanisme Autentikasi | Akses Tanpa Auth |
| :-- | :-- | :-- | :-- |
| Kesehatan layanan | `GET /health` | Publik (hanya status non-sensitif; tanpa secret/token) | `200 OK` |
| Login admin | `POST /api/v1/auth/login` | Kredensial bcrypt + rate limit brute-force (`429`) | `401` bila salah |
| Identitas sesi | `GET /api/v1/auth/me` | Bearer JWT Admin atau `MS_KEY` | `401 Unauthorized` |
| Registrasi admin baru | `POST /api/v1/auth/register` | **Wajib Bearer JWT Admin aktif** (`require_admin_jwt`) | `401` (`403` utk `MS_KEY`) |
| Verifikasi tautan login WA | `GET/POST /api/v1/auth/whatsapp-verify` | Token acak sekali pakai (hash SHA-256, TTL terbatas) + sandi bcrypt + rate limit brute-force (`429`) | `404`/`410`/`401` bila tidak valid/kedaluwarsa |
| Analisis / unggah audio | `POST /api/v1/whatsapp/analyze` | Bearer JWT Admin atau `MS_KEY` | `401 Unauthorized` |
| Seluruh API Dashboard Admin (termasuk Knowledge Base & Audit Log) | `GET/POST/PUT/DELETE /api/v1/admin/*` (`/documents*`, `/audit-logs`, dll.) | Router-level `Depends(require_admin_or_api_key)` + cek `role == "admin"` | `401 Unauthorized` (`403` non-admin) |
| Webhook Evolution API | `POST /api/v1/webhook/evolution` | Jaringan internal Docker + opsional `WEBHOOK_SECRET` constant-time (`X-Webhook-Secret` / `apikey` / `?token=`) | `401` bila `WEBHOOK_SECRET` aktif dan tidak cocok |

---

## 5. Hasil Pemindaian Kerentanan Dependensi

### 5.1 Backend Python (`pip-audit`)

#### Riwayat Remediasi Temuan
Pada pemindaian awal terhadap image `lava-backend` (`python:3.11-slim`), `pip-audit` mendeteksi **16 kerentanan pada 3 paket**:
1. **`pip 24.0`** (12 advisories) — diperbaiki dengan upgrade ke `pip>=26.3.1` (`26.3.1`) di [`backend/Dockerfile`](../backend/Dockerfile).
2. **`setuptools 79.0.1`** (3 advisories) — diperbaiki dengan upgrade ke `setuptools>=84.1.0` (`84.2.1`) di [`backend/Dockerfile`](../backend/Dockerfile).
3. **`deep-translator 1.11.4`** (`PYSEC-2022-252`, tanpa rilis perbaikan upstream) — paket dihapus dari [`backend/requirements.txt`](../backend/requirements.txt) dan diganti dengan pemanggilan HTTPS `requests` langsung pada [`backend/services/regional_language.py`](../backend/services/regional_language.py).

#### Hasil Pemindaian Akhir (12 Desember 2026)
Perintah yang dijalankan pada image `hackton-lava-backend:latest` (70 paket terpasang termasuk `fastapi 0.167.0`, `starlette 1.10.0`, `pydantic 2.14.4`, `SQLAlchemy 2.1.10`, `PyJWT 2.15.1`, `bcrypt 5.1.0`, `pypdf 7.3.1`, `pdfplumber 0.11.11`, `python-docx 1.2.0`, `rank-bm25 0.2.2`, `requests 2.34.2`, `urllib3 2.8.0`, `pip 26.3.1`, `setuptools 84.2.1`, `wheel 0.46.3`):

```sh
docker compose run --rm --no-deps -e APP_ID="" -e SECRET_KEY="" lava-backend \
  sh -c "pip install -q --no-cache-dir pip-audit && pip-audit --format columns --progress-spinner off"
```

Output aktual (exit code `0`):

```text
No known vulnerabilities found
```

Ringkasan `pip-audit`:
- Total paket dipindai: **70 paket Python**
- Kerentanan ditemukan: **0** (Kritis: `0`, Tinggi: `0`, Sedang: `0`, Rendah: `0`)

---

### 5.2 Frontend TypeScript / React (`npm audit`)

#### Hasil Pemindaian Akhir (12 Desember 2026)
Perintah yang dijalankan pada direktori [`frontend/`](../frontend/):

```sh
cd frontend && npm audit
```

Output aktual (exit code `0`):

```text
found 0 vulnerabilities
```

Ringkasan metadata `npm audit --json`:
- Total dependensi dipindai: **528 paket** (`122` produksi termasuk `pdfjs-dist 6.5.438`, `394` pengembangan)
- Kerentanan ditemukan: **0** (`critical: 0`, `high: 0`, `moderate: 0`, `low: 0`, `info: 0`)

---

## 6. Verifikasi Pengujian Keamanan Otomatis

Selain pemindaian dependensi, seluruh kontrol keamanan diverifikasi secara otomatis melalui suite [`backend/tests/test_security.py`](../backend/tests/test_security.py) dan [`backend/tests/test_rag_and_wa_admin.py`](../backend/tests/test_rag_and_wa_admin.py):
- Penolakan `401` pada seluruh endpoint admin (termasuk Knowledge Base & audit log), autentikasi, dan unggah audio tanpa token/token tidak valid, serta `403` pada akses non-admin dan pendaftaran admin non-JWT.
- Penolakan `422` untuk MIME tidak diizinkan, berkas non-audio terselubung (`<script>`, HTML, PDF, MZ/EXE, ELF, PNG), payload audio melebihi batas ukuran, dokumen kosong/scan/gambar-saja/rusak/terenkripsi/duplikat, base64 rusak, koordinat di luar batas, teks > 4.000 karakter, URL `javascript:`, dan parameter admin di luar rentang.
- Verifikasi *prompt-injection defense* pada dokumen RAG, prioritas MAGMA API atas konflik status dokumen, rollback transaksi saat kegagalan embedding, tautan sekali pakai `/login` WhatsApp (tolak kedaluwarsa, tolak pakai ulang, tolak non-admin, pencabutan sesi saat admin dinonaktifkan, idempotensi webhook), `WEBHOOK_SECRET`, header keamanan HTTP + HSTS (`X-Forwarded-Proto: https`), `Cache-Control: no-store`, rate limiting login `429`, dan nol kredensial hardcoded di `core/config.py`.

Hasil eksekusi pengujian penuh pada **12 Desember 2026**:
- Backend (`python -m pytest -q tests/`): **157 lulus, 0 gagal**.
- Frontend (`npx tsc --noEmit && npx vitest run`): **0 galat TypeScript, 12/12 tes lulus**.
