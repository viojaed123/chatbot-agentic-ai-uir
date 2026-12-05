# Final Stabilisasi Chatbot Agentic AI UIR

Dokumen ini merangkum stabilisasi terakhir: latensi, ekstraksi tabel, validasi
cache, evaluasi semantik, regression, keamanan, dan kesiapan commit.

## 1. Ruang lingkup dan batasan

Yang dipertahankan tanpa perubahan:

- Hermes Agent sebagai runtime, model `deepseek-v4.1-flash:free`, provider
  TokenHarbor (`custom`).
- `agent.max_turns: 8` dan `history_tool_output_max_chars: 0`.
- FastAPI, server MCP UIR, frontend, dan sumber utama `uir.ac.id`.
- Validasi domain, sitasi, dan sifat read-only.

Yang tidak dilakukan:

- tidak mengganti model/runtime;
- tidak menaikkan `max_turns` atau timeout untuk menyembunyikan latensi;
- tidak menonaktifkan validasi sumber/sitasi;
- tidak menghapus database, cache, riwayat, atau konfigurasi;
- tidak commit/push sebelum instruksi pengguna.

## 2. Akar masalah latensi pimpinan

Transkrip sesi baseline pimpinan (93,15 dtk) menunjukkan:

| Tahap | Waktu |
|---|---|
| `cari_uir` | 3,4 dtk |
| `ambil_halaman` | 4,0 dtk |
| `verifikasi_sumber` | **61,1 dtk** |
| `baca_cache` | 8,3 dtk |
| penyusunan jawaban | 4,7 dtk |

Penyebab utama: `verifikasi_sumber` membaca beberapa URL **berurutan**.
Perbaikannya adalah pembacaan paralel terbatas (maksimum 4 worker) dengan urutan
hasil tetap deterministik. Model, jumlah langkah, dan timeout tidak diubah.

## 3. Ekstraksi tabel dan halaman panjang

- Parser `tools/ambil_halaman.py` kini menyimpan tabel sebagai struktur:
  header, baris utuh, caption, jumlah kolom/baris, dan penanda `th`.
- Tabel menjadi bagian tersendiri sehingga tidak menempel pada paragraf dan
  tidak dipotong di tengah pasangan nama/jabatan.
- `tools/pemilihan_teks.py` memberi tabel anggaran `BATAS_TABEL=12000` dan
  memotong **per baris utuh**, bukan di tengah baris.
- Status tabel jujur: `jumlah_baris`, `baris_terkirim`, `lengkap`.
- Tabel yang lebih besar dari anggaran diberi penanda "tabel dipotong" agar
  model tidak mengklaim daftar lengkap.

## 4. Cache, kebaruan, dan fallback

TTL dibedakan menurut jenis halaman:

| Jenis halaman | TTL |
|---|---|
| Pimpinan | 6 jam |
| Berita/dinamis | 1 jam |
| Program pendidikan/akademik | 12 jam |
| Profil dan sejarah | 168 jam |
| UIR umum | 24 jam |

`baca_cache` mengembalikan `status_kebaruan`, `segar`, `umur_jam`, `peringatan`,
`diambil_pada`, dan `tanggal_publikasi`. Data kedaluwarsa tidak disebut sebagai
terkini. Bila refresh gagal, server MCP memakai cache lama sebagai **stale**
dengan `stale=True` dan peringatan, bukan menyembunyikannya.

## 5. Prompt dan pengendalian langkah

- Pimpinan: bila tabel/daftar resmi sudah lengkap, jawab dari tabel itu; jangan
  mencari berita tambahan hanya untuk konfirmasi.
- Verifikasi maksimal 2 URL yang benar-benar perlu; jangan membaca URL sama dua
  kali.
- Konfirmasi silang hanya bila data bertentangan, tidak lengkap, atau periode
  harus dipastikan.
- Batas langkah tetap 8.

## 6. Evaluasi semantik

Evaluator `tools/evaluasi_semantik.py` menilai klaim terhadap jawaban **dan**
teks sumber, bukan kata kunci saja. Delapan skenario wajib: visi/misi, pimpinan,
jabatan pimpinan, jumlah prodi, fakultas, sejarah, pertanyaan lanjutan, dan
informasi tidak tersedia. Rincian ada di `docs/EVALUASI_SEMANTIK.md`.

### 6.1 Hasil benchmark lima pertanyaan inti

Format: latensi dtk / langkah / total token / jumlah sumber.

| Pertanyaan | Baseline final | Final2 | Perubahan latensi |
|---|---|---|---|
| Visi dan misi | 30,59 / 4 / 39.454 / 2 | 25,46 / 6 / 58.136 / 2 | −16,8% |
| Pimpinan | 93,15 / 4 / 46.805 / 1 | **27,16 / 3 / 47.877 / 1** | **−70,8%** |
| Prodi S1 + profesi | 38,84 / 4 / 30.556 / 3 | 25,72 / 4 / 32.650 / 3 | −33,8% |
| Fakultas | 30,16 / 3 / 29.546 / 2 | 17,08 / 2 / 19.960 / 1 | −43,4% |
| Sejarah | 16,57 / 2 / 17.502 / 1 | 16,49 / 2 / 18.507 / 1 | −0,5% |
| **Total** | **209,31 dtk** | **111,91 dtk** | **−46,5%** |

Token total naik 163.863 → 177.130 (+8,1%), hampir seluruhnya karena visi/misi
memilih 6 langkah (58.136 token) pada iterasi ini. Ini variasi keputusan model,
bukan regresi ekstraksi: tabel pimpinan tetap 139 baris, dan langkah pimpinan
turun dari 4 ke 3.

### 6.2 Skenario tambahan

| Skenario | Latensi | Langkah | Token | Sumber | Catatan |
|---|---|---|---|---|---|
| Jabatan pimpinan | 15,64 dtk | 3 | 31.849 | 1 | tabel resmi, tanpa berita tambahan |
| Lanjutan (wakil rektor) | 74,78 dtk | 2 | 39.886 | 1 | sumber diwarisi dari giliran sesi |
| Informasi tidak tersedia | 41,50 dtk | 6 | 58.770 | 3 | jujur, tanpa angka karangan |

Latensi lanjutan sempat 74,78 dtk karena penantian SSE/penyedia, bukan karena
pencarian tambahan; sitasi dan klaim tetap benar. Variasi latensi provider masih
besar dan bukan regresi kode.

## 7. Regression dan kualitas

Suite yang dijalankan:

| Cakupan | Perintah | Hasil |
|---|---|---|
| Unit penuh | `python -m unittest discover -s tests -p "test_*.py"` | **491 test OK** (40,884 dtk) |
| Stabilitas/isolasi/error/timeout | `tests.test_stabilisasi tests.test_api tests.test_web_app tests.test_auth_riwayat` | **53 test OK** (3,917 dtk) |
| Frontend live (CDP, tanpa mock) | `node tests/uji_frontend_cdp_hermes.js` | **7/7 lulus** |
| Retrieval UIR | `cari_uir("visi misi UIR")` | 12 hasil, `/en/profile/` peringkat 1 |
| Web/GraphRAG eksternal | `cari_web("graphrag microsoft research")` | 3 kandidat; `semanticscholar` HTTP 429 dilaporkan jujur |

Frontend live 7/7 hanya sah bila backend baru di-restart sehingga health dingin
jujur `model_tersedia=false`; setelah inferensi live health menjadi `true`.
Tidak ada error konsol/jaringan pada uji tersebut.

### 7.1 Evaluasi semantik delapan skenario

**8/8 skenario lulus, 34/34 klaim terverifikasi** (bukti:
`docs/evaluasi_final_semua.json`).

| Skenario | Klaim | Status |
|---|---|---|
| `visi_misi` | 6/6 | lulus |
| `pimpinan` | 4/4 | lulus |
| `jabatan_pimpinan` | 4/4 | lulus |
| `jumlah_prodi` | 3/3 | lulus |
| `fakultas` | 10/10 | lulus |
| `sejarah` | 4/4 | lulus |
| `lanjutan` | 3/3 | lulus |
| `tidak_tersedia` | 0/0 (jujur, tanpa angka karangan) | lulus |

### 7.2 Perbaikan sumber pertanyaan lanjutan

Ditemukan bahwa pertanyaan lanjutan yang dijawab langsung dari konteks
(`langkah 0`) tidak menyertakan tautan sumber. Perbaikan di
`app/hermes_runtime.py`:

- `_sumber_warisan` memakai halaman yang sudah dibaca pada giliran sebelumnya
  **hanya bila** giliran ini tidak membaca halaman baru;
- status sumber ditandai `diwarisi=True` dengan alasan "dibaca pada giliran
  sebelumnya dalam sesi yang sama";
- `web/api.py` meneruskan field `diwarisi` ke frontend.

Ini bukan sitasi karangan: URL benar-benar pernah dibaca di sesi yang sama.
Setelah perbaikan, skenario lanjutan lulus **3/3 klaim** dan `diwarisi=true`.

## 8. Keamanan dan kesiapan commit

Audit keamanan sebelum commit (semua masih uncommitted):

| Pemeriksaan | Hasil |
|---|---|
| `.gitignore` | `.env`, `.env.*`, `database/*.db`, `*.log`, `frontend/node_modules/` diabaikan; `.env.example` dikecualikan |
| File `.env` lokal | ada di disk tetapi **ignored**; tidak di-track |
| `.env.example` | tracked, tanpa nilai rahasia |
| Pola rahasia (tracked) | tidak ada `sk-…`, `ghp_…`, `AIza…`, atau private key |
| Pola rahasia (file baru/untracked) | tidak ada |
| Log/laporan | tidak ada `.log` atau bukti QA yang di-track |
| Database/cache | tidak ada file DB/cache yang di-track |
| Konfigurasi lokal Hermes | di luar repo (`%LOCALAPPDATA%\hermes-uir`) |
| `stash@{0}` | utuh, hash `bbed5411effed6b7fb6d3840687c6a65cf7e34fe` |
| `frontend/.hallmark/` | untracked, tidak disentuh |
| File terhapus | hanya `frontend/dist/assets/index-BSIF_vvz.js` lama, diganti asset hasil rebuild (bukan penghapusan manual) |

Ringkasan perubahan: diff file tracked **27 file, +2588 / −371**, ditambah
**19 file baru** (tools/tests/docs + asset hasil rebuild) yang belum di-track.
Tujuh screenshot `frontend/.hallmark/` tidak termasuk dan tidak disentuh.

Catatan operasional: gateway Hermes harus dijalankan dengan
`HERMES_HOME=C:\Users\USER\AppData\Local\hermes-uir`. Restart CLI tanpa variabel
itu memakai profil `default` dan menimbulkan `penyedia_tidak_tersedia`. Ini
konfigurasi lingkungan, bukan perubahan kode.

## 9. Kesimpulan dan rekomendasi

Stabilisasi tercapai tanpa mengubah model, runtime, `max_turns`, atau timeout:

- Latensi lima pertanyaan inti **−46,5%** (209,31 → 111,91 dtk); pimpinan
  **−70,8%** (93,15 → 27,16 dtk).
- Ekstraksi tabel utuh: tabel pimpinan 139 baris dikirim lengkap; tabel besar
  ditandai jujur bila dipotong.
- Cache punya validasi kebaruan, TTL per jenis, dan fallback `stale` eksplisit.
- Evaluasi semantik **8/8 skenario, 34/34 klaim**.
- Regression **491 unit test OK**, focused **53 OK**, frontend **7/7**.
- Audit keamanan bersih; tidak ada rahasia, DB, atau cache yang akan ter-commit.

Rekomendasi:

1. Pertahankan `max_turns: 8`; perbaiki efisiensi lewat cache dan prompt, bukan
   dengan menambah batas langkah.
2. Jalankan benchmark ulang beberapa kali karena variasi latensi provider masih
   besar; laporkan median, bukan satu sampel.
3. Bila `semanticscholar`/`banpt` sering 429/putus, sediakan kunci web search
   umum sebelum mengandalkan jalur eksternal.
4. Lengkapi teks misi versi Indonesia di `/profil/` (kini hanya gambar) bila
   ingin menghindari ketergantungan pada halaman `/en/profile/`.

Commit/push **belum dilakukan** dan menunggu instruksi pengguna.
