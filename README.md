# LAVA

LAVA adalah asisten informasi kebencanaan geologi melalui WhatsApp. LAVA mengambil data dan rekomendasi resmi dari MAGMA Indonesia (PVMBG, Badan Geologi) sekaligus memadukannya dengan **Knowledge Base (RAG)** dokumen resmi yang dikelola admin untuk menjawab pertanyaan tentang gunung api, gempa bumi, tsunami, gerakan tanah, serta prosedur evakuasi dan mitigasi. Dashboard admin menampilkan pemantauan bencana, lokasi terdaftar, riwayat peringatan, laporan warga, performa AI, dan pengelolaan Knowledge Base lengkap dengan pratinjau penanda teks merah (*bounding box*).

## Coba LAVA

| Akses | Tautan | Penggunaan |
| :-- | :-- | :-- |
| Chatbot WhatsApp | [0812 3503 8988](https://wa.me/6281235038988?text=%2Fhelp) | Buka percakapan dan kirim `/help`, lalu tanyakan informasi kebencanaan. |
| Dashboard admin | [Buka dashboard LAVA](https://lava-frontend-production.up.railway.app) | Masuk dengan akun admin untuk mengelola layanan dan meninjau laporan warga. |

## Video demo, panduan instalasi, dan presentasi

| Materi | Tautan | Ringkasan isi |
| :-- | :-- | :-- |
| **Video Demo Final** | [Tonton di Google Drive](https://drive.google.com/file/d/1sJ56xw4jo2CM96yBwWqOmksKFawtS_5f/view?usp=sharing) | Latar belakang survei, demo lengkap Chatbot WhatsApp (MAGMA API, 13 bahasa daerah, Voice Note, peringatan lokasi, `/laporan`, `/doc` RAG, `/login` admin WA), Dashboard Admin & garis merah, arsitektur 15 komponen, dan keamanan. |
| **Video Panduan Instalasi** | [Tonton di Google Drive](https://drive.google.com/file/d/1B142wdWiqvR9-bfVvYV8jITMUSw0kQpE/view?usp=sharing) | Panduan langkah demi langkah menjalankan LAVA dari nol menggunakan AI coding agent (`AGENTS.md`), konfigurasi `.env`, API key Groq, 6 container Docker, Evolution API Manager (instance & QR WhatsApp), hingga webhook Swagger. |
| **Slide Presentasi (Pitch Deck)** | [Unduh PowerPoint (`.pptx`)](docs/LAVA_Pitch_Deck_Hackathon_2026.pptx) · [Lihat PDF](docs/LAVA_Pitch_Deck_Hackathon_2026.pdf) | Deck presentasi 12 slide visual berisi masalah & survei, integrasi 7 endpoint MAGMA, 13 bahasa daerah & akses suara, peringatan lokasi, RAG garis merah, arsitektur 2 jalur, hasil uji QA & keamanan, rencana integrasi BMKG, dan profil tim. |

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
| Bahasa daerah | Warga bertanya dalam bahasa sehari-hari atau memilih bahasa dengan perintah seperti `/bahasa sunda`. | LAVA mendeteksi bahasa pesan atau mengikuti pilihan pengguna pada 13 bahasa daerah Indonesia. Saat menerjemahkan jawaban, LAVA mempertahankan nama lokasi, level aktivitas, angka, dan makna anjuran PVMBG. Lihat [hasil uji 13 bahasa daerah](docs/BAHASA_DAERAH.md). |
| Pesan suara | Warga merekam pertanyaan di WhatsApp. Untuk mendengar balasan atas pertanyaan teks juga, kirim `/voice`. | LAVA mengubah rekaman menjadi teks dan memprosesnya seperti pertanyaan tertulis. Dengan pengaturan bawaan, pengguna yang bertanya lewat suara menerima teks dan audio yang bisa diputar ulang. |
| Lokasi dan peringatan otomatis | Warga membagikan lokasi di WhatsApp, lalu membalas `SETUJU` untuk mengaktifkan peringatan. | LAVA memeriksa pembaruan MAGMA secara berkala. Jika kejadian cocok dengan lokasi terdaftar, LAVA mengirim peringatan ke WhatsApp. Pengguna bisa memeriksa pendaftaran lewat `/lokasi` atau menghentikan peringatan lewat `/henti-peringatan`. |
| Laporan warga | Pelapor mengetik `/laporan`, memilih kategori, mengisi lokasi dan keterangan, lalu mengonfirmasi pengiriman. | Laporan masuk ke dashboard untuk ditinjau admin. Pelapor dapat mengikuti perubahan status melalui `/laporan status`. |
| Knowledge Base (RAG) | Admin mengunggah dokumen panduan mitigasi/evakuasi (PDF digital, DOCX, TXT, MD; maks. 10 MB) melalui halaman **Knowledge Base** di dashboard admin. | Sistem memvalidasi isi dokumen (menolak dokumen kosong, hasil scan tanpa lapisan teks, hanya berisi gambar, rusak, terenkripsi, atau duplikat), mengekstrak teks beserta koordinat posisi, memecah chunk + menghasilkan vektor embedding, lalu menyimpannya ke PostgreSQL. Pada detail dokumen, pratinjau dokumen asli menampilkan **garis kotak merah** akurat pada teks yang tersimpan ke database. |
| Admin WhatsApp & Unggah Dokumen | Admin mengetik `/login` di WhatsApp, memasukkan email terdaftar, lalu memverifikasi kata sandi pada tautan HTTPS sekali pakai (`/wa-verify`). | Setelah sesi aktif, admin dapat mengirim file dokumen langsung lewat chat WhatsApp, atau memakai `/upload`, `/documents`, `/status`, `/cancel`, `/logout`, dan `/help`. Dokumen diproses melalui pipeline RAG asinkron yang sama, otomatis tersinkron ke dashboard admin, dan melaporkan statistik aktual lewat notifikasi WhatsApp. |
| Dashboard admin | Admin masuk ke dashboard web untuk memantau bencana, lokasi terdaftar, laporan warga, dan Knowledge Base. | Di halaman **Knowledge Base**, admin mengelola dokumen dan memverifikasi teks tersimpan lewat garis merah interaktif. Di halaman **Laporan**, admin memperbarui penanganan laporan warga. Halaman **Notifikasi** menampilkan pengiriman peringatan, sedangkan **Performa AI** menampilkan pemakaian dan latensi model. |

### Arsitektur Knowledge Base (RAG) dan Pemisahan Jalur `/doc`

Agar chatbot utama tetap fokus penuh pada data resmi MAGMA Indonesia, jalur pencarian dipisahkan secara tegas:
- **Chat utama (tanpa `/doc`):** Fokus penuh pada MAGMA API. Pertanyaan status gunung api, VAR, VEN, VONA, gempa, tsunami, dan gerakan tanah selalu dijawab langsung dari MAGMA API dan panduan resmi PVMBG tanpa tercampur isi dokumen unggahan.
- **Perintah `/doc <pertanyaan>` (atau `/dokumen`):** Khusus untuk Knowledge Base (RAG). Menjawab pertanyaan seputar isi dokumen panduan mitigasi, SOP evakuasi, dan edukasi yang diunggah admin melalui pencarian hibrida (vektor embedding 384-dimensi + `BM25Okapi` + kecocokan leksikal), dilengkapi penyaringan *prompt injection*, sitasi nama dokumen beserta nomor halaman, serta dukungan bahasa daerah dan mode `/voice`. Mengirim `/doc` tanpa pertanyaan menampilkan daftar dokumen aktif yang tersedia.
- **Prioritas MAGMA di dalam `/doc`:** Jika di dalam `/doc` pengguna juga menanyakan status gunung api terkini (atau terjadi konflik status dengan isi dokumen), LAVA tetap mengambil status resmi dari MAGMA API terlebih dahulu dan melampirkan panduan relevan dari Knowledge Base. Dokumen **tidak pernah** menggantikan atau mengubah status resmi PVMBG.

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

## Panduan penggunaan visual (User Guide)

Panduan bergambar lengkap tersedia di [User Guide Markdown](docs/USER_GUIDE.md) dan [User Guide Google Docs](https://docs.google.com/document/d/1Rf3o6DkxIOxA4_0YzC_ypXyb4ASplJI0vabrWOcEAAA/edit). Klik judul di bawah untuk melihat tangkapan layar dan penjelasan singkat tiap halaman:

<details>
<summary>1. Panel Admin Web (12 tangkapan layar)</summary>

#### 1.1. Masuk ke Panel Admin (`/login`)
<img src="docs/Img/login%7Badmin%7D.png" alt="Halaman Login Admin LAVA" width="600" />

Masukkan email dan kata sandi admin terdaftar lalu klik **Masuk ke workspace** (seluruh halaman admin dilindungi autentikasi dan batas percobaan login).

#### 1.2. Ringkasan Operasional (`/dashboard`)
<img src="docs/Img/RIngkasan%7Badmin%7D.png" alt="Halaman Ringkasan Operasional" width="560" />

Menampilkan KPI operasional, grafik **Aktivitas pengiriman** 7 hari terakhir (WIB) untuk peringatan terdeteksi, pengiriman berhasil, dan gagal, serta status kesehatan backend, WhatsApp, dan MAGMA.

#### 1.3. Monitoring Informasi Kebencanaan (`/monitoring`)
<img src="docs/Img/MonitoringBencana%7Badmin%7D.png" alt="Halaman Monitoring Bencana" width="480" />

Menampilkan ringkasan level aktivitas gunung api (Normal hingga Awas), pencarian/filter daftar gunung, tab Gempa & Gerakan tanah, serta daftar laporan erupsi terbaru dari MAGMA Indonesia.

#### 1.4. Lokasi Pengguna & Peta Sebaran (`/locations`)
<img src="docs/Img/MonitoringPengguna%7Badmin%7D.png" alt="Halaman Lokasi Pengguna dan Peta Leaflet" width="560" />

Memetakan lokasi pengguna aktif (`SETUJU`) dan gunung berstatus Waspada/Siaga/Awas di peta Leaflet beserta tabel pengguna ter-masking dan tombol uji alert.

#### 1.5. Pusat Notifikasi & Uji Peringatan (`/notifications`)
<img src="docs/Img/PusatNotifikasi%7Badmin%7D.png" alt="Halaman Pusat Notifikasi" width="480" />

Menyediakan formulir simulasi peringatan berbasis wilayah pada peta Leaflet serta tabel riwayat peringatan riil dan simulasi.

#### 1.6. Uji Pencocokan Penerima (Dry Run) & Kirim Simulasi ke WhatsApp
<img src="docs/Img/UjiCobapencocokanNomer%7Badmin%7D.png" alt="Uji Pencocokan Nomor Dry Run" width="540" />

Centang **Dry Run** untuk menguji pencocokan radius penerima tanpa mengirim pesan WhatsApp.

<img src="docs/Img/UjiCObaKirimPeringatan%7Badmin%7D.png" alt="Uji Kirim Peringatan Simulasi" width="540" />
<img src="docs/Img/HasilUjiCoba.png" alt="Hasil Pesan Peringatan Simulasi di WhatsApp" width="540" />

Centang **Labeli sebagai [SIMULASI DEMO]** untuk menguji pengiriman nyata ke WhatsApp lengkap dengan label `[SIMULASI DEMO] - LAVA`, jarak lokasi, rekomendasi, dan atribusi PVMBG.

#### 1.7. Performa AI & Monitoring Kuota API Key (`/ai-monitoring`)
<img src="docs/Img/PerformaAi%7Badmin%7D.png" alt="Halaman Performa AI" width="480" />

Memantau jumlah permintaan, pemakaian token, batas kuota (`429`), pengaturan API key terenkripsi (Groq, Gemini, OpenRouter), riwayat panggilan AI, serta distribusi bahasa & intent.

#### 1.8. Knowledge Base (RAG) & Preview Garis Merah (`/knowledge-base`)
<img src="docs/Img/Rag%7Badmin%7D.png" alt="Halaman Knowledge Base RAG" width="600" />
<img src="docs/Img/knowlagegarismerah%7Badmin%7D.png" alt="Preview Dokumen PDF dengan Penanda Garis Merah per Baris dan Detail Chunk" width="460" />

Mengelola dokumen sumber perintah `/doc` dari Web maupun WhatsApp Admin lengkap dengan penolakan otomatis dokumen kosong/scan/gambar, jumlah chunk & embedding tersimpan, serta **Preview** dokumen asli dengan penanda garis merah per baris dan detail chunk DB.

#### 1.9. Pengaduan Masyarakat (`/reports`)
<img src="docs/Img/LaporanWarga%7Badmin%7D.png" alt="Halaman Pengaduan Masyarakat" width="600" />

Menampilkan pengaduan warga dari perintah `/laporan` di WhatsApp beserta aksi **Tindak lanjuti** untuk memperbarui status dan memberi kabar balik ke pelapor.

</details>

<details>
<summary>2. Chatbot WhatsApp: Pengguna Umum & Admin (12 tangkapan layar + rekaman Voice Note)</summary>

#### 2.1. Panduan Perintah (`/help`)
<img src="docs/Img/Screenshot_20261212_050600_WhatsApp.jpg" alt="Perintah /help LAVA" width="230" />

Menampilkan seluruh perintah LAVA sesuai hak akses beserta contoh pertanyaan.

#### 2.2. Tanya Status Gunung Api & Pertanyaan Lanjutan (MAGMA API)
<img src="docs/Img/Screenshot_20261212_050537_WhatsApp.jpg" alt="Status Gunung Api Indonesia" width="190" /> <img src="docs/Img/Screenshot_20261212_050645_WhatsApp.jpg" alt="Pertanyaan Lanjutan Balas Angka" width="250" />

Chat langsung tanpa slash fokus 100% pada data resmi MAGMA Indonesia (69 gunung terpantau, erupsi VEN, VONA, gempa/tsunami, gerakan tanah) dan mendukung pertanyaan lanjutan cukup dengan membalas angka `1`, `2`, atau `3`.

#### 2.3. Pengaturan 13 Bahasa Daerah (`/bahasa`)
<img src="docs/Img/Screenshot_20261212_051127_WhatsApp.jpg" alt="Pengaturan Bahasa Daerah" width="250" />

Menampilkan mode deteksi otomatis (`/bahasa auto`) dan daftar 13 bahasa daerah Indonesia yang didukung.

#### 2.4. Voice Note Ramah Tunanetra (Teks + Audio Balasan)
<img src="docs/Img/WA_VoiceNote_Preview.png" alt="Balasan Teks dan Voice Note LAVA" width="250" />

Mentranskripsi rekaman suara pengguna (contoh: *"Status Gunung Anak Krakatau"*) dan membalas otomatis dengan teks laporan resmi PVMBG sekaligus audio Voice Note. [Tonton rekaman layar Voice Note (`.mp4`)](docs/Img/Screen_Recording_20261212_051402_WhatsApp.mp4).

#### 2.5. Tanya Isi Dokumen Knowledge Base (`/doc`)
<img src="docs/Img/Screenshot_20261212_052051_WhatsApp.jpg" alt="Tanya Dokumen dengan /doc" width="240" />

Menggunakan `/doc <pertanyaan>` untuk memperoleh jawaban terstruktur dari dokumen Knowledge Base lengkap dengan nama dokumen dan nomor halaman.

#### 2.6. Pendaftaran Lokasi & Peringatan Otomatis (`Share Location` → `Setuju`)
<img src="docs/Img/Screenshot_20261212_051444_WhatsApp.jpg" alt="Cek Kerentanan Lokasi dan Permintaan Persetujuan" width="220" /> <img src="docs/Img/Screenshot_20261212_051540_WhatsApp.jpg" alt="Konfirmasi Persetujuan Setuju" width="250" />

Kirim lokasi via Lampiran → Lokasi untuk melihat profil kerentanan geologi & gunung terdekat, lalu balas `Setuju` agar peringatan bencana otomatis aktif untuk wilayah Anda.

#### 2.7. Laporan Masyarakat (`/laporan`)
<img src="docs/Img/Screenshot_20261212_051639_WhatsApp.jpg" alt="Alur Laporan Masyarakat" width="220" />

Formulir 3 langkah (`/laporan`) bagi warga untuk melaporkan kejadian bencana beserta koordinat langsung ke Panel Admin Web.

#### 2.8. Autentikasi Admin WhatsApp (`/login` → `/wa-verify`)
<img src="docs/Img/WA_LoginAdmin.jpg" alt="Alur Login Admin di WhatsApp" width="540" />

<img src="docs/Img/VerifAdminWa%7Badmin%7D.png" alt="Halaman Verifikasi Kata Sandi Admin WhatsApp" width="560" /> <img src="docs/Img/VerifBerhasil.png" alt="Konfirmasi Verifikasi Admin WhatsApp Berhasil" width="560" />

Admin mengirim `/login` dan email terdaftar, memverifikasi kata sandi pada tautan sekali pakai `/wa-verify` di browser (tanpa kirim sandi di chat WA), hingga sesi aktif 8 jam (WIB) dan siap mengunggah dokumen lewat WhatsApp.

</details>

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

Selain Bahasa Indonesia (`id`) dan deteksi otomatis (`auto`), LAVA mendukung **13 bahasa daerah Indonesia** (Jawa, Sunda, Palembang, Minangkabau, Banjar, Bali, Madura, Batak Toba, Aceh, Makassar, Betawi, Sasak, dan Bugis). Pada pengujian multi-turn 39 giliran, LAVA mencatat **100,0%** ketepatan deteksi dan kontinuitas bahasa serta **99,1%** pemahaman intent dan alur pertanyaan lanjutan, dengan fallback aman ke Bahasa Indonesia resmi (`🌐`) bila verifikasi terjemahan ketat belum terpenuhi.

Rincian lengkap bahasa daerah yang tersedia dan belum tersedia, metode pengujian multi-turn, tabel skor per bahasa, temuan utama, serta perintah menjalankan ulang benchmark dipisahkan ke [Kemampuan Bahasa Daerah dan Hasil Pengujian](docs/BAHASA_DAERAH.md).

## Mulai di sini

Kami menyarankan menginstal dan menjalankan LAVA menggunakan **AI coding agent** (Antigravity, Codex, Cursor, Claude Code, GitHub Copilot, atau Gemini CLI) dengan mengikuti panduan [`AGENTS.md`](AGENTS.md) atau menonton [Video Panduan Instalasi](https://drive.google.com/file/d/1B142wdWiqvR9-bfVvYV8jITMUSw0kQpE/view?usp=sharing). Cukup buka repositori ini di editor AI Anda lalu minta agen menyiapkan dan menjalankan LAVA agar konfigurasi `.env`, Docker Compose, pembuatan API key Groq, pembuatan instance Evolution API, serta penautan WhatsApp dipandu langkah demi langkah secara aman.

Jika ingin melakukan instalasi secara manual, ikuti urutan berikut:

1. [Jalankan LAVA](docs/CARA_MENJALANKAN.md) dengan Docker Compose, masuk ke dashboard admin, dan tautkan WhatsApp.
2. [Baca Panduan Penggunaan (User Guide)](docs/USER_GUIDE.md) untuk langkah lengkap penggunaan Panel Admin Web, Knowledge Base & garis merah, Chatbot WhatsApp (`/doc`, Voice Note, bahasa daerah, lokasi, `/laporan`), hingga admin WhatsApp (`/login`).
3. [Pasang API key Groq](docs/PANDUAN_GROQ.md) lewat `backend/.env` atau dashboard admin untuk chat AI dan transkripsi pesan suara.
4. [Uji chatbot](https://docs.google.com/document/d/1On3wR1jUIth_H9IV6uPTzRUGbB7eFFvZr83_X9mHbk0/edit?pli=1&tab=t.0) menggunakan skenario dan hasil yang diharapkan (termasuk 13 file uji dokumen di [`docs/Test-RAG/`](docs/Test-RAG/)). Untuk mencoba tanpa mengirim pesan WhatsApp, buka [panduan uji lewat Swagger](docs/CARA_MENJALANKAN.md#coba-chatbot-tanpa-mengirim-whatsapp) dan mulai dengan **Authorize**.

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
| Database | 🐘 PostgreSQL | `15` | [postgresql.org](https://www.postgresql.org/) | PostgreSQL License | Penyimpanan sesi, lokasi opt-in, laporan warga, peringatan, token MAGMA, konfigurasi admin, dokumen/chunk/embedding RAG, sesi admin WA, dan audit log. |
| RAG Parsing PDF | 📄 pypdf & pdfplumber | `7.3.1` / `0.11.11` | [PyPI: pypdf](https://pypi.org/project/pypdf/) · [pdfplumber](https://pypi.org/project/pdfplumber/) | BSD-3-Clause / MIT | Validasi isi PDF (enkripsi, scan/gambar, integritas) serta ekstraksi teks dan koordinat *bounding box* per baris/kata. |
| RAG Parsing DOCX | 📝 python-docx | `1.2.0` | [PyPI: python-docx](https://pypi.org/project/python-docx/) | MIT | Validasi dan ekstraksi paragraf/tabel pada dokumen Microsoft Word (`.docx`). |
| RAG Retrieval | 🔍 rank-bm25 | `0.2.2` | [PyPI: rank-bm25](https://pypi.org/project/rank-bm25/) | Apache-2.0 | Pencarian leksikal BM25 yang digabungkan dengan kemiripan kosinus vektor embedding (hybrid RAG retrieval). |
| Pratinjau PDF | 🖼️ pdfjs-dist | `6.5.438` | [npm: pdfjs-dist](https://www.npmjs.com/package/pdfjs-dist) | Apache-2.0 | Merender halaman PDF asli pada dashboard admin untuk overlay penanda teks garis merah interaktif pada segala tingkat zoom. |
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
- **Validasi masukan, media suara, dan dokumen RAG.** Seluruh unggahan audio/voice note (maks. 10 MB) melewati allowlist MIME, validasi base64, dan anti-spoofing *magic bytes*. Seluruh unggahan dokumen Knowledge Base (PDF, DOCX, TXT, MD; maks. 10 MB) melewati validasi berbasis **isi dokumen** (menolak berkas kosong, PDF hasil scan tanpa teks, dokumen berisi gambar saja, dokumen rusak, terenkripsi, format tidak didukung, serta duplikat SHA-256 lintas Web & WhatsApp). Masukan teks (maks. 4.000 karakter), koordinat, parameter admin, dan URL webhook divalidasi dengan Pydantic v2, dilengkapi sanitasi anti *prompt-injection* pada konten dokumen RAG.
- **Autentikasi wajib, RBAC admin WhatsApp, dan proteksi brute-force.** Seluruh endpoint `/api/v1/admin/*` dan `POST /api/v1/whatsapp/analyze` mewajibkan Bearer token (JWT Admin atau `MS_KEY`); pendaftaran admin baru mewajibkan JWT Admin aktif; login admin dilindungi pembatasan percobaan gagal (HTTP `429`). Autentikasi admin WhatsApp (`/login`) memakai akun admin yang sama melalui **tautan verifikasi HTTPS sekali pakai** (`/wa-verify`, token hash SHA-256, masa berlaku terbatas, kata sandi tidak pernah dikirim di chat WhatsApp), memeriksa status aktif akun admin secara langsung, mendukung idempotensi webhook, dan mencatat jejak audit (`admin_audit_logs`).
- **Hasil pemindaian kerentanan dependensi (12 Desember 2026):**
  - **Backend (`pip-audit`):** **0 kerentanan** pada 70 paket Python terpasang (termasuk seluruh pustaka RAG: `pypdf`, `pdfplumber`, `python-docx`, `rank-bm25`; setelah pembaruan `pip 26.3.1`, `setuptools 84.2.1`, dan penghapusan `deep-translator` `PYSEC-2022-252`).
  - **Frontend (`npm audit`):** **0 kerentanan** pada 528 dependensi (`122` produksi termasuk `pdfjs-dist 6.5.438`, `394` pengembangan).
  - **Pengujian otomatis:** **159/159** tes backend lulus (termasuk [`backend/tests/test_security.py`](backend/tests/test_security.py) dan [`backend/tests/test_rag_and_wa_admin.py`](backend/tests/test_rag_and_wa_admin.py)) dan **13/13** tes frontend lulus (0 galat TypeScript).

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
- [`docs/`](docs/) menyimpan [slide presentasi (`.pptx`)](docs/LAVA_Pitch_Deck_Hackathon_2026.pptx) dan [versi PDF](docs/LAVA_Pitch_Deck_Hackathon_2026.pdf), [panduan penggunaan (User Guide)](docs/USER_GUIDE.md), [kemampuan 13 bahasa daerah & hasil pengujian](docs/BAHASA_DAERAH.md), [dokumen keamanan & hasil audit](docs/SECURITY.md), [panduan menjalankan](docs/CARA_MENJALANKAN.md), [dokumen uji RAG](docs/Test-RAG/), [diagram alur sistem](docs/Alur%20Sistem%20Keseluruhan.png), dan [diagram per fitur](docs/flowcharts/).
- [`docker-compose.yml`](docker-compose.yml) mendefinisikan layanan, port, jaringan, dan volume.
- [`AGENTS.md`](AGENTS.md) berisi panduan operasional standar bagi AI coding agent (setup Docker, pembuatan instance Evolution API, pemasangan API key Groq, aturan keamanan, dan perintah pengujian).

## Rencana keberlanjutan

Pengujian LAVA masih berlangsung. Dampak terhadap pemahaman warga belum diukur. Setelah hackathon, tim merencanakan empat langkah berikut.

- **Menjaga kesesuaian dengan MAGMA.** Pengelola backend akan memantau masa berlaku akses dan perubahan format data. Setiap kali integrasi berubah, QA akan mencocokkan status, tanggal, dan rekomendasi dalam balasan dengan laporan resmi yang sama.
- **Mengelola kuota AI.** Pengelola chatbot akan meninjau pemakaian token dan kegagalan layanan di dashboard setiap bulan sebagai dasar penyesuaian anggaran atau pemilihan penyedia cadangan.
- **Menguji pemahaman bahasa daerah.** Tim riset dan QA akan meminta penutur Sunda dan Jawa menyebutkan kembali tindakan dan lokasi yang dimaksud setelah membaca atau mendengar jawaban LAVA. Hasilnya akan dipakai untuk memperbaiki istilah keselamatan sebelum memperluas dukungan bahasa.
- **Memperluas sumber data dengan integrasi API resmi BMKG.** Ke depannya, tim berencana mengintegrasikan data terbuka BMKG (gempa bumi *real-time* terkini, peringatan dini tsunami, prakiraan cuaca ekstrem, dan peringatan cuaca berbasis lokasi) untuk melengkapi data geologi PVMBG dari MAGMA Indonesia. Dengan atribusi sumber yang terpisah dan jelas untuk tiap instansi, masyarakat dapat mengakses informasi kebencanaan geologi maupun cuaca/iklim secara lebih lengkap melalui satu kanal WhatsApp.

Pembagian tanggung jawab dan cara evaluasi dijelaskan di [bagian G project plan](https://docs.google.com/document/d/1bgxa3r0NJoCdaTehCjqQybehDrG8f3Fw7OTmEzjk_9g/edit?tab=t.0#heading=h.1cmtqc6o33pe).

## Dokumen proyek

- [Deploy ke Railway](docs/DEPLOY_RAILWAY.md) untuk pengaturan service, volume, jaringan privat, dan verifikasi WhatsApp.
- **Video & Presentasi:** [Video Demo Final (Google Drive)](https://drive.google.com/file/d/1sJ56xw4jo2CM96yBwWqOmksKFawtS_5f/view?usp=sharing) · [Video Panduan Instalasi (Google Drive)](https://drive.google.com/file/d/1B142wdWiqvR9-bfVvYV8jITMUSw0kQpE/view?usp=sharing) · [Pitch Deck PowerPoint (`.pptx`)](docs/LAVA_Pitch_Deck_Hackathon_2026.pptx) · [Pitch Deck PDF](docs/LAVA_Pitch_Deck_Hackathon_2026.pdf).
- [User Guide (Google Docs)](https://docs.google.com/document/d/1Rf3o6DkxIOxA4_0YzC_ypXyb4ASplJI0vabrWOcEAAA/edit) · [Versi Markdown di repo](docs/USER_GUIDE.md) untuk panduan lengkap Panel Admin Web, Knowledge Base & garis merah, Chatbot WhatsApp (`/doc`, Voice Note, bahasa daerah, lokasi, `/laporan`), dan Admin WhatsApp (`/login`).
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
