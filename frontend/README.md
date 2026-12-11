# Dashboard Admin LAVA

Dashboard ini membantu admin memantau informasi kebencanaan dari MAGMA, mengelola pendaftaran lokasi, meninjau peringatan WhatsApp dan laporan warga, serta memeriksa pemakaian AI. Aplikasi membaca data dari backend FastAPI LAVA melalui API HTTP.

Jika baru menyiapkan proyek, mulai dari [panduan menjalankan LAVA](../docs/CARA_MENJALANKAN.md). Panduan tersebut mencakup Docker Compose, akun admin, konfigurasi backend, dan penautan WhatsApp. Gambaran seluruh sistem ada di [README utama](../README.md).

## Halaman dashboard

- **Ringkasan** (`/dashboard`) menampilkan status layanan, ringkasan bencana, dan statistik operasional LAVA.
- **Pemantauan** (`/monitoring`) menampilkan data gunung api, erupsi, gempa bumi, dan gerakan tanah yang diterima dari backend.
- **Lokasi** (`/locations`) menampilkan lokasi terdaftar, preferensi bahasa, status peringatan aktif atau nonaktif, dan peta. Admin dapat menghapus pendaftaran melalui halaman ini.
- **Notifikasi** (`/notifications`) menampilkan riwayat peringatan dan hasil pengiriman. Formulir simulasi mendukung pratinjau penerima dan mode `dry_run`. Untuk mencoba tanpa mengirim pesan, pilih `dry_run`. Label simulasi saja tidak menonaktifkan pengiriman.
- **Performa AI** (`/ai-monitoring`) menampilkan pemakaian dan latensi model. Admin juga dapat mengatur dan menguji konfigurasi penyedia AI.
- **Laporan** (`/reports`) dimulai dari laporan warga yang diterima backend. Admin dapat mencari laporan, membuka detail, memperbarui status, dan memilih apakah pelapor diberi kabar melalui WhatsApp.

Ketersediaan data mengikuti layanan sumber. Periksa waktu dan sumber pada laporan, terutama ketika backend sedang memakai cache atau belum berhasil memuat data resmi. Status pengiriman `sent` berarti gateway menerima permintaan kirim. Status itu tidak menyatakan pesan telah dibaca.

## Pengembangan frontend

Jalankan backend dan siapkan akun admin terlebih dahulu. Gunakan Node.js 22.12 atau lebih baru dan npm. Jika frontend Docker sudah memakai port `5175`, hentikan layanan `lava-frontend` dari root repo dengan `docker compose stop lava-frontend` sebelum menjalankan Vite pada port yang sama.

Dari root repo, jalankan:

```sh
cd frontend
npm ci
npm run dev
```

Buka [dashboard lokal](http://127.0.0.1:5175). Vite meneruskan permintaan `/api/v1` dan `/health` ke `http://127.0.0.1:8005`. Jika alamat backend berbeda, isi `LAVA_BACKEND_URL` di `frontend/.env` berdasarkan [contoh konfigurasi](.env.example), lalu mulai ulang Vite. Variabel itu dipakai oleh server pengembangan. Untuk mengubah port dashboard Docker, atur `LAVA_FRONTEND_PORT` di file `.env` pada root repo.

```dotenv
LAVA_BACKEND_URL=http://127.0.0.1:8005
```

## Alur frontend dan backend

1. React Router membuka halaman sesuai URL dan memeriksa sesi sebelum masuk ke area admin.
2. Form login memanggil `POST /api/v1/auth/login`. Frontend memvalidasi token dan peran akun melalui `GET /api/v1/auth/me`.
3. Klien Axios menyertakan token pada permintaan yang membutuhkan autentikasi. Zod memeriksa bentuk respons, lalu TanStack Query mengelola cache dan pengambilan ulang data.
4. Dashboard menyajikan respons backend melalui peta, tabel, grafik, atau rincian laporan. Ketika logout, frontend menghapus token dari penyimpanan lokal dan membersihkan cache sesi.

Token sesi tersimpan di `localStorage` dan divalidasi ulang saat halaman dibuka kembali. Rahasia layanan seperti `MS_KEY`, `JWT_SECRET_KEY`, dan API key penyedia berada di konfigurasi backend. Daftar endpoint lengkap tersedia di [Swagger UI backend](http://localhost:8005/docs) saat layanan berjalan.

Endpoint yang sering dipakai saat pengembangan:

- `GET /health` memeriksa apakah backend merespons.
- `GET /api/v1/admin/overview` dan `GET /api/v1/admin/disasters/summary` memasok ringkasan dan data pemantauan.
- `GET /api/v1/admin/subscribers` memasok pendaftaran lokasi.
- `GET /api/v1/admin/alerts` dan `GET /api/v1/admin/whatsapp/status` memasok riwayat peringatan dan status gateway.
- `GET /api/v1/admin/ai/providers` serta `GET /api/v1/admin/reports` memasok data penyedia AI dan laporan warga.

## Provider AI yang disarankan

Kami menyarankan **Groq** untuk chat dan transkripsi pesan suara masuk. Atur provider ini melalui halaman **Performa AI**. [Ikuti panduan API key Groq](../docs/PANDUAN_GROQ.md) untuk mendapatkan key dan memasangnya lewat `.env` atau dashboard admin.

## Teknologi dan kegunaannya

Versi library mengikuti [package-lock.json](package-lock.json). Node.js dan Nginx mengikuti [Dockerfile](Dockerfile).

| Bagian | Teknologi | Versi atau model | Kegunaan |
| :-- | :-- | :-- | :-- |
| Runtime build | Node.js | 24 (build Docker), minimum 22.12 untuk lokal | Menjalankan npm dan alat build frontend. |
| Antarmuka | React | `19.3.1` | Menyusun komponen dan halaman dashboard. |
| Antarmuka | React DOM | `19.3.1` | Memasang aplikasi React ke halaman browser. |
| Antarmuka | TypeScript | `5.9.3` | Memeriksa tipe di kode frontend. |
| Navigasi | React Router | `7.18.7` | Mengatur rute dan proteksi halaman admin. |
| Dev dan build | Vite | `7.3.8` | Menjalankan frontend lokal, meneruskan API, dan menghasilkan aset di dist/. |
| Akses API | Axios | `1.22.0` | Mengirim permintaan HTTP dan token sesi. |
| Validasi | Zod | `4.6.7` | Memvalidasi input formulir dan struktur respons API. |
| Akses API | TanStack Query | `5.108.7` | Mengelola cache dan penyegaran data backend. |
| Formulir | React Hook Form | `7.93.0` | Mengelola input dan status formulir login. |
| Peta | Leaflet | `1.9.4` | Menampilkan lokasi dan area pemantauan. |
| Grafik | Recharts | `3.11.3` | Menampilkan metrik operasional dan data pengiriman. |
| Tabel | TanStack Table | `8.21.3` | Mengelola kolom, pengurutan, dan model data tabel. |
| Waktu | date-fns | `4.4.0` | Memformat tanggal dan waktu di antarmuka. |
| Tampilan | Tailwind CSS | `4.3.5` | Menyediakan aturan gaya yang dipakai komponen. |
| Interaksi | Radix Dialog | `1.3.4` | Menyediakan dialog dan panel yang dapat diakses dengan keyboard. |
| Animasi | Motion | `12.43.0` | Menjalankan transisi komponen. |
| Animasi | GSAP | `3.15.1` | Menyusun adegan animasi login dan gerakan foto. |
| Gulir | Lenis | `1.3.30` | Menghaluskan gulir pada desktop yang mendukung. |
| Ikon | Lucide React | `0.577.0` | Menyediakan ikon antarmuka. |
| Pemeriksaan kode | ESLint | `9.39.5` | Memeriksa aturan lint di kode frontend. |
| Pengujian | Vitest | `4.1.12` | Menjalankan tes frontend. |
| Pengujian | MSW | `2.15.0` | Menyimulasikan respons API pada tes integrasi. |
| Pengujian | Playwright | `1.65.2` | Menjalankan tes pada Chromium dan Firefox. |
| Pengujian | Testing Library | `16.3.3` | Menguji komponen melalui interaksi pengguna. |
| Pengujian | axe-core Playwright | `4.14.1` | Memeriksa aksesibilitas pada tes browser. |
| Tampilan | CSS workspace | Internal, tanpa versi terpisah | Mengatur token desain, tata letak, dan responsivitas. |
| Penyajian | Nginx | `1.28-alpine` | Menyajikan aset build, menyediakan fallback rute React, dan meneruskan permintaan API. |

## Struktur folder

- [`src/app/`](src/app/) berisi router dan provider aplikasi.
- [`src/api/`](src/api/) berisi klien HTTP, skema respons, dan definisi query.
- [`src/features/`](src/features/) berisi halaman dashboard dan logika per fitur.
- [`src/components/`](src/components/) berisi komponen bersama seperti peta, grafik, dan tabel.
- [`src/layouts/`](src/layouts/) dan [`src/design-system/`](src/design-system/) berisi kerangka halaman, gaya, dan animasi.
- [`tests/`](tests/) berisi tes integrasi dan tes browser.

Rujukan desain workspace ada di [Isle](https://zickrian.me/isle-site/). Kredit foto dekoratif Kīlauea kepada [D. Downs / USGS](https://www.usgs.gov/media/images/pre-dawn-lava-fountains-and-flows-halemaumau-crater).

## Pengujian dan build

Jalankan dari folder `frontend` setelah memasang dependensi.

```sh
npm run lint
npm run typecheck
npm test
npm run build
```

Vitest menjalankan tes integrasi dengan respons API yang disimulasikan melalui MSW. Build menjalankan pemeriksaan TypeScript dan menghasilkan aset di `dist/`. Untuk penyajian melalui Docker, pengaturan proxy dan fallback rute ada di [konfigurasi Nginx](nginx.conf).

Untuk tes browser Chromium dan Firefox:

```sh
npx playwright install chromium firefox
npm run test:e2e
```

- Set `LAVA_E2E_EMAIL` dan `LAVA_E2E_PASSWORD` dari akun admin di backend uji agar skenario login dijalankan. Tanpa kedua variabel, Playwright melewati skenario yang memerlukan akun.
- Set `LAVA_BACKEND_URL` jika backend uji berada di luar alamat bawaan. Untuk tes dengan backend terisolasi, matikan monitor peringatan dan gunakan akun serta data khusus uji.
- Secara bawaan, Playwright memakai Vite di port `5175`. Set `LAVA_E2E_BASE_URL` untuk menguji dashboard yang sudah berjalan dengan proxy API yang sesuai.

## Jika dashboard bermasalah

- **Port 5175 sudah dipakai.** Cek apakah frontend Docker masih berjalan. Hentikan layanan itu sebelum memakai port yang sama untuk Vite.
- **Halaman tampil tetapi API gagal.** Coba [health check backend](http://127.0.0.1:8005/health). Cek nilai `LAVA_BACKEND_URL` dan mulai ulang Vite setelah memperbaruinya.
- **Login ditolak atau diminta masuk lagi.** Periksa email, kata sandi, dan peran admin di backend tujuan. Gunakan akun yang dibuat untuk database tersebut.
- **Halaman kosong saat dibuka langsung pada hasil build.** Periksa fallback rute ke `index.html` dan pastikan proxy `/api/v1/` mengarah ke backend LAVA.
