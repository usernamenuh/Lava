# LAVA — Volcanic Intelligence Workspace

Workspace admin di monorepo Lava-test untuk pemantauan informasi kebencanaan, pengguna dan notifikasi WhatsApp, penggunaan AI, serta pengaduan bencana masyarakat.

## Jalankan dengan Docker Compose

Dari root repo, jalankan `docker compose up -d --build` dan buka `http://127.0.0.1:5175`. Service `lava-frontend` membangun aplikasi dari lockfile dan menunggu `lava-backend` sehat. Nginx menyajikan halaman SPA serta meneruskan `/api/v1` dan `/health` ke backend melalui jaringan internal Compose.

Set `LAVA_FRONTEND_PORT` di `.env` root jika port bawaan sudah dipakai. Lihat status dengan `docker compose ps` dan log dengan `docker compose logs -f lava-frontend`.

## Jalankan lokal dengan Vite

Gunakan Node.js 22.12+ dan npm. Backend LAVA bawaan mendengarkan pada port host 8005.

```bash
cd frontend
npm ci
npm run dev
```

Buka `http://127.0.0.1:5175`. Vite meneruskan `/api/v1` dan `/health` ke FastAPI. Untuk backend di port lain, isi `LAVA_BACKEND_URL` di `frontend/.env` atau di environment proses Vite. Untuk produksi, sajikan hasil `npm run build` dari `dist/` dengan fallback SPA ke `index.html` dan proxy endpoint FastAPI pada origin HTTPS yang sama.

### Backend uji dan akun admin

1. Siapkan PostgreSQL 15 dan FastAPI dari checkout ini. Untuk instalasi Docker, siapkan `backend/.env` berdasarkan konfigurasi backend, kemudian jalankan `docker compose up -d --build lava-db lava-backend` dari root repo untuk pengujian lokal.
2. Pada backend uji, set `ALERT_MONITOR_ENABLED=false`. Gunakan basis data baru, kosongkan kredensial MAGMA/AI untuk pengujian offline, dan jalankan pengujian tanpa instance WhatsApp yang terhubung. Untuk produksi, gunakan konfigurasi layanan yang terotorisasi.
3. Isi `DEFAULT_ADMIN_EMAIL` dan `DEFAULT_ADMIN_PASSWORD` melalui file environment backend yang tidak dilacak Git. Startup membuat akun pertama bila email belum tersedia. Untuk database yang sudah memiliki admin, gunakan akun yang diprovisikan untuk lingkungan tersebut.
4. Gunakan rahasia JWT, MS_KEY, dan password kuat dari penyimpanan konfigurasi deployment. Prosedur provisioning menyimpan password sebagai hash bcrypt. Frontend menyimpan JWT di memori dan membuang sesi saat logout atau halaman dimuat ulang.

## Endpoint

| Method dan path                       | Penggunaan                                                                  |
| ------------------------------------- | --------------------------------------------------------------------------- |
| POST `/api/v1/auth/login`             | Minta JWT asli dengan email dan kata sandi.                                 |
| GET `/api/v1/auth/me`                 | Validasi token dan profil dengan backend.                                   |
| GET `/health`                         | Status FastAPI dan flag monitor.                                            |
| GET `/api/v1/admin/overview`          | Sesi, pelanggan aktif, peringatan, serta agregat bahasa, input, dan intent. |
| GET `/api/v1/admin/disasters/summary` | Ringkasan level, laporan erupsi, gempa, dan gerakan tanah.                  |
| GET `/api/v1/admin/alerts`            | Riwayat hingga 30 peringatan dan status upaya pengiriman.                   |
| GET `/api/v1/admin/whatsapp/status`   | Status gateway WhatsApp.                                                    |

Kontrak login memakai field `user` dari implementasi FastAPI. Login, `/auth/me`, dan ringkasan admin memakai endpoint yang sudah ada. Route register sekarang membutuhkan JWT admin aktif. Pemeriksaan role admin berlaku di login dan saat backend memvalidasi JWT.

Untuk deployment, batasi permintaan login pada proxy. Contoh Nginx: deklarasikan `limit_req_zone $binary_remote_addr zone=lava_login:10m rate=10r/m;` dalam konteks `http`. Di lokasi eksak `/api/v1/auth/login`, set `limit_req zone=lava_login burst=5 nodelay;` dan `limit_req_status 429;` sebelum `proxy_pass` ke FastAPI. Konfigurasikan sumber IP tepercaya jika proxy berada di belakang load balancer. Terapkan dan uji aturan tersebut pada infrastruktur deployment.

## Struktur dan dependensi

```text
frontend/
├── public/                  # Ikon dan foto dekoratif lokal
├── src/
│   ├── api/                 # Axios, skema Zod, query dan pemetaan data
│   ├── app/                 # Router lazy, provider, dan proteksi halaman
│   ├── components/          # Glass UI, tabel, grafik, dan status request
│   ├── design-system/       # Token, layout, responsivitas, dan cetak
│   ├── features/            # Auth, ringkasan, monitoring, lokasi, notifikasi, AI, laporan
│   └── layouts/             # Sidebar, header, Dynamic Island, dan login
└── tests/                   # Integrasi MSW dan browser E2E
```

- React, TypeScript, Vite, React Router, dan TanStack Query untuk rendering, navigasi, serta cache/polling.
- Axios dan Zod untuk transport dan verifikasi kontrak. React Hook Form dengan resolver Zod untuk formulir login.
- Tailwind, CSS token, CVA, clsx, dan tailwind-merge untuk sistem desain. Radix Dialog untuk panel yang bisa dibuka lewat keyboard. Motion menangani Dynamic Island, indikator sidebar, drawer, perpindahan halaman, dan respons tekan pada tombol. Lucide menyediakan ikon.
- Lenis memperhalus roda mouse di workspace desktop. GSAP menyinkronkan animasi erupsi, tsunami, dan retakan gempa di login. ScrollTrigger menggerakkan foto hero dashboard mengikuti scroll.
- TanStack Table, Recharts, dan date-fns untuk tabel, grafik, serta format waktu. Inter dan JetBrains Mono disajikan dari paket lokal.
- ESLint, Prettier, Vitest, Testing Library, MSW, Playwright, dan axe untuk validasi dan tes.

Putih menjadi dasar workspace, merah lava menandai aksi dan navigasi aktif, dan hitam dipakai untuk teks serta Dynamic Island. Scroll sentuh, drawer, dan tabel memakai scrolling bawaan. Preferensi reduced motion mematikan scroll halus dan gerakan foto. Referensi material dan konsep island berasal dari [Isle](https://zickrian.me/isle-site/). Foto dekoratif Kīlauea oleh [D. Downs / USGS, domain publik](https://www.usgs.gov/media/images/pre-dawn-lava-fountains-and-flows-halemaumau-crater).

## Perilaku dan batas data

- Dashboard membedakan sesi WhatsApp dari jumlah akun. `sent` berarti gateway menerima permintaan. Statistik riil mengecualikan simulasi dan dry run.
- Ringkasan gunung menunjukkan hitungan Level I–IV. Daftar gunung mengikuti subset Level II–IV dari API. Tanggal laporan dan waktu ringkasan tersedia pada field terpisah. Sumber dan rekomendasi tampil sesuai respons.
- Halaman lokasi memakai total agregat. Koordinat individual, isi chat, dan nomor telepon berada di luar permintaan/tampilan frontend.
- Halaman Laporan menampilkan daftar pengaduan bencana dari masyarakat. Sampai chatbot terhubung, tampilannya kosong. Tombol **Lihat contoh pengaduan** membuka data simulasi dengan pencarian, filter jenis bencana, dan panel detail di frontend.
- Backlog API mencakup konektivitas dan sinkronisasi terakhir MAGMA, agregat lokasi yang aman, otorisasi koordinat individual, peninjauan laporan kebencanaan, pratinjau sebelum kirim, calon penerima, kontrol dispatch, telemetri AI, serta penyimpanan dan API pengaduan masyarakat.

## Pengujian

```bash
npm run lint
npm run typecheck
npm run test
npm run build
npx playwright install chromium firefox
npm run test:e2e
```

Untuk uji browser dengan login riil, sediakan `LAVA_E2E_EMAIL` dan `LAVA_E2E_PASSWORD` melalui environment dari akun admin basis data uji. `LAVA_BACKEND_URL` menunjuk ke FastAPI uji yang sudah berjalan dengan monitor nonaktif. Tanpa kredensial, Playwright hanya menjalankan pengujian yang tidak memerlukan login. Tes integrasi MSW memakai fixture terpisah dari aplikasi produksi. Jalur uji browser melakukan login dan membaca API, tanpa memanggil endpoint dispatch.

Skenario backend yang diperiksa mencakup `/health`, OpenAPI, login, `/auth/me`, `/admin/overview`, password salah, akun nonaktif, role berbeda, akses tanpa token, JWT tidak valid/kedaluwarsa, dan percobaan register tanpa otorisasi. Periksa koneksi PostgreSQL serta penyiapan akun pada deployment target sebelum rilis.

## Catatan implementasi

Checkout awal ada di `main` pada commit `402241b`. Source FastAPI sudah mendaftarkan `POST /api/v1/auth/login` dan `GET /api/v1/auth/me`. Respons login memakai `user` dan interval JWT bawaan adalah 480 menit. OpenAPI dan respons dari FastAPI uji dipakai untuk memeriksa rute serta bentuk data. Ringkasan admin yang mengembalikan dictionary diperiksa dari respons aktual dan source route.

### Inventaris perubahan

| Lokasi                          | File                                                                                                                                                                                                                                                                                                                  |
| ------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Konfigurasi frontend baru       | `.env.example`, `.gitignore`, `index.html`, `package.json`, `package-lock.json`, `tsconfig.json`, `vite.config.ts`, `eslint.config.js`, `vitest.config.ts`, `playwright.config.ts`, `README.md`                                                                                                                       |
| Aset baru                       | `public/lava-logo.webp`, `public/lava-icon.png`, `public/volcano.webp`                                                                                                                                                                                                                                                |
| Fondasi frontend baru           | `src/main.tsx`, `src/app/{providers,router}.tsx`, `src/api/{client,contracts,presentation,queries}.ts`                                                                                                                                                                                                                |
| Desain dan layout baru          | `src/design-system/workspace.css`, `src/layouts/{AuthLayout,DynamicIsland,WorkspaceLayout}.tsx`, `src/components/{ui,DataTable,DeliveryChart}.tsx`                                                                                                                                                                    |
| Fitur frontend baru             | `src/features/auth/{Login,session}.tsx`, `src/features/overview/Dashboard.tsx`, `src/features/monitoring/Monitoring.tsx`, `src/features/locations/Locations.tsx`, `src/features/notifications/Notifications.tsx`, `src/features/ai-monitoring/{AiMonitoring.tsx,distribution.ts}`, `src/features/reports/Reports.tsx` |
| Tes frontend baru               | `tests/e2e/{auth,workspace}.spec.ts`, `tests/fixtures/sign-in.ts`, `tests/integration/api.test.tsx`                                                                                                                                                                                                                   |
| Autentikasi backend yang diubah | `backend/core/security.py`, `backend/routes/v1/auth.py`, `backend/tests/test_lava_core.py`                                                                                                                                                                                                                            |

Route `register` membutuhkan JWT dari akun admin aktif. Pemeriksaan role dilakukan saat login dan ketika backend memvalidasi JWT. Kunci layanan masih mengikuti jalur akses backend yang sudah ada di luar registrasi. Terapkan rate limit login pada proxy produksi dan gunakan rahasia deployment yang dikelola secara terpisah.

### Hasil verifikasi

| Pemeriksaan                                       | Hasil                                                                                                                                                                                                                                                                                                                    |
| ------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| Instalasi npm, ESLint, TypeScript, dan build Vite | Lulus. Build memisahkan runtime React, halaman, dan grafik yang dimuat saat diperlukan.                                                                                                                                                                                                                                  |
| Vitest + MSW                                      | 9 lulus. Mencakup validasi kontrak, respons parsial, nilai nol, pemetaan timeout, sesi kedaluwarsa, dan agregasi pengiriman.                                                                                                                                                                                             |
| Pytest backend                                    | 11 lulus. Termasuk regresi autentikasi, penolakan registrasi tanpa JWT admin, serta regresi fitur backend yang sudah ada.                                                                                                                                                                                                |
| FastAPI + PostgreSQL                              | PostgreSQL 15.20 berjalan secara lokal di lingkungan uji terisolasi. JWT asli mengakses `/auth/me` dan `/admin/overview`. Password keliru, akun nonaktif, role lain, akses tanpa token, token invalid/kedaluwarsa, dan registrasi tanpa otorisasi ditolak. Docker socket tidak dapat diakses dari sesi uji.              |
| Playwright pada build produksi                    | 20 tes regresi dan 2 uji khusus pengaduan lulus di Chromium dan Firefox. Login memakai FastAPI dan PostgreSQL asli. Cakupan meliputi enam halaman, logout, keyboard, Dynamic Island, 1440/1024/768/390 px, Lenis, parallax, reduced motion, timeout, dan cache saat offline. Grafik diuji dengan fixture khusus browser. |
| Aksesibilitas                                     | Axe tidak mendeteksi pelanggaran untuk tag WCAG A/AA yang diperiksa pada login, enam halaman, drawer, Dynamic Island terbuka, dan dashboard ponsel.                                                                                                                                                                      |
| Audit runtime npm dan scan bundle                 | Audit runtime melaporkan 0 advisori. Pemindaian aset produksi tidak menemukan kredensial uji, token fixture, atau nama konfigurasi rahasia yang diperiksa.                                                                                                                                                               |

**Pemeriksa desain tambahan:** `GATE: OPEN 13` pada login bertema putih. Pemeriksa menandai margin 56 px, penyelarasan form dan foto, root React, serta kriteria konten dan pola animasi hero untuk landing page. Login dan dashboard telah diperiksa secara visual pada desktop dan ponsel.

Integrasi MAGMA dan gateway WhatsApp live tidak diuji. Data bencana pada pengujian berasal dari fallback backend, dengan monitor pengiriman dimatikan. Tidak terjadi pengiriman WhatsApp selama pengujian. Rate limit produksi masih perlu diterapkan dan diuji pada proxy deployment. Untuk menjalankan suite pada bundle yang disajikan melalui `npm run preview`, set `LAVA_E2E_BASE_URL` ke URL preview.
