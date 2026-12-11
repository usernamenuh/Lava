# Backend LAVA

Backend LAVA menerima pesan WhatsApp dari Evolution API, mengambil data kebencanaan dari MAGMA Indonesia, memadukannya dengan **Knowledge Base (RAG)** dokumen resmi admin, dan mengirim balasan berupa teks atau suara. FastAPI juga menyediakan API untuk dashboard admin, pendaftaran lokasi, peringatan otomatis, laporan warga, pemantauan penggunaan AI, pengelolaan dokumen Knowledge Base, serta autentikasi admin WhatsApp berbasis tautan sekali pakai.

Untuk menyiapkan Docker Compose, kredensial, dan koneksi WhatsApp, buka [Cara Menjalankan LAVA](../docs/CARA_MENJALANKAN.md). Diagram sistem lengkap dan diagram alur A sampai D tersedia di [README utama](../README.md#alur-sistem-lava).

## Alur pemrosesan

### Pesan WhatsApp dan data resmi

<details>
<summary>Buka diagram A. Alur asisten informasi kebencanaan</summary>

[![Diagram pemrosesan pesan WhatsApp dari pesan masuk hingga balasan LAVA](../docs/flowcharts/Flowchart_A_Asisten_Informasi_Kebencanaan.png)](../docs/flowcharts/Flowchart_A_Asisten_Informasi_Kebencanaan.png)

</details>

**Penjelasan alur**

1. Evolution API meneruskan pesan masuk ke `POST /api/v1/webhook/evolution`. FastAPI menyaring event, memeriksa duplikasi berdasarkan ID pesan, lalu menjadwalkan pemrosesan setelah menerima permintaan.
2. `WhatsAppProcessor` memuat sesi pengguna dan menangani perintah, konfirmasi, lokasi, laporan warga, atau pertanyaan. Jika input berupa pesan suara, Groq Whisper mengubah audio menjadi teks.
3. Untuk pertanyaan informasi, pemroses menyiapkan bahasa dan konteks. `AgentRouter` memilih fungsi yang sesuai, misalnya mengambil status gunung api, laporan aktivitas, erupsi, gempa, atau gerakan tanah.
4. Klien MAGMA mengambil data resmi dan menyimpan hasil sementara dengan batas usia cache. Jawaban memakai data yang tersedia beserta tanggal dan sumber ketika tersedia. Saat data tidak bisa dipastikan, chatbot menyampaikan keterbatasan itu.
5. Backend menyimpan riwayat percakapan dan meneruskan balasan melalui Evolution API. Edge TTS menyiapkan balasan suara bila mode suara aktif atau auto-reply suara berlaku.

### Bahasa dan AI

Modul bahasa mendeteksi bahasa dari pesan atau mengikuti pilihan `/bahasa`. Nama gunung, level, angka, satuan, dan bagian rekomendasi resmi dilindungi ketika jawaban diterjemahkan. Terjemahan yang gagal memenuhi pemeriksaan fakta dapat dikembalikan ke jawaban awal.

Groq, Gemini, dan OpenRouter tersedia sebagai pilihan model. Backend mencoba penyedia yang terkonfigurasi sesuai urutan fallback dan batas waktu panggilan. Pengaturan provider yang disimpan admin bisa menimpa konfigurasi dari `.env` (API key disimpan terenkripsi *write-only* di database). Untuk bahasa tertentu (`jv`, `su`), cadangan terjemahan menggunakan permintaan HTTPS `requests` langsung saat fallback diaktifkan (tanpa dependensi `deep-translator`). Statistik panggilan disimpan agar admin dapat memeriksa latensi, penggunaan token, dan kegagalan. Rincian kontrol keamanan dan hasil pemindaian `pip-audit` tersedia di [dokumen keamanan aplikasi](../docs/SECURITY.md).

### Lokasi, peringatan, dan laporan warga

- **Lokasi.** Saat pengguna membagikan lokasi, backend memeriksa lokasi dan meminta persetujuan untuk mengirim peringatan. Setelah pengguna menyetujui, backend mengaktifkan peringatan untuk lokasi tersebut. Informasi lokasi sementara dan riwayat pesan dapat tercatat sebelum persetujuan diberikan.
- **Peringatan otomatis.** Monitor memeriksa MAGMA secara berkala, mendeteksi kejadian atau perubahan status yang relevan, lalu mencocokkannya dengan lokasi yang peringatannya aktif. Backend mencatat hasil pengiriman dari Evolution API.
- **Laporan warga.** Perintah `/laporan` menyimpan draf kategori, lokasi, dan keterangan. Setelah pengguna mengonfirmasi, laporan tersedia di dashboard admin. Admin dapat memperbarui status dan memilih apakah perlu mengirim kabar lewat WhatsApp.
- **Knowledge Base (RAG) dan pipeline pemrosesan dokumen.** Unggahan dokumen (Web maupun WhatsApp) melewati satu pipeline terpadu di [`services/rag_pipeline.py`](services/rag_pipeline.py):
  1. **Validasi berbasis isi** ([`services/rag_parser.py`](services/rag_parser.py)): memeriksa integritas format (`PDF`, `DOCX`, `TXT`, `MD`; maks. 10 MB), enkripsi, dokumen kosong, PDF hasil scan tanpa lapisan teks, dokumen berisi gambar saja, serta duplikasi hash SHA-256 lintas Web dan WhatsApp.
  2. **Ekstraksi teks & koordinat *bounding box*:** `pdfplumber` + `pypdf` mengekstrak teks serta koordinat garis teks ternormalisasi (`[0..1]`) per halaman — hanya untuk blok teks valid, tanpa menandai area gambar — agar dashboard dapat menampilkan **garis merah** akurat pada pratinjau dokumen.
  3. **Pembersihan, chunking, & embedding:** teks dibersihkan, dipecah menjadi chunk bertumpang tindih (`RAG_CHUNK_SIZE_CHARS=900`, `RAG_CHUNK_OVERLAP_CHARS=150`) dengan metadata lengkap (`document_id`, `chunk_index`, `page_number`, `char_start`, `char_end`, `bboxes`), lalu diubah menjadi vektor embedding 384-dimensi (`lava-multilingual-hash-384` atau opsional Gemini `text-embedding-004` di [`services/rag_embeddings.py`](services/rag_embeddings.py)).
  4. **Penyimpanan atomik & rollback:** dokumen, chunk, koordinat, dan embedding disimpan dalam transaksi PostgreSQL tunggal (`rag_documents`, `rag_chunks`, `rag_jobs`); jika tahap embedding atau penyimpanan gagal, seluruh chunk/embedding di-rollback dan status tercatat `Failed` sehingga tidak pernah masuk ke pencarian aktif.
  5. **Pemisahan jalur `/doc`, pencarian hibrida, & perlindungan *prompt injection*:** Chat biasa tanpa awalan perintah tetap 100% fokus pada MAGMA API (`AgentRouter.route_and_execute`). Pertanyaan seputar dokumen Knowledge Base dilayani khusus melalui perintah `/doc <pertanyaan>` (alias `/dokumen`, memakai `AgentRouter.route_document_query` dan [`services/rag_retrieval.py`](services/rag_retrieval.py)) yang menggabungkan skor kosinus vektor embedding + `BM25Okapi` + kecocokan leksikal, menyaring instruksi berbahaya dari konten dokumen, tetap memprioritaskan **MAGMA API** bila ada pertanyaan/konflik status resmi gunung api, dan mencantumkan sumber dokumen beserta nomor halaman.
- **Autentikasi & unggah dokumen admin WhatsApp.** [`services/whatsapp_admin_service.py`](services/whatsapp_admin_service.py) mengelola `/login` (meminta email terdaftar lalu mengirim tautan verifikasi HTTPS sekali pakai ke `/wa-verify` dengan token hash SHA-256 tanpa pernah mengirim kata sandi di chat), `/logout`, `/upload`, `/documents`, `/status`, `/cancel`, dan `/help` sesuai peran. Pengiriman file dokumen lewat WhatsApp memakai worker antrean asinkron (`rag_worker_runner`) dengan retry, timeout, idempotensi webhook, notifikasi progres WhatsApp aktual, dan sinkronisasi langsung ke dashboard admin.

## Provider AI yang disarankan

Kami menyarankan **Groq** untuk memulai. Key Groq yang sama dipakai untuk model chat dan Whisper. Untuk membuat audio balasan, backend memakai Edge TTS. [Ikuti panduan API key Groq](../docs/PANDUAN_GROQ.md) untuk mendapatkan key dan memasangnya lewat `.env` atau dashboard admin.

## Teknologi dan kegunaannya

Versi paket Python dan SQLite di bawah berasal dari container backend lokal. File [requirements.txt](requirements.txt) menggunakan rentang versi, sehingga build baru bisa memasang versi yang berbeda. Versi layanan mengikuti tag image dan baris AI memakai ID model bawaan.

| Bagian | Teknologi | Versi atau model | Kegunaan |
| :-- | :-- | :-- | :-- |
| Backend | Python | `3.11` | Menjalankan kode backend. |
| Backend | FastAPI | `0.167.0` | Menyediakan endpoint HTTP, webhook, dan Swagger UI. |
| Backend | Uvicorn | `0.56.0` | Menjalankan aplikasi FastAPI sebagai server ASGI. |
| Validasi | Pydantic | `2.14.4` | Memeriksa body permintaan dan klasifikasi terstruktur. |
| Database | PostgreSQL | `15` | Menyimpan sesi, lokasi, laporan warga, peringatan, serta konfigurasi admin. Evolution API memakai database terpisah. |
| Database | SQLAlchemy | `2.1.10` | Memetakan model dan mengelola koneksi database. |
| Database | asyncpg | `0.32.0` | Menjadi driver PostgreSQL untuk sesi asinkron. |
| Database | psycopg2-binary | `2.9.13` | Menjadi driver PostgreSQL untuk sesi sinkron. |
| Database tes | aiosqlite | `0.22.1` | Menjadi driver SQLite asinkron. |
| Integrasi HTTP | HTTPX | `0.29.0` | Menghubungi gateway Evolution API dari proses asinkron. |
| Integrasi HTTP | Requests | `2.34.2` | Mengirim permintaan sinkron ke MAGMA dan layanan AI. |
| Data resmi | MAGMA Stakeholder API | `v2` | Menyediakan status gunung, laporan aktivitas dan rekomendasi (VAR), laporan erupsi (VEN), peringatan penerbangan (VONA), serta data kebencanaan lain. |
| Kanal WhatsApp | Evolution API | `v2.3.7` | Meneruskan event WhatsApp dan mengirim teks serta audio. |
| AI percakapan | Groq | qwen/qwen3.8-27b (chat), openai/gpt-oss-120b (cadangan) | Menjalankan model chat yang disarankan untuk LAVA. |
| AI percakapan | Google Gemini | `gemini-2.5-flash` | Menjadi pilihan provider tambahan untuk pemrosesan bahasa. |
| AI percakapan | OpenRouter | `openrouter/free` | Menjadi pilihan provider tambahan melalui model atau rute yang dikonfigurasi. |
| Pengenalan nama | RapidFuzz | `3.14.7` | Membantu mencocokkan variasi ejaan nama gunung. |
| RAG Parsing PDF | pypdf & pdfplumber | `7.3.1` / `0.11.11` | Validasi isi PDF (enkripsi, scan/gambar, rusak) serta ekstraksi teks dan koordinat *bounding box*. |
| RAG Parsing DOCX | python-docx | `1.2.0` | Validasi dan ekstraksi paragraf serta tabel dari dokumen `.docx`. |
| RAG Retrieval | rank-bm25 | `0.2.2` | Pencarian leksikal BM25 yang digabungkan dengan vektor embedding 384-dimensi untuk hybrid RAG. |
| Lokasi | geopy | `2.5.0` | Mendukung pencarian koordinat atau nama wilayah. |
| Suara masuk | Groq Whisper | `whisper-large-v3` | Mengubah pesan suara menjadi teks. |
| Suara keluar | Edge TTS | `7.4.2` | Mengubah jawaban teks menjadi audio. |
| Akses admin | PyJWT | `2.15.1` | Membuat dan memvalidasi token sesi. |
| Akses admin | bcrypt | `5.1.0` | Membuat dan memeriksa hash kata sandi. |
| Konfigurasi | python-dotenv | `1.2.4` | Membaca pengaturan dari file .env backend. |
| Data formulir | python-multipart | `0.0.34` | Mendukung penguraian payload formulir multipart. |
| Pengujian | pytest | `9.2.0` | Menjalankan suite backend. |
| Pengujian | pytest-asyncio | `1.5.0` | Menjalankan tes asinkron. |
| Database tes | SQLite | `3.46.1` | Menyediakan database terpisah untuk tes backend. |

## Struktur folder

| Folder atau file | Isi |
| :-- | :-- |
| [`main.py`](main.py) | Entrypoint FastAPI, startup, dan health check. |
| [`core/`](core/) | Konfigurasi environment, hash kata sandi, JWT, dan autentikasi API. |
| [`db/`](db/) dan [`models/`](models/) | Engine dan sesi database, serta model SQLAlchemy. |
| [`routes/v1/`](routes/v1/) | Endpoint autentikasi, webhook, analisis pesan, dan dashboard admin. |
| [`services/`](services/) | Logika chatbot, MAGMA, AI, audio, laporan, peringatan, pipeline RAG (`rag_parser.py`, `rag_embeddings.py`, `rag_pipeline.py`, `rag_retrieval.py`), dan admin WhatsApp (`whatsapp_admin_service.py`). |
| [`utils/`](utils/) | Normalisasi pertanyaan, pencocokan nama gunung, dan pengolahan lokasi. |
| [`tests/`](tests/) | Skenario regresi chatbot, bahasa, API, gangguan provider, laporan warga, keamanan (`test_security.py`), serta RAG & admin WhatsApp (`test_rag_and_wa_admin.py`). |

Saat startup, backend membuat tabel yang belum ada, menyiapkan akun admin awal jika dikonfigurasi, menjalankan worker antrean RAG asinkron (`rag_worker_runner`), dan mencoba memulihkan atau memperoleh token MAGMA. Monitor peringatan berjalan jika diaktifkan. Perubahan struktur tabel yang sudah ada memerlukan langkah migrasi tersendiri.

### Skema Database dan Relasi (ERD Ringkas)

Data utama di PostgreSQL mencakup tabel inti dan 7 tabel baru RAG & Admin WhatsApp:
- **Inti Kebencanaan & Chat:** `admin_users`, `whatsapp_sessions`, `chat_messages`, `user_locations`, `disaster_events`, `alert_deliveries`, `citizen_reports`, `citizen_report_drafts`, `magma_api_tokens`, `ai_provider_configs`, `ai_usage_logs`.
- **Knowledge Base (RAG):**
  - `rag_documents` (PK `id`, unik parsial `content_hash` untuk dokumen aktif/selesai, FK opsional `uploaded_by_admin_id -> admin_users.id`, metadata halaman/kata/karakter/chunk/embedding/status).
  - `rag_chunks` (PK `id`, FK `document_id -> rag_documents.id ON DELETE CASCADE`, menyimpan `page_number`, `content`, `bboxes_json`, `embedding_json`, `embedding_dim`, `storage_status`).
  - `rag_jobs` (PK `id`, unik `idempotency_key`, FK `document_id -> rag_documents.id ON DELETE CASCADE`, status antrean asinkron, retry, dan callback notifikasi WhatsApp).
- **Autentikasi Admin WhatsApp & Audit:**
  - `whatsapp_admin_pending_logins` (state isolasi input email setelah `/login`, terpisah dari riwayat chat publik).
  - `whatsapp_admin_auth_tokens` (tautan verifikasi sekali pakai berbasis `token_hash` SHA-256, `expires_at`, `used_at`, FK `admin_user_id -> admin_users.id`).
  - `whatsapp_admin_sessions` (sesi admin WA terverifikasi per nomor telepon, FK `admin_user_id -> admin_users.id`, `expires_at`, `revoked_at`).
  - `admin_audit_logs` (jejak audit login/logout WA, unggah/proses ulang/toggle/hapus dokumen, dan penolakan akses).

## Konfigurasi utama

Mulai dari [`.env.example`](.env.example), lalu isi kredensial di `backend/.env`. Gunakan pengaturan Compose di `.env` root untuk nama instance dan kunci Evolution ketika berjalan di Docker.

| Bagian | Variabel | Fungsi |
| :-- | :-- | :-- |
| Database | `DATABASE_URL`, `SYNC_DATABASE_URL` | Koneksi SQLAlchemy asinkron dan sinkron. Compose mengisi keduanya sesuai jaringan internal. |
| MAGMA | `BASE_URL`, `APP_ID`, `SECRET_KEY`, `MAGMA_CREDENTIAL_EXPIRES_AT` | Alamat API, kredensial, dan masa berlaku akses. `MAGMA_API_TOKEN` dapat memuat token awal bila tersedia. |
| Login MAGMA | `MAGMA_LOGIN_COOLDOWN_SECONDS` | Jeda minimum antarpercobaan login. Nilai bawaan adalah 3.600 detik. |
| AI | `LLM_PROVIDER`, `LLM_FALLBACK_ORDER`, `GROQ_API_KEY`, `GEMINI_API_KEY`, `OPENROUTER_API_KEY` | Memilih provider utama, urutan cadangan, dan kredensial provider. |
| Batas waktu | `LLM_TOTAL_TIMEOUT_SECONDS`, `CHAT_QUERY_TIMEOUT_SECONDS` | Mengendalikan anggaran percobaan model dan waktu pencarian jawaban. |
| WhatsApp dan suara | `EVOLUTION_API_URL`, `EVOLUTION_API_KEY`, `EVOLUTION_INSTANCE`, `WEBHOOK_CALLBACK_URL`, `AUTO_VOICE_REPLY_ON_AUDIO` | Menghubungkan gateway, menetapkan alamat callback, dan mengatur balasan otomatis untuk pesan suara. |
| Peringatan | `ALERT_MONITOR_ENABLED`, `ALERT_POLL_INTERVAL_SECONDS` | Mengaktifkan monitor dan menentukan jeda pemeriksaan MAGMA. |
| Admin | `MS_KEY`, `JWT_SECRET_KEY`, `DEFAULT_ADMIN_EMAIL`, `DEFAULT_ADMIN_PASSWORD` | Mengamankan akses API dan menyiapkan akun admin awal bila email belum terdaftar. |
| Knowledge Base (RAG) | `RAG_STORAGE_DIR`, `MAX_DOCUMENT_UPLOAD_BYTES`, `RAG_CHUNK_SIZE_CHARS`, `RAG_CHUNK_OVERLAP_CHARS`, `RAG_TOP_K`, `RAG_MIN_SCORE`, `RAG_EMBEDDING_PROVIDER`, `RAG_EMBEDDING_MODEL`, `RAG_JOB_TIMEOUT_SECONDS` | Mengatur direktori penyimpanan dokumen, batas ukuran (10 MB), ukuran chunk, ambang retrieval, model embedding, dan batas waktu job asinkron. |
| Admin WhatsApp | `PUBLIC_DASHBOARD_URL`, `WHATSAPP_AUTH_LINK_TTL_MINUTES`, `WHATSAPP_ADMIN_SESSION_MINUTES` | Menetapkan alamat HTTPS halaman `/wa-verify` untuk tautan sekali pakai, masa berlaku tautan (10 menit), dan durasi sesi admin WA (8 jam). |

## Endpoint utama

Buka [Swagger UI](http://localhost:8005/docs) saat backend lokal berjalan. Gunakan token JWT admin atau `MS_KEY` sebagai Bearer token untuk endpoint analisis dan endpoint admin. Pendaftaran akun melalui `POST /api/v1/auth/register` memerlukan JWT admin aktif.

| Method dan path | Kegunaan |
| :-- | :-- |
| `GET /health` | Memeriksa kesiapan aplikasi serta status autentikasi MAGMA dan konfigurasi AI. |
| `POST /api/v1/auth/login` | Menukar email dan kata sandi admin dengan token akses. |
| `GET /api/v1/auth/me` | Memeriksa identitas dan akses pada sesi aktif. |
| `POST /api/v1/webhook/evolution` | Menerima event pesan dari Evolution API. |
| `POST /api/v1/whatsapp/analyze` | Memproses pertanyaan, audio, atau lokasi untuk uji integrasi. |
| `GET /api/v1/admin/overview` dan `GET /api/v1/admin/disasters/summary` | Menyediakan ringkasan operasional dan data bencana untuk dashboard. |
| `GET /api/v1/admin/subscribers` | Menyediakan data pendaftaran lokasi. |
| `GET /api/v1/admin/alerts` dan `POST /api/v1/admin/alerts/trigger` | Membaca riwayat dan membuat peringatan manual atau simulasi. |
| `GET /api/v1/admin/whatsapp/status` dan `POST /api/v1/admin/whatsapp/configure-webhook` | Memeriksa instance dan mengatur callback Evolution API. |
| `GET /api/v1/admin/magma/status` | Memeriksa status token dan jeda login MAGMA. |
| `GET /api/v1/admin/ai/providers` dan `PUT /api/v1/admin/ai/providers/{provider}` | Membaca informasi provider dan memperbarui konfigurasinya. |
| `GET /api/v1/admin/reports` dan `PUT /api/v1/admin/reports/{report_id}` | Membaca laporan warga dan memperbarui penanganan laporan. |
| `GET /api/v1/auth/whatsapp-verify` dan `POST /api/v1/auth/whatsapp-verify` | Memeriksa dan menyelesaikan verifikasi kata sandi admin dari tautan sekali pakai `/login` WhatsApp. |
| `GET /api/v1/admin/documents` dan `POST /api/v1/admin/documents/upload` | Melihat daftar + ringkasan dokumen Knowledge Base serta mengunggah dan memvalidasi dokumen baru. |
| `GET /api/v1/admin/documents/{doc_id}` dan `GET /api/v1/admin/documents/{doc_id}/file` | Mengambil detail dokumen (teks terekstrak, chunk, koordinat garis merah) dan berkas asli untuk pratinjau PDF. |
| `POST /api/v1/admin/documents/{doc_id}/reprocess`, `PUT .../status`, `DELETE ...` | Memproses ulang dokumen, mengaktifkan/menonaktifkan sumber RAG, atau menghapus dokumen beserta seluruh chunk & embedding secara kaskade. |
| `GET /api/v1/admin/audit-logs` | Membaca riwayat jejak audit aktivitas admin (Web dan WhatsApp). |

Untuk simulasi peringatan, pakai `"dry_run": true` jika tujuanmu memeriksa pencocokan penerima tanpa mengirim WhatsApp. Mode ini masih membuat catatan peringatan, pengiriman, dan riwayat pada database. Gunakan data uji. Flag `"is_simulation": true` sendiri hanya memberi label simulasi.

## Pengujian backend

Buka [Swagger UI](http://localhost:8005/docs) dan [klik **Authorize** terlebih dahulu](../docs/CARA_MENJALANKAN.md#coba-chatbot-tanpa-mengirim-whatsapp). Masukkan nilai `MS_KEY` dari `backend/.env` ke kolom **Value** tanpa awalan `Bearer`. Klik **Authorize**, pastikan muncul **Authorized**, lalu klik **Close**. Buka `POST /api/v1/whatsapp/analyze`, klik **Try it out**, lalu isi **Request body** dengan JSON berikut.

```json
{
  "phone_number": "6280000000000",
  "user_input": "Kumaha aktivitas Gunung Ibu?",
  "deliver_via_whatsapp": false
}
```

Klik **Execute**. Pada **Server response**, periksa `output`, `intent`, dan `language`. Jika MAGMA tersedia, cocokkan nama gunung, tanggal laporan, dan sumber dengan data resmi saat tes. Untuk memeriksa konteks, lanjutkan dengan `Gunung Ibu` dan gunakan nomor uji yang sama. Mode ini tetap membuat sesi serta riwayat uji.

Dari root repo, jalankan suite otomatis dalam container setelah image backend dibangun.

```sh
docker compose run --rm --no-deps lava-backend python -m pytest -q tests
```

Konfigurasi pytest memakai SQLite dan mematikan monitor peringatan. Untuk uji manual tambahan, ikuti [dokumen testing](https://docs.google.com/document/d/1On3wR1jUIth_H9IV6uPTzRUGbB7eFFvZr83_X9mHbk0/edit?pli=1&tab=t.0).

## Memeriksa gangguan

- **API belum merespons.** Jalankan `docker compose ps` dan `docker compose logs -f lava-backend` dari root repo. Periksa koneksi database dan log startup.
- **MAGMA tidak mengembalikan data.** Periksa `magma_auth` pada health check. Cek kredensial, masa berlaku, konektivitas, dan jeda login sebelum mencoba ulang.
- **Pesan WhatsApp tidak sampai.** Periksa status instance dan alamat webhook. Coba endpoint analisis dengan pengiriman dimatikan untuk membedakan gangguan pemrosesan dari gangguan gateway.
- **Terjemahan atau audio tidak tersedia.** Periksa provider aktif dan log backend. Transkripsi membutuhkan akses Groq. Pembuatan audio membutuhkan koneksi ke layanan Edge TTS.
