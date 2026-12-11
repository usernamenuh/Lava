# Backend LAVA

Backend LAVA menerima pesan WhatsApp dari Evolution API, mengambil data kebencanaan dari MAGMA Indonesia, dan mengirim balasan berupa teks atau suara. FastAPI juga menyediakan API untuk dashboard admin, pendaftaran lokasi, peringatan otomatis, laporan warga, dan pemantauan penggunaan AI.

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
| [`services/`](services/) | Logika chatbot, MAGMA, AI, audio, laporan, dan peringatan. |
| [`utils/`](utils/) | Normalisasi pertanyaan, pencocokan nama gunung, dan pengolahan lokasi. |
| [`tests/`](tests/) | Skenario regresi chatbot, bahasa, API, gangguan provider, laporan warga, dan keamanan (`test_security.py`). |

Saat startup, backend membuat tabel yang belum ada, menyiapkan akun admin awal jika dikonfigurasi, dan mencoba memulihkan atau memperoleh token MAGMA. Monitor peringatan berjalan jika diaktifkan. Perubahan struktur tabel yang sudah ada memerlukan langkah migrasi tersendiri.

Data utama di PostgreSQL mencakup akun admin, sesi dan riwayat WhatsApp, lokasi terdaftar, laporan warga dan drafnya, kejadian dan pengiriman peringatan, token MAGMA, serta konfigurasi dan log penggunaan AI.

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
