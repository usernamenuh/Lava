# Panduan Penggunaan LAVA (User Guide)

Panduan visual penggunaan **LAVA** mulai dari **Panel Admin Web** hingga **Chatbot WhatsApp**.

> **Catatan:** LAVA adalah asisten informasi pendukung berbasis data resmi **MAGMA Indonesia (PVMBG, Badan Geologi)** dan bukan kanal peringatan resmi PVMBG.

---

## Bagian 1. Panel Admin Web

### 1.1. Masuk ke Panel Admin (`/login`)

<img src="Img/login%7Badmin%7D.png" alt="Halaman Login Admin LAVA" width="600" />

Buka alamat dashboard admin, lalu masukkan **Email admin** dan **Kata sandi** yang terdaftar. Klik **Masuk ke workspace** untuk membuka panel admin (tombol **Jeda animasi** dapat digunakan untuk menghentikan animasi latar). Seluruh halaman admin wajib login dan dilindungi pembatasan percobaan gagal.

---

### 1.2. Ringkasan Operasional (`/dashboard`)

<img src="Img/RIngkasan%7Badmin%7D.png" alt="Halaman Ringkasan Operasional LAVA" width="560" />

Menampilkan kondisi sistem secara cepat: jumlah sesi WhatsApp, pengguna lokasi aktif, total peringatan tercatat, serta pengiriman berhasil/gagal. Bagian **Aktivitas pengiriman** menampilkan grafik 7 hari terakhir (WIB) untuk peringatan terdeteksi, pengiriman berhasil ke gateway, dan gagal beserta tabel hariannya. Panel **Kesehatan sistem** memantau status aktif **Backend FastAPI**, **Gateway WhatsApp**, **Koneksi MAGMA**, dan **Monitor peringatan**.

---

### 1.3. Monitoring Informasi Kebencanaan (`/monitoring`)

<img src="Img/MonitoringBencana%7Badmin%7D.png" alt="Halaman Monitoring Bencana" width="480" />

Menampilkan data resmi terbaru dari MAGMA Indonesia yang terbagi ke dalam tab **Gunung api**, **Gempa**, dan **Gerakan tanah**. Kartu atas merangkum jumlah gunung per level aktivitas (Normal, Waspada, Siaga, Awas). Admin dapat mencari gunung/wilayah, menyaring berdasarkan tingkat aktivitas atau provinsi, serta memeriksa **Laporan erupsi terbaru** lengkap dengan waktu dan sumber PVMBG.

---

### 1.4. Lokasi Pengguna & Peta Sebaran (`/locations`)

<img src="Img/MonitoringPengguna%7Badmin%7D.png" alt="Halaman Lokasi Pengguna dan Peta Leaflet" width="560" />

Menampilkan peta interaktif Leaflet (OpenStreetMap) yang memetakan titik pengguna aktif (yang sudah membalas `SETUJU`) bersama posisi gunung api berstatus Waspada/Siaga/Awas. Tabel di bawahnya memuat wilayah terdaftar, nomor ter-masking demi privasi, koordinat, radius, preferensi bahasa/suara, tombol **Uji alert** per pengguna, dan tombol **Uji kirim peringatan** di kanan atas.

---

### 1.5. Pusat Notifikasi & Simulasi Peringatan (`/notifications`)

<img src="Img/PusatNotifikasi%7Badmin%7D.png" alt="Halaman Pusat Notifikasi" width="480" />

Memantau status layanan pengiriman sekaligus menyediakan formulir **Simulasi & uji kirim peringatan bencana berbasis wilayah**. Admin cukup memilih preset wilayah (atau klik titik langsung di peta), mengatur jenis bencana, tingkat keparahan, judul, ringkasan, rekomendasi, serta radius cakupan. Bagian bawah menampilkan **Riwayat peringatan** (riil maupun simulasi) yang dapat dicari dan disaring.

---

### 1.6. Uji Pencocokan Penerima (*Dry Run*)

<img src="Img/UjiCobapencocokanNomer%7Badmin%7D.png" alt="Uji Pencocokan Nomor dengan Dry Run" width="540" />

Centang **Dry Run (uji pencocokan tanpa kirim WA)** lalu klik **Jalankan Dry Run** untuk memeriksa pengguna mana saja yang masuk ke dalam radius bencana tanpa benar-benar mengirim pesan WhatsApp. Sistem menampilkan jumlah penerima cocok, jarak ke pusat kejadian, dan bahasa tiap penerima.

---

### 1.7. Uji Kirim Peringatan Simulasi & Hasil di WhatsApp

<img src="Img/UjiCObaKirimPeringatan%7Badmin%7D.png" alt="Uji Kirim Peringatan Simulasi ke WhatsApp" width="540" />

Centang **Labeli sebagai [SIMULASI DEMO]** (tanpa mencentang Dry Run) lalu klik **Kirim Peringatan Simulasi ke WhatsApp** untuk menguji pengiriman nyata ke perangkat WhatsApp pengguna terdaftar.

<img src="Img/HasilUjiCoba.png" alt="Contoh Pesan Peringatan Simulasi yang Diterima di WhatsApp" width="540" />

Pesan yang diterima di WhatsApp otomatis menyertakan label **`[SIMULASI DEMO] - LAVA`**, jarak lokasi terdaftar pengguna dari pusat kejadian, ringkasan, rekomendasi keselamatan, atribusi `MAGMA Indonesia, PVMBG`, waktu pembaruan, catatan bukan kanal resmi PVMBG, serta instruksi `/henti-peringatan`.

---

### 1.8. Performa AI & Monitoring Kuota API Key (`/ai-monitoring`)

<img src="Img/PerformaAi%7Badmin%7D.png" alt="Halaman Performa AI dan Kuota API Key" width="480" />

Memantau total permintaan AI, pemakaian token, kejadian *rate limit* (`429`), dan sisa kuota provider aktif (**Groq Cloud**, **Google Gemini**, **OpenRouter**). Admin dapat mengklik **Uji koneksi** atau **Atur / Ganti Key / Tambah Key** (API key disimpan terenkripsi *write-only* dan ditampilkan ter-masking). Bagian bawah merangkum riwayat panggilan AI terbaru, distribusi bahasa pengguna, jenis input (teks/lokasi/suara), dan intent respons.

---

### 1.9. Knowledge Base (RAG) & Preview Garis Merah (`/knowledge-base`)

<img src="Img/Rag%7Badmin%7D.png" alt="Halaman Knowledge Base RAG" width="600" />

<img src="Img/knowlagegarismerah%7Badmin%7D.png" alt="Preview Dokumen PDF Asli dengan Penanda Garis Merah per Baris dan Detail Chunk DB" width="480" />

Mengelola dokumen sumber pengetahuan untuk perintah `/doc` dari unggahan **Web** maupun **WhatsApp Admin**. Pilih file `.pdf` (digital), `.docx`, `.txt`, atau `.md` (maks. 10 MB) lalu klik **Unggah & Proses ke DB**. Dokumen kosong, hasil scan tanpa teks, berisi gambar saja, rusak, terenkripsi, atau duplikat otomatis ditolak dengan status `Failed` dan alasan yang jelas (`0/0 chunk`). Pada dokumen `Completed`, klik **Preview** untuk memeriksa dokumen asli dengan **penanda garis merah presisi per baris** pada teks yang masuk database (gambar/area non-teks tidak ditandai) beserta panel **Detail Chunk Tersimpan** (ID chunk, halaman, jumlah kata/karakter, dimensi embedding), lalu klik **Nonaktifkan/Aktifkan**, **Proses Ulang**, atau **Hapus**.

---

### 1.10. Pengaduan Masyarakat (`/reports`)

<img src="Img/LaporanWarga%7Badmin%7D.png" alt="Halaman Pengaduan Masyarakat" width="600" />

Menampilkan daftar pengaduan bencana yang dikirim warga melalui perintah `/laporan` di WhatsApp lengkap dengan kode tiket, jenis bencana, wilayah, prioritas, dan status. Klik **Tindak lanjuti** untuk mengubah status/prioritas, menambahkan catatan penanganan, serta mengirim kabar perkembangan langsung ke WhatsApp pelapor.

---

## Bagian 2. Chatbot WhatsApp

### 2.1. Panduan Perintah (`/help`)

<img src="Img/Screenshot_20261212_050600_WhatsApp.jpg" alt="Perintah /help LAVA di WhatsApp" width="230" />

Kirim **`/help`** kapan saja untuk menampilkan seluruh perintah LAVA yang tersedia sesuai hak akses (chat langsung untuk MAGMA API, `/doc` untuk dokumen Knowledge Base, `Share Location`, `/lokasi`, `/laporan`, `/bahasa`, `/voice`, `/text`, `/login`, dan `/cancel`) beserta contoh pertanyaan.

---

### 2.2. Tanya Status Gunung Api Indonesia (MAGMA API)

<img src="Img/Screenshot_20261212_050537_WhatsApp.jpg" alt="Status Seluruh Gunung Api Indonesia" width="190" />

Kirim pertanyaan langsung tanpa awalan slash (misalnya `Status gunung api indonesia` atau `Bagaimana status Gunung Merapi saat ini?`). LAVA menampilkan ringkasan resmi dari **MAGMA Indonesia (PVMBG)** lengkap dengan jumlah gunung per level (Awas, Siaga, Waspada, Normal), tautan resmi, catatan bukan kanal peringatan resmi PVMBG, serta menu langkah lanjutan (`1`, `2`, `3`).

---

### 2.3. Pertanyaan Lanjutan (Balas Angka `1`, `2`, atau `3`)

<img src="Img/Screenshot_20261212_050645_WhatsApp.jpg" alt="Pertanyaan Lanjutan Multi-Turn Balas Angka" width="250" />

Setelah menerima menu langkah lanjutan, pengguna cukup membalas angka **`1`**, **`2`**, atau **`3`** tanpa mengetik ulang pertanyaan. Contohnya, membalas `2` langsung menampilkan laporan erupsi terbaru (VEN) minggu ini lengkap dengan jumlah kejadian, waktu lokal (WIB/WITA/WIT), dan sumber MAGMA.

---

### 2.4. Pengaturan Bahasa Daerah (`/bahasa`)

<img src="Img/Screenshot_20261212_051127_WhatsApp.jpg" alt="Pengaturan 13 Bahasa Daerah di WhatsApp" width="250" />

Kirim **`/bahasa`** untuk melihat bahasa aktif (bawaan **Otomatis**) serta daftar **13 bahasa daerah Indonesia** yang didukung (Jawa, Sunda, Bali, Minangkabau, Madura, Bugis, Batak, Aceh, Banjar, Makassar, Betawi, Palembang, dan Sasak). Pengguna dapat memilih langsung (misalnya `/bahasa sunda`, `/bahasa jawa`) atau tetap di `/bahasa auto`.

---

### 2.5. Aksesibilitas Pesan Suara / Voice Note (Ramah Tunanetra)

<img src="Img/WA_VoiceNote_Preview.png" alt="Transkripsi dan Balasan Voice Note LAVA" width="250" />

Pengguna (termasuk penyandang tunanetra) dapat langsung merekam pertanyaan lewat **Voice Note** WhatsApp. LAVA mentranskripsi suara menjadi teks (contoh: *"Status Gunung Anak Krakatau"*), menampilkan laporan resmi PVMBG dalam bentuk teks, sekaligus otomatis mengirim **balasan Voice Note audio** yang bisa langsung diputar ulang.  
Rekaman layar demonstrasi lengkap (34 detik): [Tonton rekaman layar Voice Note (`Screen_Recording_20261212_051402_WhatsApp.mp4`)](Img/Screen_Recording_20261212_051402_WhatsApp.mp4).

---

### 2.6. Tanya Isi Dokumen Knowledge Base (`/doc`)

<img src="Img/Screenshot_20261212_052051_WhatsApp.jpg" alt="Tanya Isi Dokumen dengan Perintah /doc" width="240" />

Gunakan **`/doc <pertanyaan>`** (misalnya `/doc Panduan mitigasi bencana`) khusus untuk menanyakan isi dokumen Knowledge Base yang diunggah admin (kirim `/doc` saja untuk melihat daftar dokumen aktif). LAVA menyusun jawaban terstruktur dari isi dokumen lengkap dengan **Sumber Dokumen dan nomor halaman**, sementara chat biasa tanpa `/doc` tetap fokus 100% pada MAGMA API.

---

### 2.7. Pendaftaran Lokasi & Peringatan Otomatis (`Share Location` → `Setuju`)

<img src="Img/Screenshot_20261212_051444_WhatsApp.jpg" alt="Kirim Share Location dan Cek Kerentanan Lokasi" width="220" />
<img src="Img/Screenshot_20261212_051540_WhatsApp.jpg" alt="Konfirmasi Persetujuan SETUJU dan Lokasi Terdaftar" width="250" />

Kirim lokasi melalui **Lampiran → Lokasi** di WhatsApp untuk melihat jarak gunung api terdekat serta profil kerentanan gempa dan gerakan tanah dari MAGMA Indonesia. Balas **`Setuju`** untuk mengaktifkan peringatan dini otomatis berbasis lokasi (radius pantau 50 km sesuai bahasa pilihan Anda), atau balas `TIDAK` jika tidak ingin menyimpan lokasi. Gunakan `/lokasi` untuk cek status, `/henti-peringatan` untuk menonaktifkan, dan `/hapus-lokasi` untuk menghapus data lokasi.

---

### 2.8. Laporan Masyarakat (`/laporan`)

<img src="Img/Screenshot_20261212_051639_WhatsApp.jpg" alt="Formulir Interaktif Laporan Bencana /laporan" width="220" />

Kirim **`/laporan`** untuk melaporkan kejadian bencana ke Admin LAVA melalui 3 langkah singkat: pilih jenis kejadian (`1–5`), kirim lokasi (ketik alamat atau `Share Location`), lalu tulis kondisi kejadian dan balas **`KIRIM`** (atau `/batal` untuk membatalkan). Laporan langsung masuk ke halaman **Pengaduan masyarakat** di Panel Admin Web dan progresnya dapat dicek lewat `/laporan status`.

---

### 2.9. Autentikasi Admin WhatsApp (`/login` → `/wa-verify`)

<img src="Img/WA_LoginAdmin.jpg" alt="Alur Login Admin WhatsApp" width="540" />

Kirim perintah **`/login`** di WhatsApp lalu masukkan **email admin** terdaftar (kata sandi tidak pernah diminta melalui percakapan WhatsApp). LAVA mengirimkan tautan verifikasi sekali pakai yang berlaku 10 menit menuju halaman `/wa-verify`. Setelah verifikasi selesai, bot mengirim konfirmasi sesi aktif beserta masa berlaku dalam format **WIB** (default 8 jam) dan daftar perintah admin (`/upload`, `/documents`, `/status`, `/logout`, `/help`).

<img src="Img/VerifAdminWa%7Badmin%7D.png" alt="Halaman Verifikasi Kata Sandi Admin WhatsApp" width="560" />

Saat tautan dibuka di browser, halaman **Verifikasi Admin WhatsApp** menampilkan email admin dan nomor WhatsApp ter-masking (`6285****159`). Masukkan kata sandi akun admin lalu klik **Verifikasi & Aktifkan Sesi WhatsApp**.

<img src="Img/VerifBerhasil.png" alt="Konfirmasi Verifikasi Admin WhatsApp Berhasil" width="560" />

Setelah kata sandi terverifikasi, sesi admin WhatsApp langsung aktif dan tautan otomatis hangus (tidak dapat dipakai ulang). Admin dapat kembali ke WhatsApp untuk langsung mengunggah dokumen PDF/DOCX/TXT/MD atau klik **Buka Knowledge Base** untuk menuju dashboard.
