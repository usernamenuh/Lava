# Cara Menjalankan LAVA

Jalankan backend, dashboard, database, dan Evolution API di komputer lokal dengan Docker Compose. Untuk melihat alur sistem dan fungsi tiap layanan, kembali ke [README](../README.md).

## 1. Siapkan kebutuhan

- Pasang Docker dengan Compose v2.24 atau lebih baru. Cek dengan `docker compose version`. Versi ini mendukung [file konfigurasi opsional di Compose](https://docs.docker.com/reference/compose-file/services/#required).
- Siapkan `APP_ID` dan `SECRET_KEY` yang masih berlaku untuk MAGMA Stakeholder API.
- Kami menyarankan API key Groq untuk jawaban berbasis AI dan transkripsi pesan suara masuk. Ikuti [panduan API key Groq](PANDUAN_GROQ.md) untuk memasangnya. Gemini dan OpenRouter juga tersedia sebagai pilihan provider chat.
- Gunakan akun WhatsApp uji untuk menautkan Evolution API. Dashboard dan endpoint analisis juga bisa dicoba sebelum akun ditautkan.

## 2. Atur konfigurasi

Jalankan dari direktori utama repo. Dua perintah berikut mempertahankan file konfigurasi yang sudah ada.

```sh
test -f .env || cp .env.example .env
test -f backend/.env || cp backend/.env.example backend/.env
```

Isi pengaturan berikut sesuai lokasi file.

- **`.env` di root repo** mengatur Docker Compose. Atur `EVOLUTION_API_KEY` dan `EVOLUTION_INSTANCE`. Nama instance bawaan adalah `lava-assistant`. Sesuaikan sandi database sebelum inisialisasi pertama. Ubah `LAVA_FRONTEND_PORT` jika port dashboard bentrok.
- **`backend/.env`** mengatur akses MAGMA, AI, RAG, dan admin. Isi `BASE_URL` (bawaan `https://vsi.esdm.go.id/data`), `APP_ID`, dan `SECRET_KEY`. Atur `MAGMA_CREDENTIAL_EXPIRES_AT` sesuai masa berlaku kredensial yang diberikan. Pilih `LLM_PROVIDER` dan isi API key yang sesuai. Tetapkan `MS_KEY`, `JWT_SECRET_KEY`, `DEFAULT_ADMIN_EMAIL`, dan `DEFAULT_ADMIN_PASSWORD` dengan nilai sendiri. Atur `PUBLIC_DASHBOARD_URL` ke alamat HTTPS dashboard (misalnya `https://lava.domain-demo.id` saat demo daring) agar tautan verifikasi `/login` WhatsApp mengarah ke alamat publik yang benar.

Docker Compose mengisi URL database, URL Evolution, nama instance, dan alamat webhook di dalam container. Simpan kredensial di file lokal. Akun admin awal dibuat saat backend berjalan jika email tersebut belum terdaftar. Perubahan kata sandi di file konfigurasi tidak mengubah kata sandi akun yang sudah tersimpan.

## 3. Bangun image dan mulai layanan

```sh
docker compose config -q
docker compose build
docker compose up -d
docker compose ps
curl -fsS http://localhost:8005/health
```

Jika health check belum merespons, tunggu backend selesai memulai lalu ulangi perintah `curl`. Respons yang diharapkan memuat `"status": "ok"`. Status autentikasi MAGMA dan konfigurasi AI tersedia pada field `magma_auth` dan `llm`.

- Buka [dashboard LAVA](http://127.0.0.1:5175) dan masuk dengan akun admin yang disiapkan.
- Buka [Swagger UI](http://localhost:8005/docs) untuk mencoba endpoint backend.
- Buka [Evolution API Manager](http://localhost:8085/manager) untuk menautkan WhatsApp.
- PostgreSQL LAVA tersedia di `127.0.0.1:5435` jika perlu diakses dari host.

## 4. Tautkan WhatsApp

1. Masuk ke Evolution API Manager memakai `EVOLUTION_API_KEY` dari `.env` di root repo.
2. Buat instance dengan nama yang sama persis dengan `EVOLUTION_INSTANCE`, lalu pindai QR melalui menu **Perangkat tertaut** di WhatsApp.
3. Buka [Swagger UI](http://localhost:8005/docs) dan [klik **Authorize** terlebih dahulu](#coba-chatbot-tanpa-mengirim-whatsapp) untuk memasukkan `MS_KEY`.
4. Buka `POST /api/v1/admin/whatsapp/configure-webhook`, klik **Try it out**, masukkan body `{}`, lalu klik **Execute**. Periksa bahwa hasil memuat `"ok": true` dan URL `http://lava-backend:8000/api/v1/webhook/evolution`.
5. Dari akun WhatsApp uji lain, kirim `/help` ke nomor yang ditautkan. Setelah balasan masuk, kirim `/bahasa auto`, lalu coba `Kumaha aktivitas gunung ibu?`.

## Pengujian

### Coba chatbot tanpa mengirim WhatsApp

1. Buka [Swagger UI](http://localhost:8005/docs), lalu klik **Authorize** di kanan atas.
2. Pada bagian **HTTPBearer**, tempel nilai setelah `MS_KEY=` dari `backend/.env` ke kolom **Value**. Masukkan nilainya saja. Swagger menambahkan awalan `Bearer` saat mengirim permintaan.
3. Klik **Authorize** di dalam dialog. Setelah muncul **Authorized**, klik **Close**.
4. Buka **WhatsApp Test & Analyze** → `POST /api/v1/whatsapp/analyze`. Klik **Try it out** dan ganti isi **Request body** dengan JSON berikut.

```json
{
  "phone_number": "6280000000000",
  "user_input": "Kumaha aktivitas gunung ibu?",
  "deliver_via_whatsapp": false
}
```

Klik **Execute**, lalu lihat **Server response**. Jika kodenya **200**, baca `output`, `intent`, dan `language`. Jika MAGMA bisa diakses, jawaban harus merujuk ke Gunung Ibu dan menyebut sumbernya. Jika data gagal diambil, jawaban harus menyatakan keterbatasan itu. Jika kodenya **401**, buka **Authorize**, klik **Logout**, lalu masukkan kembali nilai `MS_KEY` yang dipakai backend.

`deliver_via_whatsapp: false` membuat balasan hanya muncul di Swagger. Endpoint tetap menyimpan sesi dan riwayat uji. Pakai nomor uji yang sama untuk mengecek konteks lanjutan.

### Tes otomatis

Jalankan tes backend dari root repo. Container tes memakai SQLite sesuai pengaturan tes.

```sh
docker compose run --rm --no-deps lava-backend python -m pytest -q
```

Untuk menjalankan pemeriksaan frontend di luar Docker, gunakan Node.js 22.12 atau lebih baru.

```sh
cd frontend
npm ci
npm run lint
npm test
npm run build
```

Untuk uji manual lebih lanjut, gunakan [dokumen testing](https://docs.google.com/document/d/1On3wR1jUIth_H9IV6uPTzRUGbB7eFFvZr83_X9mHbk0/edit?pli=1&tab=t.0). Bandingkan status, waktu laporan, dan rekomendasi dengan data resmi pada saat tes dijalankan.

## Perintah WhatsApp

- `/help` menampilkan panduan penggunaan.
- `/doc` menampilkan daftar dokumen Knowledge Base yang aktif; `/doc <pertanyaan>` (atau `/dokumen <pertanyaan>`) menanyakan isi dokumen Knowledge Base dengan sitasi halaman, sementara chat biasa tanpa `/doc` fokus 100% pada MAGMA Indonesia API.
- `/bahasa` menampilkan pilihan bahasa. Coba `/bahasa sunda`, `/bahasa indonesia`, atau `/bahasa auto`.
- `/voice` mengaktifkan balasan suara. `/text` mematikannya untuk pertanyaan teks. Pesan suara yang masuk masih dapat mendapat balasan suara jika opsi aksesibilitas otomatis aktif.
- **Bagikan lokasi**, lalu balas `SETUJU` untuk mendaftarkan lokasi ke layanan peringatan, atau `TIDAK` untuk menolak pendaftaran.
- `/lokasi` memeriksa status pendaftaran. `/ubah-lokasi` menampilkan cara memperbaruinya.
- `/henti-peringatan` menonaktifkan peringatan. `/hapus-lokasi` menghapus pendaftaran lokasi dan persetujuan terkait.
- `/laporan` memulai laporan warga. `/laporan status` memeriksa progres dan `/batal` membatalkan draf yang sedang diisi.

## Panduan Admin: Knowledge Base (RAG) & Admin WhatsApp

### Mengelola Knowledge Base di Dashboard Web (`/knowledge-base`)

1. Masuk ke dashboard admin, lalu buka menu **Knowledge Base**.
2. Unggah dokumen panduan resmi berformat `.pdf` (digital dengan lapisan teks), `.docx`, `.txt`, atau `.md` dengan ukuran maksimal **10 MB**. Dokumen kosong, PDF hasil scan tanpa teks, dokumen berisi gambar saja, rusak, terenkripsi, atau duplikat akan ditolak dengan pesan spesifik.
3. Klik baris dokumen untuk membuka panel detail:
   - Tab **Preview & Garis Merah** menampilkan dokumen asli dengan **kotak bergaris merah** tepat pada posisi teks yang berhasil disimpan ke database Knowledge Base (area gambar tidak diberi garis merah). Gunakan kontrol zoom dan pindah halaman, lalu klik kotak merah mana pun untuk melihat nomor halaman, ID chunk, isi teks, jumlah karakter, dan status penyimpanannya.
   - Tab **Ekstraksi Teks** menampilkan teks hasil ekstraksi penuh per halaman.
   - Tab **Detail Chunk** menampilkan seluruh chunk, jumlah kata/karakter, dan status embedding.
4. Gunakan tombol **Proses Ulang**, **Aktifkan/Nonaktifkan**, atau **Hapus Permanen** (menghapus dokumen, chunk, embedding, dan berkas fisik secara bersamaan).

### Autentikasi & Unggah Dokumen Admin via WhatsApp

1. Kirim `/login` ke nomor WhatsApp LAVA.
2. Masukkan email admin terdaftar saat diminta chatbot.
3. LAVA mengirim **tautan verifikasi sekali pakai** (`/wa-verify?token=...`, berlaku 10 menit). Buka tautan tersebut di browser dan masukkan kata sandi akun admin. **Kata sandi tidak pernah dikirim lewat percakapan WhatsApp.**
4. Setelah verifikasi berhasil, sesi admin aktif terhubung ke nomor WhatsApp Anda. Perintah admin yang tersedia:
   - `/upload` — menampilkan panduan unggah dokumen dan ketentuan validasi.
   - **Kirim file dokumen langsung di chat** — diproses asinkron melalui pipeline RAG yang sama; LAVA mengirim notifikasi *Dokumen Diterima* dan laporan statistik aktual setelah selesai (*Dokumen Berhasil Diproses* atau alasan kegagalan), lalu dokumen langsung tampil di dashboard admin.
   - `/documents` — menampilkan daftar dokumen Knowledge Base terbaru beserta statusnya.
   - `/status` — menampilkan status pemrosesan dokumen terkini.
   - `/cancel` — membatalkan proses interaktif yang sedang berjalan.
   - `/logout` — mengakhiri sesi admin WhatsApp.
   - `/help` — menampilkan daftar perintah sesuai hak akses (menambahkan bagian perintah admin jika sesi aktif).

## Jika layanan belum berjalan

- **Build lama tanpa keluaran.** Jalankan `docker compose build` secara terpisah. Periksa apakah proses tertahan saat mengunduh image, memasang paket Python, atau memasang paket Node.js.
- **Dashboard gagal terbuka.** Jalankan `docker compose ps` dan `docker compose logs -f lava-backend lava-frontend`. Jika port dashboard dipakai aplikasi lain, ubah `LAVA_FRONTEND_PORT` di `.env`, lalu jalankan kembali `docker compose up -d`.
- **WhatsApp tidak membalas.** Periksa koneksi instance lewat `GET /api/v1/admin/whatsapp/status`. Jika instance sudah tersambung, periksa hasil konfigurasi webhook dan log `lava-backend` serta `lava-evolution-api`.
- **Data resmi tidak tampil.** Cek `magma_auth` pada `/health` dan log backend. Periksa kredensial, masa berlaku, dan konektivitas MAGMA. Login MAGMA memiliki periode tunggu yang perlu dihormati sebelum mencoba lagi.
- **Model yang dipakai berbeda dari konfigurasi file.** Periksa pengaturan provider di halaman Performa AI. Konfigurasi provider yang disimpan admin dapat menimpa nilai dari `backend/.env`.

Hentikan layanan dengan `docker compose stop`. Mulai kembali dengan `docker compose up -d`.
