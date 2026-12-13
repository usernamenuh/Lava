# Deploy LAVA ke Railway

Jalankan enam service dalam satu project dan environment Railway. Hubungkan layanan lewat private networking dan publikasikan dashboard serta Evolution Manager melalui HTTPS.

Deployment LAVA tersedia di [dashboard HTTPS](https://lava-frontend-production.up.railway.app). Pengelola dapat membuka [project Railway](https://railway.com/project/322d3897-0a72-4c32-a749-8dd592095944) dan [Evolution Manager](https://lava-evolution-api-production.up.railway.app/manager). Akun admin awal mengikuti konfigurasi yang dipasang saat deployment. API key Evolution tersimpan pada Railway Variables service gateway.

Susunan ini memakai lima volume permanen. Saat panduan disusun, Railway membatasi Trial hingga tiga volume dan Hobby hingga sepuluh volume per project. Pilih paket yang mendukung kebutuhan tersebut sebelum membuat layanan. Harga minimum Hobby US$5 per bulan mencakup kredit pemakaian senilai US$5. Tagihan mengikuti total penggunaan CPU, RAM, penyimpanan, dan jaringan. [Batas volume](https://docs.railway.com/volumes/reference) dan [harga Railway](https://railway.com/pricing).

## Service dan penyimpanan

| Nama service | Sumber | Port aplikasi | Volume permanen |
| :-- | :-- | :-- | :-- |
| `lava-db` | `postgres:15` | `5432` | `/var/lib/postgresql/data` |
| `lava-evolution-db` | `postgres:15` | `5432` | `/var/lib/postgresql/data` |
| `lava-evolution-redis` | `redis:7-alpine` | `6379` | `/data` |
| `lava-evolution-api` | `evoapicloud/evolution-api:v2.3.7` | `8080` | `/evolution/instances` |
| `lava-backend` | Folder `backend`, Dockerfile | `8000` | `/app/storage/rag_documents` |
| `lava-frontend` | Folder `frontend`, Dockerfile | `8080` | Tidak diperlukan |

Gunakan satu replica untuk backend dan Evolution. Pada pengaturan deployment, matikan Serverless untuk service yang harus terus aktif. Pilih region yang sama untuk semua service.

## Database dan Redis

Pada masing-masing PostgreSQL, tetapkan `POSTGRES_USER`, `POSTGRES_PASSWORD`, dan `POSTGRES_DB` melalui Railway Variables. Gunakan kata sandi acak yang berbeda untuk kedua database. Pilih `PGDATA=/var/lib/postgresql/data/pgdata` dan simpan di volume yang tertera pada tabel.

Untuk Redis, pakai start command `redis-server --appendonly yes`. Database dan Redis dapat diakses service lain melalui private networking.

## Evolution API

Salin pengaturan nonrahasia dari service Evolution pada `docker-compose.yml` melalui Railway Variables, lalu sesuaikan nilai berikut.

| Variabel | Nilai atau sumber |
| :-- | :-- |
| `SERVER_PORT` | `8080` |
| `SERVER_URL` | Domain HTTPS Evolution dari menu Networking |
| `DATABASE_PROVIDER` | `postgresql` |
| `DATABASE_CONNECTION_URI` | URL PostgreSQL Evolution dengan host `lava-evolution-db.railway.internal` dan port `5432` |
| `AUTHENTICATION_API_KEY` | Kunci acak yang sama dengan `EVOLUTION_API_KEY` pada backend |
| `AUTHENTICATION_EXPOSE_IN_FETCH_INSTANCES` | `false` |
| `CACHE_REDIS_ENABLED` | `false`, mengikuti konfigurasi proyek |
| `CACHE_REDIS_URI` | `redis://lava-evolution-redis.railway.internal:6379` |
| `CACHE_LOCAL_ENABLED` | `true` |
| `CORS_ORIGIN` | `*`, mengikuti konfigurasi lokal Evolution proyek |

Evolution versi ini memeriksa Origin pada seluruh permintaan, termasuk akses halaman Manager dan permintaan backend. Konfigurasi CORS di atas menerima origin web mana pun. Endpoint API tetap memeriksa API key. Pastikan pemilik deployment menyetujui pengaturan tersebut sebelum memublikasikan service.

Tambahkan domain Railway dengan target port `8080`. Buka `/manager` dengan API key yang disimpan di Variables untuk membuat instance dan memindai QR.

## Backend

Gunakan root directory `/backend` untuk deployment dari GitHub. Untuk upload kode lokal melalui CLI, gunakan `railway up backend --path-as-root --service lava-backend` dari root repo.

Atur start command agar backend menerima koneksi jaringan privat IPv4 dan IPv6.

```sh
uvicorn main:app --host :: --port 8000
```

Atur healthcheck `/health` dan variabel berikut melalui Railway Variables.

| Variabel | Nilai atau sumber |
| :-- | :-- |
| `APP_ENV` | `production` |
| `DATABASE_URL` | URL `postgresql+asyncpg://` untuk database LAVA melalui `lava-db.railway.internal:5432` |
| `SYNC_DATABASE_URL` | URL `postgresql+psycopg2://` untuk database LAVA yang sama |
| `EVOLUTION_API_URL` | `http://lava-evolution-api.railway.internal:8080` |
| `EVOLUTION_API_KEY` | Kunci autentikasi Evolution |
| `EVOLUTION_INSTANCE` | Nama instance yang dibuat di Manager, misalnya `lava-assistant` |
| `WEBHOOK_CALLBACK_URL` | `http://lava-backend.railway.internal:8000/api/v1/webhook/evolution` |
| `WEBHOOK_SECRET` | Rahasia acak minimal 32 karakter |
| `RAG_STORAGE_DIR` | `/app/storage/rag_documents` |
| `PUBLIC_DASHBOARD_URL` | Domain HTTPS frontend |
| `CORS_ALLOW_ORIGINS` | Domain HTTPS frontend |
| `MS_KEY` dan `JWT_SECRET_KEY` | Rahasia acak permanen untuk deployment |
| `DEFAULT_ADMIN_EMAIL` dan `DEFAULT_ADMIN_PASSWORD` | Akun admin awal yang ditentukan pemilik proyek |
| `GROQ_API_KEY` dan pilihan model | Ikuti [panduan Groq](PANDUAN_GROQ.md) |
| Konfigurasi MAGMA | Kredensial dan masa berlaku yang diberikan pemilik akses |

Saat memindahkan akses MAGMA dari server lokal, bawa token aktif beserta waktu percobaan login terakhir dari tabel `magma_api_tokens` sebelum backend cloud pertama kali berjalan. Cara ini menjaga jeda login satu jam. Pertahankan database dan volume sumber selama perpindahan.

Riwayat percakapan, laporan warga, konfigurasi AI tersimpan, dan dokumen pada komputer lokal memerlukan pemindahan data tersendiri. Pasangan database dan penyimpanan dokumen perlu dicadangkan bersama. Gunakan kembali kunci enkripsi yang sesuai jika memindahkan konfigurasi AI dari database lama.

## Frontend

Gunakan root directory `/frontend` untuk deployment dari GitHub. Untuk upload lokal, gunakan `railway up frontend --path-as-root --service lava-frontend`.

| Variabel | Nilai |
| :-- | :-- |
| `LAVA_BACKEND_HOST` | `lava-backend.railway.internal` |
| `LAVA_BACKEND_PORT` | `8000` |

Image frontend membaca resolver DNS dari sistem saat startup. Buat domain HTTPS Railway dengan target port `8080`. Masukkan domain tersebut ke `PUBLIC_DASHBOARD_URL` dan `CORS_ALLOW_ORIGINS` backend. Atur healthcheck frontend ke `/index.html`.

## Verifikasi deployment

1. Buka domain dashboard, masuk menggunakan akun admin awal, lalu periksa halaman Ringkasan.
2. Periksa `/health` melalui domain dashboard. Respons harus memuat status aplikasi dan status integrasi.
3. Di Evolution Manager, buat instance dengan nama yang sama dengan `EVOLUTION_INSTANCE`. Pindai QR dari nomor khusus bot hingga koneksi berstatus OPEN.
4. Jalankan `POST /api/v1/admin/whatsapp/configure-webhook` melalui API LAVA dengan Bearer token admin atau `MS_KEY`. Backend memasang callback dan header rahasia webhook pada Evolution.
5. Coba analisis pertanyaan dengan `deliver_via_whatsapp: false`, lalu periksa status, sumber MAGMA, dan tanggal jawabannya.
6. Dari nomor penguji lain, kirim `/help`, pertanyaan gunung api, dan pesan suara. Untuk dokumen, ikuti alur `/login` melalui tautan HTTPS, lalu uji `/doc` setelah dokumen terunggah.
7. Restart service Evolution dan periksa kembali status OPEN serta kirim-terima pesan. Restart backend dan pastikan dokumen serta token MAGMA tetap terbaca.

Ikuti pemakaian CPU, RAM, dan volume di Railway selama demo. Atur peringatan biaya sesuai anggaran. Pembatasan biaya yang menghentikan workload juga menghentikan layanan bot sampai pemilik akun mengaktifkannya kembali.

Rujukan platform tersedia pada [panduan Docker Compose](https://railway.com/guides/docker-compose), [private networking](https://docs.railway.com/networking/private-networking), dan [volume Railway](https://docs.railway.com/volumes/reference).
