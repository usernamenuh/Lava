# Kemampuan Bahasa Daerah dan Hasil Pengujian LAVA

Kembali ke [README utama](../README.md).

Selain Bahasa Indonesia (`id`) dan deteksi otomatis (`auto`), LAVA dikonfigurasi untuk **13 bahasa daerah Indonesia**. Agar transparan bagi pengguna dan penilai, dokumen ini merinci status ketersediaan bahasa daerah yang sudah tersedia maupun yang belum tersedia, metode pengujian multi-turn, serta hasil pengujian aktual per bahasa.

## Bahasa daerah yang tersedia dan belum tersedia

| Status ketersediaan | Daftar bahasa daerah | Penjelasan kemampuan saat ini |
| :-- | :-- | :-- |
| **Tersedia (dukungan paling lengkap)** | Jawa (`jv`), Sunda (`su`) | Mendukung deteksi otomatis, perintah `/bahasa`, pemahaman multi-turn (100%), jalur templat lokal untuk laporan standar, model AI, dan cadangan terjemahan HTTPS langsung. |
| **Tersedia sebagian (paham input, balasan AI parsial)** | Palembang (`pal`), Minangkabau (`min`), Banjar (`bjn`) | Mendukung deteksi otomatis, `/bahasa`, dan pemahaman multi-turn (100%). Lokalisasi balasan bergantung pada model AI dan pemeriksa fakta (33,3% sampai 66,7% lolos verifikasi pada uji terbaru). |
| **Tersedia untuk pemahaman input (balasan umumnya fallback Bahasa Indonesia)** | Bali (`ban`), Madura (`mad`), Batak Toba (`bbc`), Aceh (`ace`), Makassar (`mak`), Betawi (`bew`), Sasak (`sas`), Bugis (`bug`) | Sudah terdaftar di deteksi otomatis dan `/bahasa` dengan pemahaman pertanyaan 88,9% sampai 100,0%. Pada uji terbaru, lokalisasi balasan belum lulus verifikasi semantik ketat (0%) sehingga otomatis dikembalikan ke Bahasa Indonesia resmi berpenanda `🌐` demi menjaga akurasi keselamatan. |
| **Belum tersedia** | Bahasa daerah Indonesia lain di luar 13 bahasa di atas, antara lain: Lampung, Melayu daerah (Riau, Jambi, Bangka, Manado, Ambon, Papua), Dayak, Toraja, Gorontalo, Mandar, Nias, Batak selain Toba (Karo, Mandailing, Simalungun), Bima/Sumbawa, bahasa daerah NTT (Flores/Timor), serta bahasa daerah Maluku dan Papua | Belum memiliki penanda deteksi otomatis, glosarium, templat, maupun opsi perintah `/bahasa`. Pesan dalam bahasa yang belum tersedia akan diproses sebagai Bahasa Indonesia. |

## Metode pengujian multi-turn

Untuk mengukur seberapa tepat LAVA memahami bahasa daerah dalam percakapan berlanjut, kami menjalankan skrip uji langsung [`backend/scripts/benchmark_regional_languages.py`](../backend/scripts/benchmark_regional_languages.py) melalui endpoint `POST /api/v1/whatsapp/analyze` terhadap backend, API MAGMA, dan provider Groq aktif (`qwen/qwen3.8-27b` dengan cadangan `openai/gpt-oss-120b`) pada **12 Desember 2026**.

Setiap bahasa daerah diuji dalam **3 giliran berurutan** pada sesi terpisah (**total 39 giliran dan 156 pemeriksaan**):

1. **Giliran 1 (pertanyaan awal bahasa daerah):** pengguna menanyakan status gunung api secara alami dalam bahasa daerah tanpa perintah `/bahasa`. Diukur: deteksi otomatis kode bahasa, ketepatan intent dan fakta MAGMA tanpa kebocoran token placeholder, munculnya menu pertanyaan lanjutan (`1`/`2`/`3`), dan keberhasilan lokalisasi jawaban.
2. **Giliran 2 (memilih pertanyaan lanjutan):** pengguna membalas angka `2` untuk menjalankan opsi lanjutan yang ditawarkan pada Giliran 1. Diukur: kontinuitas bahasa daerah (tidak kembali ke Bahasa Indonesia), ketepatan eksekusi opsi lanjutan, tidak mengulang topik yang baru dijawab, dan lokalisasi balasan.
3. **Giliran 3 (lanjut bertanya topik baru dalam bahasa daerah yang sama):** pengguna mengajukan pertanyaan baru yang memakai kosakata kebencanaan daerah (misalnya *lindhu*, *lini*, *linuh*, *geumpa*, *malatuih*, atau kelayakan pendakian). Diukur: deteksi bahasa, ketepatan terjemahan dan routing ke data MAGMA, menu lanjutan baru, dan lokalisasi balasan.

## Hasil pengujian per bahasa daerah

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

## Temuan penting dari pengujian

- **Pemahaman dan kontinuitas percakapan sangat tinggi (100,0% deteksi dan 99,1% pemahaman + alur lanjutan).** Setelah penambahan penjaga kata ambigu *kaba* (agar *“Baa kaba”* Minangkabau tidak bentrok dengan *Gunung Kaba*) dan glosarium bencana daerah (*lindhu*, *lini*, *linuh*, *gampo*, *geumpa*, *malatuih*, *mbledhos*, *bitu*, *urug*), 12 dari 13 bahasa mencapai **100,0% (9/9)** untuk deteksi otomatis, pemahaman pertanyaan awal, eksekusi opsi lanjutan (`2`), serta pemahaman pertanyaan lanjutan baru.
- **Lokalisasi balasan ketat demi keselamatan (20,5% lolos verifikasi penuh).** Setiap balasan panjang harus mempertahankan urutan fakta (`LAVA_FACT` dan `VOLCANO_ENTITY`) pada tiap baris serta lulus pemeriksaan semantik model pemeriksa. Bahasa Jawa (100,0%), Palembang (66,7%), Sunda (33,3%), Minangkabau (33,3%), dan Banjar (33,3%) lolos verifikasi penuh pada pengujian ini. Untuk bahasa berdaya rendah yang belum lulus pemeriksaan semantik model atau saat kuota token Groq (8.000 token/menit) padat, LAVA sengaja mengembalikan balasan Bahasa Indonesia resmi dengan penanda `🌐 Bahasa Indonesia (Balasan ... dialihkan sementara demi akurasi keselamatan)` agar angka, jarak bahaya, dan larangan PVMBG tidak berubah makna.
- **Cakupan cadangan terjemahan.** Cadangan terjemahan HTTPS langsung (tanpa paket `deep-translator` yang memiliki advisori kerentanan) dibatasi pada bahasa yang benar-benar didukung (`jv`/`jw` dan `su`) dengan pengiriman berkelompok agar tidak terkena batas permintaan, sedangkan 11 bahasa daerah lain mengandalkan model AI utama dan tetap aman kembali ke Bahasa Indonesia resmi bila terjemahan belum terverifikasi.

## Menjalankan ulang pengujian

Untuk menjalankan ulang uji yang sama pada instalasi lokal:

```sh
docker compose exec -T lava-backend python3 - < backend/scripts/benchmark_regional_languages.py
```
