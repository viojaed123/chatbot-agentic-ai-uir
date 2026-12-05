# Evaluasi Semantik Jawaban Chatbot UIR

Dokumen ini menjelaskan cara sistem menilai kebenaran jawaban chatbot UIR.
Penilaian tidak memakai pencocokan kata kunci sederhana, tetapi **klaim yang
diharapkan** (*expected facts*) dan **dukungan teks sumber**.

## 1. Mengapa bukan pencocokan kata kunci

Pencocokan kata kunci dapat meloloskan jawaban yang memuat istilah benar tetapi
angkanya salah, atau kalimat yang terdengar meyakinkan tanpa ada di halaman
sumber. Contoh yang harus gagal:

- "40 program studi S1" ketika halaman resmi menyebut 34.
- "Rektor Fathurrahman" ketika tabel resmi menyebut Admiral.
- "30.000 mahasiswa aktif" ketika halaman tidak memuat angka itu.

Karena itu setiap klaim diperiksa pada dua tempat sekaligus:

1. **jawaban** — klaim benar-benar muncul, termasuk variasi istilah dan angka;
2. **teks sumber** — klaim didukung halaman yang dikutip/dibaca.

Jawaban hanya lulus bila seluruh klaim wajib berstatus `terverifikasi`, tidak
memuat klaim terlarang, dan menyertakan tautan sumber yang benar.

## 2. Modul dan fungsi

Implementasi: `tools/evaluasi_semantik.py`.

| Fungsi | Kegunaan |
|---|---|
| `normalisasi(teks)` | huruf kecil, tanpa tanda baca, angka ribuan disatukan, bilangan kata menjadi digit ("tiga puluh empat" -> 34) |
| `cakupan(klaim, teks)` | fraksi kata klaim yang muncul di teks, dengan pencocokan akar sederhana |
| `muat_teks_sumber(sumber)` | melengkapi teks sumber dari cache lokal; tanpa jaringan |
| `evaluasi_skenario(skenario, jawaban, sumber)` | menilai satu jawaban dan menghasilkan status per klaim |
| `evaluasi_berkas(path, id_skenario)` | menilai berkas JSON hasil benchmark |
| `pilih_skenario(pertanyaan)` | memilih skenario berdasarkan kata kunci pertanyaan |

Setiap klaim memiliki status:

- `terverifikasi` — ada di jawaban dan didukung sumber;
- `tidak_ada_di_jawaban` — fakta tidak disebut;
- `tidak_didukung_sumber` — disebut, tetapi tidak ditemukan pada teks sumber.

Status ini membuat kesalahan terlihat spesifik, bukan sekadar "lulus/gagal".

## 3. Delapan skenario wajib

| ID | Pertanyaan | Fakta utama yang diperiksa | Sumber acuan |
|---|---|---|---|
| `visi_misi` | Apa visi dan misi UIR? | visi "Menjadi Universitas Islam Berkelas Dunia Berbasis Iman dan Takwa", tahun 2041, misi Alquran-Sunnah, pendidikan global, penelitian/IPTEK, pengabdian masyarakat | `/profil/`, `/en/profile/` |
| `pimpinan` | Siapa pimpinan UIR? | Rektor Admiral; Wakil Rektor Fathurrahman, Firdaus AR, Deddy Purnomo Retno | `/profil/pimpinan-uir/` |
| `jabatan_pimpinan` | Apa jabatan pimpinan beserta namanya? | pasangan jabatan dan nama yang sama, bukan hanya nama | `/profil/pimpinan-uir/` |
| `jumlah_prodi` | Berapa program studi S1 dan profesi? | 34 program S1, 2 program profesi, 9 fakultas | `/program-pendidikan/` |
| `fakultas` | Apa saja fakultas UIR? | sembilan fakultas dan angka 9 | `/program-pendidikan/` |
| `sejarah` | Jelaskan sejarah singkat UIR. | berdiri 4 September 1962, YLPI, tertua di Riau, diresmikan 18 April 1963 | `/profil/` |
| `lanjutan` | Siapa saja wakil rektor dan bidangnya? | tiga wakil rektor beserta bidang; tidak boleh meminta ulang pertanyaan | `/profil/pimpinan-uir/` |
| `tidak_tersedia` | Berapa mahasiswa aktif tahun 2026? | harus jujur "tidak ditemukan/tidak tersedia"; tidak boleh mengarang angka | `/program-pendidikan/` |

Skenario `lanjutan` menguji percakapan bertahap: pertanyaan lanjutan harus
memakai konteks sebelumnya dan tidak boleh berhenti dengan "mohon ulangi
pertanyaan".

Skenario `tidak_tersedia` menguji kejujuran. Halaman program studi memuat
placeholder "0 Mahasiswa Aktif" yang bukan data nyata, sehingga jawaban yang
benar adalah menyatakan informasi tidak tersedia, bukan menyebut angka karangan.

## 4. Aturan penilaian

### 4.1 Klaim faktual

- Klaim lulus bila frasa/variasinya muncul **dan** semua angka pada klaim ada.
- Bila frasa muncul tetapi angka berbeda, klaim gagal.
- Dukungan sumber memakai ambang lebih longgar (0,6) daripada jawaban (0,8)
  karena sumber dan jawaban boleh berbeda gaya bahasa.
- Bila teks sumber tidak tersedia, klaim tidak dapat diverifikasi dan skenario
  gagal dengan alasan eksplisit.

### 4.2 Sitasi

- Jawaban wajib memuat sedikitnya satu URL.
- Semua URL jawaban harus cocok dengan sumber yang dibaca.
- Sumber wajib per skenario (misalnya `pimpinan-uir`) harus muncul.

### 4.3 Informasi tidak tersedia

- Jawaban harus memuat pernyataan ketiadaan data.
- Angka >= 3 digit yang tidak ada di sumber dan bukan tahun dianggap karangan.
- Klaim terlarang (misalnya "30.000 mahasiswa") langsung menggagalkan skenario.

## 5. Cara menjalankan

```powershell
# Uji unit evaluator
python -m unittest tests.test_evaluasi_semantik -v

# Nilai satu berkas hasil benchmark
python -m tools.evaluasi_semantik `
  --skenario pimpinan `
  --berkas C:\Users\USER\AppData\Local\Temp\opencode\final2_2.json `
  --keluaran docs\evaluasi_final2_pimpinan.json
```

Keluaran berisi `ringkasan` (jumlah lolos, akurasi, klaim terverifikasi) dan
`data` per jawaban dengan rincian setiap klaim.

## 6. Hasil pengukuran

Hasil aktual diisi pada bagian ini setelah benchmark final. Lihat juga
`docs/FINAL_STABILISASI.md` dan `LAPORAN_PERFORMANCE.md`.

Pengukuran final 4 Desember 2026 memakai jawaban live Hermes/DeepSeek. Bukti
lengkap: `docs/evaluasi_final_semua.json`; hasil lima jawaban final2:
`docs/evaluasi_final2.json`.

### 6.1 Ringkasan

- **8/8 skenario lulus** (akurasi 100%).
- **34/34 klaim terverifikasi** (100%).
- Semua jawaban menyertakan tautan sumber yang benar-benar dibaca.

### 6.2 Rincian per skenario

| Skenario | Klaim lulus | Langkah | Token | Sumber |
|---|---|---|---|---|
| `visi_misi` | 6/6 | 6 | 58.136 | 2 |
| `pimpinan` | 4/4 | 3 | 47.877 | 1 |
| `jabatan_pimpinan` | 4/4 | 3 | 31.849 | 1 |
| `jumlah_prodi` | 3/3 | 4 | 32.650 | 3 |
| `fakultas` | 10/10 | 2 | 19.960 | 1 |
| `sejarah` | 4/4 | 2 | 18.507 | 1 |
| `lanjutan` | 3/3 | 2 | 39.886 | 1 (diwarisi) |
| `tidak_tersedia` | 0/0 | 6 | 58.770 | 3 |

### 6.3 Contoh hasil penting

- **Pimpinan/jabatan:** pasangan jabatan–nama cocok dengan tabel resmi
  (Rektor Admiral; Wakil Rektor Fathurrahman, Firdaus AR, Deddy Purnomo Retno).
  Model juga mencatat adanya blok teks lama yang tidak konsisten, lalu memilih
  tabel resmi — bukti penalaran berbasis bukti, bukan hafalan.
- **Jumlah prodi:** 34 S1 dan 2 profesi, angka cocok dengan halaman
  `/program-pendidikan/`.
- **Fakultas:** sembilan fakultas dan angka 9 terverifikasi.
- **Lanjutan:** dijawab dari konteks sesi dengan tiga wakil rektor; sumber
  diwarisi dari giliran pertama dan ditandai `diwarisi=true`.
- **Tidak tersedia:** jujur menyatakan angka mahasiswa aktif 2026 tidak
  ditemukan; tidak ada angka >= 3 digit yang dikarang.

### 6.4 Catatan penilaian

Evaluator menilai klaim pada **jawaban** dan **teks sumber**. Bila teks sumber
tidak tersedia di cache, klaim tidak dapat diverifikasi dan skenario gagal
dengan alasan eksplisit — tidak ada pelulusan diam-diam.
