# LAVA

LAVA adalah asisten informasi kebencanaan geologi melalui WhatsApp. LAVA mengambil data dan rekomendasi resmi dari MAGMA Indonesia (PVMBG, Badan Geologi) untuk menjawab pertanyaan tentang gunung api, gempa bumi, tsunami, dan gerakan tanah. Dashboard admin menampilkan pemantauan bencana, lokasi terdaftar, riwayat peringatan, laporan warga, dan performa AI.

## Masalah yang diselesaikan

Saat terjadi bencana geologi, warga perlu tahu di mana mencari informasi resmi dan tindakan apa yang dianjurkan untuk wilayah mereka.

Dalam survei awal tim LAVA pada 8 sampai 9 Desember 2026, 77 dari 109 responden (70,6%) belum mengenal MAGMA Indonesia. Saat ditanya tentang tindakan saat bencana, 97 responden (89,0%) mengaku setidaknya kadang-kadang bingung harus berbuat apa. Dari 109 responden tersebut, 89 adalah pelajar atau mahasiswa. [Hasil survei dan metode dalam project plan, bagian A.1 dan A.3](https://docs.google.com/document/d/1bgxa3r0NJoCdaTehCjqQybehDrG8f3Fw7OTmEzjk_9g/edit?tab=t.0)

### Mengapa lewat WhatsApp?

Dalam survei GWI pada kuartal II 2026, WhatsApp menempati peringkat pertama di antara platform media sosial yang disurvei di Indonesia. Sebanyak 92,7% responden pengguna internet berusia 16 tahun ke atas memakai WhatsApp setidaknya sekali dalam sebulan terakhir. Dalam survei tim LAVA, 103 dari 109 responden (94,5%) memakai WhatsApp **setiap hari**. Melalui aplikasi yang sudah mereka gunakan, warga bisa bertanya tentang kondisi gunung atau mendaftarkan lokasi untuk menerima peringatan. [DataReportal, Digital 2027: Indonesia](https://datareportal.com/reports/digital-2027-indonesia) · [Survei tim LAVA, bagian A.3](https://docs.google.com/document/d/1bgxa3r0NJoCdaTehCjqQybehDrG8f3Fw7OTmEzjk_9g/edit?tab=t.0)

### Mengapa ada pesan suara?

Pesan suara memberi pengguna tunanetra atau berpenglihatan rendah cara untuk bertanya dan mendengar informasi kebencanaan tanpa harus membaca layar. Misalnya, pengguna dapat merekam *“Kumaha aktivitas Gunung Tangkuban Parahu ayeuna?”* di WhatsApp. Dengan pengaturan bawaan, LAVA membalas pesan suara itu dengan teks dan audio. Pengguna bisa mendengarkan status gunung dan anjuran PVMBG, lalu memutar ulang bagian yang menyebut nama kawah atau jarak. Balasan teks mencantumkan tanggal dan tautan laporan jika tersedia.

### Mengapa ada laporan warga?

Warga yang melihat retakan tanah atau jalan tertutup longsor bisa memberi tahu admin LAVA lewat `/laporan` di WhatsApp. Lokasi dan keterangan kejadian tercatat bersama sehingga admin dapat meninjau apa yang terjadi dan di mana. Pelapor dapat mengecek perkembangan laporannya lewat `/laporan status`. [Tujuan fitur laporan masyarakat dalam PRD](https://docs.google.com/document/d/19YrKej3zWRTxXrNa24DXYgdDeJCq0PYgfmLHkqKDBUM/edit?tab=t.0)

### Mengapa ada pilihan bahasa daerah?

Dalam survei awal LAVA, 45 dari 109 responden (41,3%) menilai fitur bahasa daerah penting atau sangat penting. Pilihan ini membantu warga yang sehari-hari memakai bahasa daerah untuk bertanya dan membaca anjuran dalam bahasa yang akrab. Misalnya, saat LAVA menjelaskan larangan turun ke kawah dalam bahasa Sunda atau Jawa, nama kawah dan makna larangan tetap mengacu pada laporan PVMBG. [Survei tim LAVA, bagian A.3](https://docs.google.com/document/d/1bgxa3r0NJoCdaTehCjqQybehDrG8f3Fw7OTmEzjk_9g/edit?tab=t.0)

LAVA tidak memprediksi bencana. Untuk tindakan di lapangan, ikuti informasi dan arahan resmi PVMBG, BMKG, atau BPBD setempat.

## Fitur utama dan cara kerja aplikasi

| Fitur | Cara menggunakan | Cara kerja dan hasil |
| :-- | :-- | :-- |
| Tanya jawab kebencanaan | Warga mengirim pertanyaan di WhatsApp, misalnya “Bagaimana aktivitas Gunung Ibu?” | LAVA mengenali nama gunung dan mengambil laporan MAGMA yang sesuai. Balasan memuat pengamatan, rekomendasi, tanggal, dan tautan sumber jika tersedia. Jika data belum dapat dipastikan, LAVA menyampaikannya kepada pengguna. |
| Bahasa daerah | Warga bertanya dalam bahasa sehari-hari atau memilih bahasa dengan perintah seperti `/bahasa sunda`. | LAVA mendeteksi bahasa pesan atau mengikuti pilihan pengguna pada 13 bahasa daerah Indonesia. Saat menerjemahkan jawaban, LAVA mempertahankan nama lokasi, level aktivitas, angka, dan makna anjuran PVMBG. Lihat [hasil uji 13 bahasa daerah](#kemampuan-bahasa-daerah-dan-hasil-pengujian). |
| Pesan suara | Warga merekam pertanyaan di WhatsApp. Untuk mendengar balasan atas pertanyaan teks juga, kirim `/voice`. | LAVA mengubah rekaman menjadi teks dan memprosesnya seperti pertanyaan tertulis. Dengan pengaturan bawaan, pengguna yang bertanya lewat suara menerima teks dan audio yang bisa diputar ulang. |
| Lokasi dan peringatan otomatis | Warga membagikan lokasi di WhatsApp, lalu membalas `SETUJU` untuk mengaktifkan peringatan. | LAVA memeriksa pembaruan MAGMA secara berkala. Jika kejadian cocok dengan lokasi terdaftar, LAVA mengirim peringatan ke WhatsApp. Pengguna bisa memeriksa pendaftaran lewat `/lokasi` atau menghentikan peringatan lewat `/henti-peringatan`. |
| Laporan warga | Pelapor mengetik `/laporan`, memilih kategori, mengisi lokasi dan keterangan, lalu mengonfirmasi pengiriman. | Laporan masuk ke dashboard untuk ditinjau admin. Pelapor dapat mengikuti perubahan status melalui `/laporan status`. |
| Dashboard admin | Admin masuk ke dashboard web untuk memantau bencana, lokasi terdaftar, dan laporan yang masuk. | Di halaman **Laporan**, admin dapat memperbarui status dan memilih apakah pelapor perlu diberi kabar. Halaman **Notifikasi** menampilkan hasil pengiriman peringatan, sedangkan **Performa AI** menampilkan pemakaian dan waktu respons model. |

Untuk menelusuri perjalanan pesan dari WhatsApp ke MAGMA hingga balasan diterima, lihat diagram alur sistem di bawah ini.

## Alur sistem LAVA

### Diagram alur lengkap

Diagram ini menunjukkan hubungan antara pengguna WhatsApp, Evolution API, backend LAVA, sumber data, dan dashboard admin. Klik judul untuk membuka diagram. Klik gambar untuk membukanya dalam ukuran asli.

<details>
<summary>Alur sistem keseluruhan</summary>

[![Diagram alur sistem LAVA secara keseluruhan](docs/Alur%20Sistem%20Keseluruhan.png)](docs/Alur%20Sistem%20Keseluruhan.png)

</details>

### Diagram alur per fitur

<details>
<summary>A. Asisten informasi kebencanaan</summary>

[![Alur pertanyaan WhatsApp dan balasan informasi kebencanaan](docs/flowcharts/Flowchart_A_Asisten_Informasi_Kebencanaan.png)](docs/flowcharts/Flowchart_A_Asisten_Informasi_Kebencanaan.png)

</details>

<details>
<summary>B. Pendaftaran dan pengelolaan lokasi</summary>

[![Alur persetujuan, pendaftaran, dan pengelolaan lokasi pengguna](docs/flowcharts/Flowchart_B_Pendaftaran_Pengelolaan_Lokasi.png)](docs/flowcharts/Flowchart_B_Pendaftaran_Pengelolaan_Lokasi.png)

</details>

<details>
<summary>C. Notifikasi peringatan otomatis</summary>

[![Alur pemantauan, pencocokan lokasi, dan pengiriman peringatan](docs/flowcharts/Flowchart_C_Notifikasi_Peringatan_Otomatis.png)](docs/flowcharts/Flowchart_C_Notifikasi_Peringatan_Otomatis.png)

</details>

<details>
<summary>D. Dashboard admin web</summary>

[![Alur login dan penggunaan dashboard admin LAVA](docs/flowcharts/Flowchart_D_Dashboard_Admin_Web.png)](docs/flowcharts/Flowchart_D_Dashboard_Admin_Web.png)

</details>

Rincian teknis tersedia di [alur pemrosesan backend](backend/README.md#alur-pemrosesan).

## Pemanfaatan API MAGMA

Backend LAVA mengambil data resmi PVMBG dari MAGMA Indonesia untuk menjawab pertanyaan warga dan memantau pembaruan kebencanaan.

| Data MAGMA | Penggunaan di LAVA |
| :-- | :-- |
| Status gunung api | Mencocokkan nama gunung dengan kode dan level aktivitasnya. Monitor juga memeriksa daftar ini untuk mendeteksi perubahan status. |
| Laporan aktivitas gunung api (VAR) | Menjawab pertanyaan tentang pengamatan visual, kegempaan, dan rekomendasi PVMBG untuk gunung yang dipilih. |
| Laporan erupsi (VEN) | Mencari catatan erupsi berdasarkan kode gunung agar warga dapat mengetahui waktu dan deskripsi kejadian yang dilaporkan. |
| Peringatan penerbangan (VONA) | Menampilkan pemberitahuan dan kode warna penerbangan untuk gunung yang ditanyakan. |
| Kajian gempa bumi dan tsunami | Menyampaikan rincian kajian terbaru, seperti waktu, lokasi, magnitudo, dan kedalaman gempa jika tersedia. |
| Gerakan tanah | Mencari laporan gerakan tanah berdasarkan nama wilayah yang disebut warga. |
| Potensi bahaya di lokasi pengguna | Saat warga membagikan lokasi, LAVA mengirim koordinat ke MAGMA untuk mencari informasi bahaya pada titik tersebut. |

Misalnya, untuk pertanyaan *“Bagaimana aktivitas Gunung Ibu?”*, LAVA mengambil level aktivitas dari daftar gunung serta tanggal pengamatan dan rekomendasi PVMBG dari laporan aktivitas Gunung Ibu. Jika tersedia, tautan pada balasan WhatsApp mengarahkan warga ke laporan asli.

Backend menggunakan cache dengan masa berlaku sesuai jenis data. Jika rincian laporan gagal diperoleh, LAVA menyampaikan bagian yang belum tersedia.

## Kemampuan bahasa daerah dan hasil pengujian

Selain Bahasa Indonesia (`id`) dan deteksi otomatis (`auto`), LAVA dikonfigurasi untuk **13 bahasa daerah Indonesia**. Agar transparan bagi pengguna dan penilai, berikut status ketersediaan bahasa daerah yang sudah tersedia maupun yang belum tersedia saat ini.

### Bahasa daerah yang tersedia dan belum tersedia

| Status ketersediaan | Daftar bahasa daerah | Penjelasan kemampuan saat ini |
| :-- | :-- | :-- |
| **Tersedia (dukungan paling lengkap)** | Jawa (`jv`), Sunda (`su`) | Mendukung deteksi otomatis, perintah `/bahasa`, pemahaman multi-turn (100%), jalur templat lokal untuk laporan standar, model AI, dan cadangan terjemahan HTTPS langsung. |
| **Tersedia sebagian (paham input, balasan AI parsial)** | Palembang (`pal`), Minangkabau (`min`), Banjar (`bjn`) | Mendukung deteksi otomatis, `/bahasa`, dan pemahaman multi-turn (100%). Lokalisasi balasan bergantung pada model AI dan pemeriksa fakta (33,3%–66,7% lolos verifikasi pada uji terbaru). |
| **Tersedia untuk pemahaman input (balasan umumnya fallback Bahasa Indonesia)** | Bali (`ban`), Madura (`mad`), Batak Toba (`bbc`), Aceh (`ace`), Makassar (`mak`), Betawi (`bew`), Sasak (`sas`), Bugis (`bug`) | Sudah terdaftar di deteksi otomatis dan `/bahasa` dengan pemahaman pertanyaan 88,9%–100,0%. Pada uji terbaru, lokalisasi balasan belum lulus verifikasi semantik ketat (0%) sehingga otomatis dikembalikan ke Bahasa Indonesia resmi berpenanda `🌐` demi menjaga akurasi keselamatan. |
| **Belum tersedia** | Bahasa daerah Indonesia lain di luar 13 bahasa di atas, antara lain: Lampung, Melayu daerah (Riau, Jambi, Bangka, Manado, Ambon, Papua), Dayak, Toraja, Gorontalo, Mandar, Nias, Batak selain Toba (Karo, Mandailing, Simalungun), Bima/Sumbawa, bahasa daerah NTT (Flores/Timor), serta bahasa daerah Maluku dan Papua | Belum memiliki penanda deteksi otomatis, glosarium, templat, maupun opsi perintah `/bahasa`. Pesan dalam bahasa yang belum tersedia akan diproses sebagai Bahasa Indonesia. |

### Metode pengujian multi-turn

Untuk mengukur seberapa tepat LAVA memahami bahasa daerah dalam percakapan berlanjut, kami menjalankan skrip uji langsung [`backend/scripts/benchmark_regional_languages.py`](backend/scripts/benchmark_regional_languages.py) melalui endpoint `POST /api/v1/whatsapp/analyze` terhadap backend, API MAGMA, dan provider Groq aktif (`qwen/qwen3.8-27b` dengan cadangan `openai/gpt-oss-120b`) pada **12 Desember 2026**.

Setiap bahasa daerah diuji dalam **3 giliran berurutan** pada sesi terpisah (**total 39 giliran dan 156 pemeriksaan**):

1. **Giliran 1 (pertanyaan awal bahasa daerah):** pengguna menanyakan status gunung api secara alami dalam bahasa daerah tanpa perintah `/bahasa`. Diukur: deteksi otomatis kode bahasa, ketepatan intent dan fakta MAGMA tanpa kebocoran token placeholder, munculnya menu pertanyaan lanjutan (`1`/`2`/`3`), dan keberhasilan lokalisasi jawaban.
2. **Giliran 2 (memilih pertanyaan lanjutan):** pengguna membalas angka `2` untuk menjalankan opsi lanjutan yang ditawarkan pada Giliran 1. Diukur: kontinuitas bahasa daerah (tidak kembali ke Bahasa Indonesia), ketepatan eksekusi opsi lanjutan, tidak mengulang topik yang baru dijawab, dan lokalisasi balasan.
3. **Giliran 3 (lanjut bertanya topik baru dalam bahasa daerah yang sama):** pengguna mengajukan pertanyaan baru yang memakai kosakata kebencanaan daerah (misalnya *lindhu*, *lini*, *linuh*, *geumpa*, *malatuih*, atau kelayakan pendakian). Diukur: deteksi bahasa, ketepatan terjemahan dan routing ke data MAGMA, menu lanjutan baru, dan lokalisasi balasan.

### Hasil pengujian per bahasa daerah

| Kode | Bahasa daerah | Contoh uji awal dan lanjut bertanya | Deteksi & kontinuitas (3 giliran) | Pemahaman intent & alur lanjutan (9 poin) | Lokalisasi balasan terverifikasi (3 giliran) | Skor gabungan (12 poin) |
| :-- | :-- | :-- | --: | --: | --: | --: |
| `jv` | Bahasa Jawa | *“Piye kabare status Gunung Merapi saiki?”* → `2` → *“Wonten lindhu paling anyar saiki?”* | 100,0% (3/3) | 100,0% (9/9) | 100,0% (3/3) | **100,0%** (12/12) |
| `pal` | Bahasa Palembang | *“Cakmano status Gunung Dempo sekarang dulur?”* → `2` → *“Cakmano info gempa bumi terbaru dulur?”* | 100,0% (3/3) | 100,0% (9/9) | 66,7% (2/3) | **91,7%** (11/12) |
| `su` | Bahasa Sunda | *“Kumaha status Gunung Tangkuban Parahu ayeuna?”* → `2` → *“Naha aya lini panganyarna ayeuna?”* | 100,0% (3/3) | 100,0% (9/9) | 33,3% (1/3) | **83,3%** (10/12) |
| `min` | Bahasa Minangkabau | *“Baa kaba status Gunuang Marapi kini?”* → `2` → *“Bilo Gunuang Marapi malatuih tarakhia?”* | 100,0% (3/3) | 100,0% (9/9) | 33,3% (1/3) | **83,3%** (10/12) |
| `bjn` | Bahasa Banjar | *“Kayapa status Gunung Semeru wayahini?”* → `2` → *“Kayapa info gempa bumi terbaru wayahini?”* | 100,0% (3/3) | 100,0% (9/9) | 33,3% (1/3) | **83,3%** (10/12) |
| `ban` | Bahasa Bali | *“Kenken kabare status Gunung Agung jani?”* → `2` → *“Wenten linuh terbaru jani di Indonesia?”* | 100,0% (3/3) | 100,0% (9/9) | 0,0% (0/3) | **75,0%** (9/12) |
| `mad` | Bahasa Madura | *“Beremma status Gunung Bromo sateya?”* → `2` → *“Bila Gunung Bromo erupsi terakhir sateya?”* | 100,0% (3/3) | 100,0% (9/9) | 0,0% (0/3) | **75,0%** (9/12) |
| `bbc` | Bahasa Batak (Toba) | *“Boha do status Gunung Sinabung saonari?”* → `2` → *“Andigan do Gunung Sinabung erupsi terakhir?”* | 100,0% (3/3) | 100,0% (9/9) | 0,0% (0/3) | **75,0%** (9/12) |
| `ace` | Bahasa Aceh | *“Pakriban status Gunung Bur Ni Telong jinoe?”* → `2` → *“Na geumpa terbaru jinoe di Indonesia?”* | 100,0% (3/3) | 100,0% (9/9) | 0,0% (0/3) | **75,0%** (9/12) |
| `mak` | Bahasa Makassar | *“Antekamma status Gunung Karangetang sekarang?”* → `2` → *“Antekamma info gempa bumi terbaru?”* | 100,0% (3/3) | 100,0% (9/9) | 0,0% (0/3) | **75,0%** (9/12) |
| `bew` | Bahasa Betawi | *“Gimane status Gunung Gede sekarang?”* → `2` → *“Ape Gunung Gede aman kagak buat didaki?”* | 100,0% (3/3) | 100,0% (9/9) | 0,0% (0/3) | **75,0%** (9/12) |
| `sas` | Bahasa Sasak | *“Berembe status Gunung Rinjani nane?”* → `2` → *“Gunung Rinjani aman ndeq untuk didaki nane?”* | 100,0% (3/3) | 100,0% (9/9) | 0,0% (0/3) | **75,0%** (9/12) |
| `bug` | Bahasa Bugis | *“Pekkogi status Gunung Lokon makkokkoe?”* → `2` → *“Uppanna Gunung Lokon erupsi terakhir?”* | 100,0% (3/3) | 88,9% (8/9)* | 0,0% (0/3) | **66,7%** (8/12) |
| **Total** | **13 bahasa daerah (39 giliran)** | **3 giliran berurutan per bahasa** | **100,0% (39/39)** | **99,1% (116/117)** | **20,5% (8/39)** | **79,5% (124/156)** |

\*Pada uji Bahasa Bugis Giliran 3, pertanyaan *“Uppanna Gunung Lokon erupsi terakhir?”* diterjemahkan dan dirutekan dengan tepat ke `VOLCANO_ERUPTION`, namun catatan erupsi (VEN) Gunung Lokon pada data MAGMA saat tes belum tersedia sehingga menu lanjutan sengaja disembunyikan.

### Temuan penting dari pengujian

- **Pemahaman dan kontinuitas percakapan sangat tinggi (100,0% deteksi dan 99,1% pemahaman + alur lanjutan).** Setelah penambahan penjaga kata ambigu *kaba* (agar *“Baa kaba”* Minangkabau tidak bentrok dengan *Gunung Kaba*) dan glosarium bencana daerah (*lindhu*, *lini*, *linuh*, *gampo*, *geumpa*, *malatuih*, *mbledhos*, *bitu*, *urug*), 12 dari 13 bahasa mencapai **100,0% (9/9)** untuk deteksi otomatis, pemahaman pertanyaan awal, eksekusi opsi lanjutan (`2`), serta pemahaman pertanyaan lanjutan baru.
- **Lokalisasi balasan ketat demi keselamatan (20,5% lolos verifikasi penuh).** Setiap balasan panjang harus mempertahankan urutan fakta (`LAVA_FACT` dan `VOLCANO_ENTITY`) pada tiap baris serta lulus pemeriksaan semantik model pemeriksa. Bahasa Jawa (100,0%), Palembang (66,7%), Sunda (33,3%), Minangkabau (33,3%), dan Banjar (33,3%) lolos verifikasi penuh pada pengujian ini. Untuk bahasa berdaya rendah yang belum lulus pemeriksaan semantik model atau saat kuota token Groq (8.000 token/menit) padat, LAVA sengaja mengembalikan balasan Bahasa Indonesia resmi dengan penanda `🌐 Bahasa Indonesia (... belum tersedia)` agar angka, jarak bahaya, dan larangan PVMBG tidak berubah makna.
- **Cakupan cadangan terjemahan.** Cadangan terjemahan HTTPS langsung (tanpa paket `deep-translator` yang memiliki advisori kerentanan) dibatasi pada bahasa yang benar-benar didukung (`jv`/`jw` dan `su`) dengan pengiriman berkelompok agar tidak terkena batas permintaan, sedangkan 11 bahasa daerah lain mengandalkan model AI utama dan tetap aman kembali ke Bahasa Indonesia resmi bila terjemahan belum terverifikasi.

Untuk menjalankan ulang uji yang sama pada instalasi lokal:

```sh
docker compose exec -T lava-backend python3 - < backend/scripts/benchmark_regional_languages.py
```

## Mulai di sini

1. [Jalankan LAVA](docs/CARA_MENJALANKAN.md) dengan Docker Compose, masuk ke dashboard admin, dan tautkan WhatsApp.
2. [Pasang API key Groq](docs/PANDUAN_GROQ.md) lewat `backend/.env` atau dashboard admin untuk chat AI dan transkripsi pesan suara.
3. [Uji chatbot](https://docs.google.com/document/d/1On3wR1jUIth_H9IV6uPTzRUGbB7eFFvZr83_X9mHbk0/edit?pli=1&tab=t.0) menggunakan skenario dan hasil yang diharapkan. Untuk mencoba tanpa mengirim pesan WhatsApp, buka [panduan uji lewat Swagger](docs/CARA_MENJALANKAN.md#coba-chatbot-tanpa-mengirim-whatsapp) dan mulai dengan **Authorize**.

## Provider AI yang disarankan

Kami menyarankan **Groq** sebagai provider pertama. Satu API key mendukung chat dan transkripsi pesan suara masuk melalui Whisper. Balasan suara keluar dibuat dengan Edge TTS. [Ikuti panduan API key Groq](docs/PANDUAN_GROQ.md) untuk mendapatkan key dan memasangnya lewat `.env` atau dashboard admin.

## Teknologi, komponen, dan lisensi

Daftar komponen, pustaka, runtime, dan API eksternal di bawah disusun sesuai Ketentuan Teknis Bagian 6.5 dan Bagian 10 MAGMA API Hackathon 2026. Versi frontend mengikuti [lockfile npm](frontend/package-lock.json), versi layanan mengikuti tag Docker image, dan versi paket backend berasal dari snapshot container terbaru.

| Bagian | Komponen / Teknologi | Versi atau model | Sumber | Lisensi | Kegunaan |
| :-- | :-- | :-- | :-- | :-- | :-- |
| Data resmi | 🌋 MAGMA Stakeholder API | `v2` | [PVMBG, Badan Geologi](https://magma.esdm.go.id/) | Akses resmi Hackathon | Sumber status gunung, VAR, VEN, VONA, gempa/tsunami, gerakan tanah, dan potensi bahaya lokasi. |
| Kanal WhatsApp | 💬 Evolution API | `v2.3.7` | [EvolutionAPI/evolution-api](https://github.com/EvolutionAPI/evolution-api) | Apache-2.0 | Meneruskan webhook WhatsApp langsung (tanpa n8n) dan mengirim teks serta audio. |
| Peta dasar | 🗺️ OpenStreetMap Tiles | Publik | [openstreetmap.org](https://www.openstreetmap.org/copyright) | ODbL | Lapisan peta dasar untuk Leaflet pada dashboard lokasi pengguna. |
| AI percakapan | ⚡ Groq API | `qwen/qwen3.8-27b`, `openai/gpt-oss-120b` | [groq.com](https://groq.com/) | Layanan API (alternatif lokal: Ollama / MIT) | Menjalankan model chat utama dan cadangan. |
| AI percakapan | ✨ Google Gemini API | `gemini-2.5-flash` | [ai.google.dev](https://ai.google.dev/) | Layanan API | Pilihan provider tambahan untuk pemrosesan bahasa. |
| AI percakapan | 🔀 OpenRouter API | `openrouter/free` | [openrouter.ai](https://openrouter.ai/) | Layanan API | Pilihan provider cadangan melalui rute yang dikonfigurasi. |
| Suara masuk | 🎙️ Groq Whisper | `whisper-large-v3` | [openai/whisper](https://github.com/openai/whisper) via Groq | Model MIT / Layanan API | Transkripsi pesan suara WhatsApp (ramah tunanetra) menjadi teks. |
| Suara keluar | 🔊 edge-tts | `7.4.2` | [PyPI: edge-tts](https://pypi.org/project/edge-tts/) | LGPL-3.0 | Mengubah balasan teks menjadi audio WhatsApp (alternatif lokal: Piper TTS / MIT). |
| Pengenalan nama | 🔎 RapidFuzz | `3.14.7` | [PyPI: rapidfuzz](https://pypi.org/project/rapidfuzz/) | MIT | Mencocokkan variasi ejaan dan typo nama gunung api. |
| Lokasi | 📍 geopy | `2.5.0` | [PyPI: geopy](https://pypi.org/project/geopy/) | MIT | Geocoding dan perhitungan jarak koordinat wilayah. |
| Backend | 🐍 Python | `3.11` | [python.org](https://www.python.org/) | PSF-2.0 | Runtime utama backend. |
| Backend | ⚡ FastAPI | `0.167.0` | [PyPI: fastapi](https://pypi.org/project/fastapi/) | MIT | Framework REST API, webhook, dan Swagger UI. |
| Backend | 🚀 Uvicorn | `0.56.0` | [PyPI: uvicorn](https://pypi.org/project/uvicorn/) | BSD-3-Clause | Server ASGI untuk menjalankan FastAPI. |
| Validasi | ✅ Pydantic | `2.14.4` | [PyPI: pydantic](https://pypi.org/project/pydantic/) | MIT | Validasi input, skema JSON, dan batas parameter. |
| Klien HTTP | 🌐 HTTPX & Requests | `0.29.0` / `2.34.2` | [PyPI: httpx](https://pypi.org/project/httpx/) · [requests](https://pypi.org/project/requests/) | BSD-3-Clause / Apache-2.0 | Komunikasi HTTP asinkron ke Evolution API dan sinkron ke MAGMA/AI. |
| Database | 🐘 PostgreSQL | `15` | [postgresql.org](https://www.postgresql.org/) | PostgreSQL License | Penyimpanan sesi, lokasi opt-in, laporan warga, peringatan, token MAGMA, dan konfigurasi admin. |
| Database ORM | 🔗 SQLAlchemy, asyncpg, psycopg2-binary | `2.1.10` / `0.32.0` / `2.9.13` | [PyPI: SQLAlchemy](https://pypi.org/project/SQLAlchemy/) | MIT / Apache-2.0 / LGPL-3.0 | ORM dan driver PostgreSQL asinkron & sinkron. |
| Keamanan & Auth | 🔑 PyJWT & bcrypt | `2.15.1` / `5.1.0` | [PyPI: PyJWT](https://pypi.org/project/PyJWT/) · [bcrypt](https://pypi.org/project/bcrypt/) | MIT / Apache-2.0 | Pembuatan/validasi token JWT dan hash kata sandi admin. |
| Runtime build | 🟢 Node.js | `24` (Docker), min. `22.12` | [nodejs.org](https://nodejs.org/) | MIT | Menjalankan npm dan build frontend. |
| Antarmuka | ⚛️ React | `19.3.1` | [npm: react](https://www.npmjs.com/package/react) | MIT | Komponen dan halaman dashboard admin. |
| Antarmuka | 🔷 TypeScript | `5.9.3` | [npm: typescript](https://www.npmjs.com/package/typescript) | Apache-2.0 | Pemeriksaan tipe statis kode frontend. |
| Dev dan build | ⚡ Vite | `7.3.8` | [npm: vite](https://www.npmjs.com/package/vite) | MIT | Build aset produksi dan proxy pengembangan frontend. |
| Akses API | 🔄 TanStack Query | `5.108.7` | [npm: @tanstack/react-query](https://www.npmjs.com/package/@tanstack/react-query) | MIT | Pengelolaan cache dan penyegaran data dashboard. |
| Peta | 🗺️ Leaflet | `1.9.4` | [npm: leaflet](https://www.npmjs.com/package/leaflet) | BSD-2-Clause | Visualisasi peta lokasi terdaftar dan area pemantauan. |
| Grafik | 📊 Recharts | `3.11.3` | [npm: recharts](https://www.npmjs.com/package/recharts) | MIT | Grafik metrik pengiriman peringatan dan performa AI. |
| Penyajian | 🌐 Nginx | `1.28-alpine` | [nginx.org](https://nginx.org/) | BSD-2-Clause | Penyajian SPA, header keamanan HTTP, dan reverse proxy `/api/v1/`. |
| Orkestrasi | 🐳 Docker Compose | `5.7.0` | [docker.com](https://www.docker.com/) | Apache-2.0 | Menjalankan seluruh layanan, jaringan, dan volume lokal. |
| Layanan pendamping | 🧱 Redis | `7-alpine` | [redis.io](https://redis.io/) | RSALv2 / SSPLv1 (opsional, cache dinonaktifkan default) | Layanan pendamping Evolution API (cache MAGMA berada di backend). |
| Pengujian | 🧪 pytest & Vitest | `9.2.0` / `4.1.12` | [PyPI: pytest](https://pypi.org/project/pytest/) · [npm: vitest](https://www.npmjs.com/package/vitest) | MIT | Pengujian regresi otomatis backend dan frontend. |
| Audit keamanan | 🛡️ pip-audit & npm audit | Terbaru | [PyPI: pip-audit](https://pypi.org/project/pip-audit/) · [npm](https://docs.npmjs.com/cli/commands/npm-audit) | Apache-2.0 / Artistic-2.0 | Pemindaian kerentanan dependensi backend dan frontend. |

## Keamanan dan pemindaian dependensi

LAVA menerapkan pengendalian keamanan menyeluruh sesuai ketentuan MAGMA API Hackathon 2026. Rincian lengkap, panduan konfigurasi HTTPS demo daring (Caddy, Nginx TLS, dan Cloudflare Tunnel), matriks autentikasi, serta log pemindaian tersedia di [dokumen keamanan aplikasi](docs/SECURITY.md).

- **Kredensial dan repositori bersih.** Tidak ada Secret Key, token, maupun kata sandi bawaan di kode sumber maupun riwayat Git (0 temuan pada 110 berkas ter-track dan `git log --all`). Berkas contoh konfigurasi tersedia di [`.env.example`](.env.example), [`backend/.env.example`](backend/.env.example), dan [`frontend/.env.example`](frontend/.env.example). Token MAGMA disimpan server-side di database, sedangkan API key AI di dashboard admin disimpan terenkripsi (*write-only*).
- **Kesiapan HTTPS dan header keamanan.** Backend mengirim header `Strict-Transport-Security` (HSTS) secara otomatis saat diakses melalui HTTPS (`X-Forwarded-Proto: https` atau `APP_ENV=production`), `Cache-Control: no-store` pada rute auth/admin, serta CORS terbatas via `CORS_ALLOW_ORIGINS`. Nginx menyajikan `Content-Security-Policy`, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, dan menyembunyikan versi server.
- **Validasi masukan dan unggahan media.** Seluruh unggahan audio/voice note dibatasi maksimal **10 MB**, melewati allowlist tipe MIME audio ketat, validasi base64, pemeriksaan *magic bytes* anti-spoofing, dan sanitasi nama berkas. Masukan teks (maks. 4.000 karakter), koordinat, parameter admin, dan URL webhook divalidasi dengan Pydantic v2.
- **Autentikasi wajib dan proteksi brute-force.** Seluruh endpoint `/api/v1/admin/*` dan `POST /api/v1/whatsapp/analyze` mewajibkan Bearer token (JWT Admin atau `MS_KEY`); pendaftaran admin baru mewajibkan JWT Admin aktif; login admin dilindungi pembatasan percobaan gagal (HTTP `429`); webhook Evolution API mendukung verifikasi `WEBHOOK_SECRET`.
- **Hasil pemindaian kerentanan dependensi (12 Desember 2026):**
  - **Backend (`pip-audit`):** **0 kerentanan** pada 53 paket Python (setelah pembaruan `pip 26.3.1`, `setuptools 84.2.1`, dan penghapusan `deep-translator` `PYSEC-2022-252`).
  - **Frontend (`npm audit`):** **0 kerentanan** pada 515 dependensi (121 produksi, 394 pengembangan).
  - **Pengujian otomatis:** **150/150** tes backend lulus (termasuk [`backend/tests/test_security.py`](backend/tests/test_security.py)) dan **10/10** tes frontend lulus.

## Penggunaan asisten AI

Sesuai Ketentuan Teknis Bagian 9 MAGMA API Hackathon 2026, tim menyatakan penggunaan asisten kecerdasan artifisial selama pengembangan aplikasi sebagai berikut:

| Asisten AI | Kegunaan dalam pengembangan |
| :-- | :-- |
| **Antigravity (Google DeepMind) / Codex & LLM Coding Assistant** | Membantu penyusunan arsitektur dan implementasi kode backend/frontend, *debugging* integrasi MAGMA API dan Evolution API, penulisan tes otomatis (`pytest` & `vitest`), audit keamanan serta remediasi dependensi, dan perapian dokumentasi teknis. |
| **Groq (`qwen/qwen3.8-27b`, `openai/gpt-oss-120b`, `whisper-large-v3`)** | Komponen runtime aplikasi untuk klasifikasi intent, lokalisasi bahasa daerah berbasis *fact-shielding*, verifikasi semantik terjemahan, dan transkripsi voice note WhatsApp. |

Tim Do'a Ibu Luar Biasa bertanggung jawab penuh atas seluruh kode sumber, kebenaran fakta kebencanaan, kepatuhan keamanan, dan hasil pengujian yang diserahkan. Seluruh keluaran asisten AI ditinjau, diuji ulang terhadap data resmi MAGMA Indonesia, dan diverifikasi melalui suite uji otomatis serta uji manual tim.

## Struktur repo

- [`backend/`](backend/) berisi FastAPI, layanan integrasi, model database, dan tes Python. Lihat [README backend](backend/README.md) untuk alur pemrosesan, konfigurasi, dan endpoint.
- [`frontend/`](frontend/) berisi dashboard admin, klien API, dan tes frontend.
- [`docs/`](docs/) menyimpan [dokumen keamanan & hasil audit](docs/SECURITY.md), [panduan menjalankan](docs/CARA_MENJALANKAN.md), [diagram alur sistem](docs/Alur%20Sistem%20Keseluruhan.png), dan [diagram per fitur](docs/flowcharts/).
- [`docker-compose.yml`](docker-compose.yml) mendefinisikan layanan, port, jaringan, dan volume.

## Rencana keberlanjutan

Pengujian LAVA masih berlangsung. Dampak terhadap pemahaman warga belum diukur. Setelah hackathon, tim merencanakan tiga langkah berikut.

- **Menjaga kesesuaian dengan MAGMA.** Pengelola backend akan memantau masa berlaku akses dan perubahan format data. Setiap kali integrasi berubah, QA akan mencocokkan status, tanggal, dan rekomendasi dalam balasan dengan laporan resmi yang sama.
- **Mengelola kuota AI.** Pengelola chatbot akan meninjau pemakaian token dan kegagalan layanan di dashboard setiap bulan sebagai dasar penyesuaian anggaran atau pemilihan penyedia cadangan.
- **Menguji pemahaman bahasa daerah.** Tim riset dan QA akan meminta penutur Sunda dan Jawa menyebutkan kembali tindakan dan lokasi yang dimaksud setelah membaca atau mendengar jawaban LAVA. Hasilnya akan dipakai untuk memperbaiki istilah keselamatan sebelum memperluas dukungan bahasa.

Pembagian tanggung jawab dan cara evaluasi dijelaskan di [bagian G project plan](https://docs.google.com/document/d/1bgxa3r0NJoCdaTehCjqQybehDrG8f3Fw7OTmEzjk_9g/edit?tab=t.0#heading=h.1cmtqc6o33pe).

## Dokumen proyek

- [Project plan](https://docs.google.com/document/d/1bgxa3r0NJoCdaTehCjqQybehDrG8f3Fw7OTmEzjk_9g/edit?tab=t.0) untuk tujuan, pembagian kerja, dan rencana pelaksanaan.
- [PRD](https://docs.google.com/document/d/19YrKej3zWRTxXrNa24DXYgdDeJCq0PYgfmLHkqKDBUM/edit?tab=t.0) untuk kebutuhan pengguna, ruang lingkup fitur, dan kriteria penerimaan.
- [Testing](https://docs.google.com/document/d/1On3wR1jUIth_H9IV6uPTzRUGbB7eFFvZr83_X9mHbk0/edit?pli=1&tab=t.0) untuk skenario uji chatbot dan hasil yang diharapkan.

## Tim Do'a Ibu Luar Biasa

| Nama | Jabatan | Tanggung jawab |
| :-- | :-- | :-- |
| Muhammad Enuh | Ketua | Pengembangan AI dan chatbot, termasuk pemrosesan bahasa, model bahasa, dan fitur suara. |
| Nugie Kurniawan | Anggota | Pengembangan full stack, integrasi API, backend, database, dan deployment. |
| Muhammad Reyhan | Anggota | Penjaminan mutu perangkat lunak dan pengujian. |
| Rozan Nouval | Anggota | Dokumentasi proyek, riset, dan penulisan teknis. |
