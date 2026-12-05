# Audit Ekstraksi Halaman UIR

Tanggal audit: 3 Desember 2026.
Ruang lingkup: ekstraksi isi halaman `uir.ac.id` oleh tool MCP UIR
(`cari_uir`, `ambil_halaman`, `baca_cache`, `verifikasi_sumber`) yang dipakai
Hermes Agent. Model, runtime, dan `max_turns` tidak diubah.

## 1. Tujuan

Memastikan chatbot mengambil **isi yang benar dan lengkap** dari situs resmi
UIR, bukan sekadar cuplikan pendek atau menu navigasi. Audit ini tidak menilai
kebenaran fakta di luar halaman yang dibaca; fokusnya adalah apakah teks yang
relevan benar-benar sampai ke model.

## 2. Akar masalah yang ditemukan

### 2.1 Pemotongan teks buta pada batas 3.000 karakter

Ekstraksi lama memotong halaman dengan `_potong(teks, batas=3000)`. Pada
halaman panjang, bagian yang paling dibutuhkan sering berada setelah karakter
ke-3.000 sehingga hilang sebelum sampai ke model.

Bukti pengukuran:

| Halaman | Panjang teks | Temuan |
|---|---:|---|
| `https://uir.ac.id/profil/` | 4.923 karakter | Kata "misi" tidak muncul sama sekali; yang terbaca hanya visi dan sambutan. |
| `https://uir.ac.id/en/profile/` | sekitar 3.717 karakter bagian misi | Tujuh butir misi lengkap tersedia. |
| `https://uir.ac.id/profil/pimpinan-uir/` | 11.794 karakter | Daftar pimpinan terpotong bila hanya 3.000 karakter diambil. |
| `https://uir.ac.id/program-pendidikan/` | 4.256 karakter | Tabel program studi dan fakultas berada di luar batas potong lama. |

### 2.2 Parser tidak sadar bagian (section-aware)

`_EkstraktorHTML` lama menggabungkan seluruh teks datar. Akibatnya:

- menu navigasi, header, dan footer ikut terkirim sebagai "isi";
- judul bagian tidak dikenali sehingga model kehilangan konteks;
- bagian identik (mis. blok Rektor lama dan baru) terkirim berulang;
- judul semu panjang ala Elementor dianggap judul, padahal isinya paragraf.

### 2.3 Pencarian tidak menunjuk halaman kanonik

`cari_uir("visi misi UIR")` mengembalikan berita debat visi-misi, bukan
halaman profil resmi. Halaman Indonesia `/profil/` juga tidak memuat teks
misi (hanya gambar), sedangkan versi Inggris `/en/profile/` memuatnya. Tanpa
prioritas halaman kanonik, model membaca berita dan gagal menemukan misi.

## 3. Perbaikan yang diterapkan

| Komponen | Perubahan | Alasan |
|---|---|---|
| `tools/ambil_halaman.py` | Parser sadar heading; membuang menu/footer (`elementor-location-footer`, header); judul >140 karakter diperlakukan sebagai isi; deduplikasi bagian; **tabel disimpan sebagai struktur** (header, baris utuh, caption, jumlah baris/kolom, `header_dari_th`); menyimpan `teks_lengkap`, `bagian`, `jumlah_bagian`, `panjang_mentah`. | Isi nyata dan tabel tersedia utuh serta terstruktur. |
| `tools/pemilihan_teks.py` | Tokenisasi, sinonim, skor bagian, outline, deduplikasi, ambang skor `>=3`, anggaran karakter; **tabel jadi bagian sendiri** dengan `BATAS_TABEL=12000` dan dipotong **per baris utuh**; metadata `jumlah_baris`, `baris_terkirim`, `lengkap`. | Mengirim bagian relevan; tabel besar tidak terpotong di tengah pasangan nama/jabatan. |
| `tools/baca_cache.py` | Menyimpan `teks_lengkap` dan metadata bagian; dapat membaca kembali `bagian`. | Pemilihan tetap bisa dilakukan saat cache-hit. |
| `tools/cari_uir.py` | Normalisasi visi/misi, sitemap visi/misi/vision/mission, bonus halaman kanonik `/en/profile/`, pimpinan, program-pendidikan, sejarah. | Halaman resmi yang tepat masuk peringkat atas. |
| `tools/verifikasi_sumber.py` | Kutipan jendela beberapa kalimat (1 kalimat kiri, 8 kanan, maksimum 900 karakter). | Daftar butir misi ikut terbaca, bukan satu kalimat terpotong. |
| `mcp_uir_server.py` | `ambil_halaman` cache-first + auto-save cache + pemilihan bagian; `BATAS_HALAMAN=7000`; deskripsi tool diperbarui. | Menghilangkan langkah `baca_cache` saat cache valid dan memangkas token. |
| `app/hermes_runtime.py` | Sanitasi bagian `Sumber` hanya dari URL yang benar-benar terbaca; URL tanpa skema tetap dikenali. | Tidak ada sitasi ke halaman yang tidak dibaca. |

## 4. Hasil ekstraksi lima pertanyaan wajib

Diukur lewat backend uji (port 8021) dan Hermes/DeepSeek live. Jawaban lengkap
tersimpan pada `uji_sitasi2_*.json` di folder sementara pengujian.

| Pertanyaan | Bukti isi jawaban | Langkah | Detik | Token | Sumber |
|---|---|---:|---:|---:|---|
| Visi dan misi UIR | Visi "Menjadi Universitas Islam Berkelas Dunia Berbasis Iman dan Takwa"; tujuh butir misi lengkap dari `/en/profile/`. | 3 | 26,75 | 36.911 | 2 |
| Pimpinan UIR | Rektor Assoc. Prof. Dr. Admiral, S.H., M.H. dan seluruh wakil rektor dari tabel pimpinan. | 5 | 95,17 | 63.221 | 2 |
| Jumlah prodi S1 dan profesi | 34 program studi S1 dan 2 program profesi, tersebar di 9 fakultas; konsisten dengan tabel akreditasi. | 3 | 24,46 | 20.331 | 2 |
| Fakultas UIR | Sembilan fakultas + Pascasarjana, ditambah catatan Fakultas Kedokteran Gigi dari berita resmi. | 3 | 22,86 | 27.452 | 2 |
| Sejarah UIR | Berdiri 4 September 1962, diresmikan 18 April 1963, di bawah YLPI Riau. | 2 | 18,57 | 18.160 | 1 |

Semua jawaban menyertakan bagian `Sumber:` berisi URL `https://uir.ac.id/...`
yang benar-benar dibaca. Tidak ada URL tak terbaca yang lolos ke bagian
`Sumber` setelah sanitasi.

### 4.1 Hasil final 4 Desember 2026 (`final2`)

Setelah tabel menjadi bagian tersendiri dan cache menyimpan tabel utuh, hasil
lima pertanyaan inti berubah menjadi:

| Pertanyaan | Langkah | Detik | Token | Sumber |
|---|---:|---:|---:|---:|
| Visi dan misi UIR | 6 | 25,46 | 58.136 | 2 |
| Pimpinan UIR | 3 | 27,16 | 47.877 | 1 |
| Jumlah prodi S1 dan profesi | 4 | 25,72 | 32.650 | 3 |
| Fakultas UIR | 2 | 17,08 | 19.960 | 1 |
| Sejarah UIR | 2 | 16,49 | 18.507 | 1 |

Perubahan paling penting ada pada **pimpinan**: 93,15 -> 27,16 dtk (−70,8%),
langkah 4 -> 3, karena tabel resmi pimpinan (139 baris) kini dikirim utuh dan
tidak perlu berita tambahan untuk konfirmasi. Rincian lengkap ada di
`docs/FINAL_STABILISASI.md` dan `docs/OPTIMASI_TOKEN_LATENSI.md`.

## 5. Verifikasi cache-first dan pemilihan bagian

Pemeriksaan langsung pada wrapper MCP (setelah backend restart):

| Halaman | `dari_cache` | Cakupan | Panjang terpilih | Bukti kunci |
|---|---|---|---:|---|
| `/en/profile/` | `True` | `terpilih` | 744 | "world class", misi |
| `/profil/pimpinan-uir/` | `True` | `sebagian` | 6.961 | "Admiral" |
| `/program-pendidikan/` | `True` | `terpilih` | 1.992 | "34" |

Cache-hit mengembalikan `dari_cache=True` tanpa permintaan jaringan, sehingga
satu langkah `baca_cache` tidak lagi diperlukan saat cache masih valid.

Setelah perbaikan tabel, pemeriksaan langsung cache pimpinan menunjukkan:

| Halaman | Tabel | Baris | Karakter | `header_dari_th` |
|---|---|---:|---:|---|
| `/profil/pimpinan-uir/` | "Daftar Pimpinan Di Lingkungan Universitas Islam Riau" | 139 | 8.041 | `False` |

Tabel kini menjadi satu bagian `jenis=tabel` sendiri dengan header
`JABATAN | NAMA`, bukan menempel pada paragraf. Ini yang membuat jawaban
pimpinan bisa langsung dari tabel resmi tanpa berita tambahan.

## 6. Batasan yang tersisa

1. **Misi versi Indonesia hanya gambar.** Teks misi diambil dari
   `/en/profile/` (bahasa Inggris). Jawaban menyebutkan hal ini secara jujur.
2. **Halaman katalog bertanggal lama.** `/program-pendidikan/` bertanggal 2021,
   sehingga jumlah prodi/fakultas terbaru bisa berbeda. Jawaban menambahkan
   catatan dan sumber berita terbaru bila ada.
3. **Pimpinan punya dua versi.** Halaman memuat blok lama dan tabel baru;
   model diminta menjelaskan ketidakpastian, bukan memilih diam-diam.
4. **Pemilihan bagian bisa terpotong.** Tabel mendapat anggaran
   `BATAS_TABEL=12000` dan dipotong per baris utuh; tabel pimpinan (8.041
   karakter) kini dikirim lengkap. Untuk tabel yang lebih besar, metadata
   `jumlah_baris`/`baris_terkirim`/`lengkap` mencegah klaim "daftar lengkap"
   yang keliru.
5. **Ekstraksi bukan verifikasi fakta.** Yang dijamin adalah isi halaman
   terbaca dan URL sumber benar; kebenaran semantik tetap bergantung pada
   halaman resmi.

## 7. Cara mereproduksi

```powershell
# Uji unit ekstraksi dan pemilihan
python -m unittest tests.test_ambil_halaman tests.test_pemilihan_teks `
  tests.test_baca_cache tests.test_baca_cache_web tests.test_cari_uir `
  tests.test_verifikasi_sumber tests.test_mcp_uir_server

# Cek cache-first dan pemilihan bagian
python -c "import json,mcp_uir_server as s; print(json.loads(s.ambil_halaman_tool('https://uir.ac.id/en/profile/', kata_kunci='visi misi'))['potongan'][:300])"
```
