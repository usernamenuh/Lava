# Panduan API Key Groq untuk LAVA

Kami menyarankan Groq sebagai provider AI pertama saat menyiapkan LAVA. Satu API key bisa dipakai backend untuk menjawab chat dan mentranskripsikan pesan suara masuk. Untuk balasan suara keluar, LAVA memakai Edge TTS. Jika instalasi belum berjalan, ikuti [panduan menjalankan LAVA](CARA_MENJALANKAN.md).

## 1. Buat API key di GroqCloud

1. Buka [halaman API Keys GroqCloud](https://console.groq.com/keys) dan masuk ke akun.
2. Pilih project yang akan digunakan oleh LAVA. Klik **Create API Key**. Jika tombol tidak tersedia, periksa peran akun pada project.
3. Beri nama yang mudah dikenali, misalnya `lava-dev`, lalu salin key ke penyimpanan rahasia yang aman.

Simpan nilai key di `backend/.env` atau masukkan melalui dashboard admin. Hindari menaruhnya di `frontend/.env`, Git, atau tangkapan layar. Rujukan resmi ada di [Groq Quickstart](https://console.groq.com/docs/quickstart).

## 2. Pilih model

| Kebutuhan | ID model | Pengaturan LAVA |
| :-- | :-- | :-- |
| Chat dan pemrosesan bahasa | `qwen/qwen3.8-27b` | Nilai bawaan `GROQ_MODEL`. Katalog Groq menandainya sebagai model preview. |
| Cadangan chat | `openai/gpt-oss-120b` | Nilai bawaan `GROQ_FALLBACK_MODEL`. Model ini juga bisa dipilih sebagai model utama jika membutuhkan model kategori produksi. |
| Transkripsi pesan suara | `whisper-large-v3` | Nilai bawaan `GROQ_WHISPER_MODEL`. Model menerima rekaman dan menghasilkan teks. |

Periksa akses model untuk project Groq yang dipakai. Lihat [katalog model Groq](https://console.groq.com/docs/models) dan [dokumentasi transkripsi](https://console.groq.com/docs/speech-to-text).

## 3A. Pasang lewat backend/.env

Cara ini bisa dipakai sebelum dashboard admin tersedia. Jika file belum dibuat, salin template dari root repo.

```sh
test -f backend/.env || cp backend/.env.example backend/.env
```

Buka `backend/.env` dan ubah baris yang sudah ada. Ganti `ISI_DENGAN_API_KEY_GROQ` dengan key dari GroqCloud.

```dotenv
LLM_PROVIDER=groq
LLM_FALLBACK_ORDER=groq,gemini,openrouter
GROQ_API_KEY=ISI_DENGAN_API_KEY_GROQ
GROQ_MODEL=qwen/qwen3.8-27b
GROQ_FALLBACK_MODEL=openai/gpt-oss-120b
GROQ_WHISPER_MODEL=whisper-large-v3
AUTO_VOICE_REPLY_ON_AUDIO=true
```

Untuk memuat perubahan environment di Docker, jalankan perintah berikut dari root repo. Perintah ini mengganti container backend dan memakai kembali database yang sama.

```sh
docker compose up -d --no-deps --force-recreate lava-backend
curl -fsS http://localhost:8005/health
```

Cek bahwa `llm.providers.groq.configured` bernilai `true` dan lihat `llm.primary_provider`. Health check menampilkan konfigurasi efektif. Untuk memeriksa akses model dengan key tersebut, gunakan **Uji koneksi** di dashboard.

## 3B. Pasang lewat dashboard admin

Cara ini dipakai jika backend dan dashboard sudah berjalan.

1. Masuk sebagai admin ke [Performa AI](http://127.0.0.1:5175/ai-monitoring). Sesuaikan port jika `LAVA_FRONTEND_PORT` diubah.
2. Pada kartu **Groq**, klik **Tambah Key** atau **Atur / Ganti Key**.
3. Tempel key di **API key / token baru**. Isi **Model aktif** dengan `qwen/qwen3.8-27b` dan **Model cadangan Groq** dengan `openai/gpt-oss-120b`, atau gunakan model chat yang tersedia untuk project.
4. Centang **Jadikan provider utama untuk jawaban LAVA** dan **Aktifkan provider ini dalam rantai fallback**. Biarkan validasi koneksi aktif, lalu klik **Simpan konfigurasi**.
5. Periksa bahwa kartu menampilkan sumber key **DB** dan model yang dipilih. Klik **Uji koneksi** untuk memeriksa akses model aktif. Perubahan lewat dashboard berlaku tanpa menjalankan ulang backend.

Dashboard menyimpan key di database backend dalam bentuk terenkripsi dan menampilkan versi tersamarkan. Key yang tersimpan di database didahulukan untuk chat dan transkripsi. **Kembali ke .env** menghapus key database agar backend memakai `GROQ_API_KEY` dari file. Pilihan model, status provider, dan pilihan provider utama yang tersimpan dapat tetap berlaku. Jika ingin mengganti model Whisper, ubah `GROQ_WHISPER_MODEL` di `backend/.env`, lalu buat ulang container backend.

## 4. Uji chat dan pesan suara

1. Setelah WhatsApp tertaut, kirim `Kumaha aktivitas Gunung Ibu?` dari akun uji. Periksa balasan dan entri **Chat LLM** di halaman Performa AI. Pertanyaan yang dijawab langsung dari data MAGMA bisa selesai tanpa panggilan model. Untuk menguji key secara langsung, pakai **Uji koneksi**.
2. Aktifkan balasan suara dengan `/voice`, lalu kirim pesan suara pendek dari akun uji. Periksa entri **Transkripsi Voice Note** dan balasan yang diterima. Ini menguji Whisper untuk audio masuk dan Edge TTS untuk audio keluar.

Jika validasi melaporkan **401** atau **403**, periksa key, akses model, dan izin project. Jika model tidak ditemukan, periksa ID dan aksesnya di katalog Groq. Jika muncul **429**, cek kuota dan batas permintaan pada [GroqCloud](https://console.groq.com/docs/rate-limits). Bila transkripsi berhasil tetapi balasan suara gagal, cek mode suara, koneksi Edge TTS, dan log pengiriman Evolution API.
