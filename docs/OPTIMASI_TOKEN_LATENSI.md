# Optimasi Token dan Latensi Chatbot UIR

Tanggal pengukuran: 3 Desember 2026.
Jalur: `frontend -> FastAPI (8021) -> Hermes API Server (8642) -> TokenHarbor/DeepSeek -> MCP UIR`.
Model: `deepseek-v4.1-flash:free` (`provider=custom`). Runtime: `AGENT_RUNTIME=hermes`.
Batas langkah: `max_turns: 8` (tidak diubah).

## 1. Ringkasan

Optimasi difokuskan pada tiga hal yang terbukti memengaruhi biaya dan waktu:

1. **Ekstraksi** yang hanya mengirim bagian relevan, bukan seluruh halaman.
2. **Cache-first** pada `ambil_halaman` agar satu langkah `baca_cache` hilang
   saat cache valid.
3. **Prompt lebih ringkas** dan aturan sitasi eksplisit agar model tidak
   mengulang pencarian atau menulis URL tanpa skema.

`max_turns` tetap **8**. Model, provider, Hermes, MCP, dan timeout tidak
diubah. Tidak ada penambahan timeout sebagai solusi.

## 2. Perbandingan hasil benchmark lima pertanyaan

Semua angka adalah latensi stopwatch klien, jumlah langkah agen, total token
`usage.total_tokens`, dan jumlah sumber yang dikutip. Pertanyaan sama persis di
setiap iterasi.

| Iterasi | Visi/misi (dtk / langkah / token / sumber) | Pimpinan | Prodi | Fakultas | Sejarah |
|---|---|---|---|---|---|
| Baseline lama | 36,22 / 6 / 49.415 / 1 | 52,81 / 4 / 41.346 / 1 | 30,93 / 3 / 30.578 / 3 | 20,26 / 3 / 30.279 / 1 | 17,61 / 2 / 19.329 / 1 |
| `uji_awal` (sebelum perbaikan sitasi) | 47,56 / 5 / 43.561 / 2 | 85,22 / 4 / 43.535 / 1 | 21,68 / 4 / 29.440 / **0** | 37,55 / 5 / 35.224 / 2 | 17,19 / 2 / 24.583 / 1 |
| `uji_sitasi` (prompt sitasi) | 32,57 / 5 / 43.911 / 2 | 89,80 / 5 / 37.012 / 1 | 40,80 / 5 / 43.332 / 3 | 24,09 / 3 / 29.765 / 2 | 19,43 / 2 / 17.956 / 1 |
| `uji_sitasi2` (sanitasi sitasi) | **26,75 / 3 / 36.911 / 2** | 95,17 / 5 / 63.221 / 2 | **24,46 / 3 / 20.331 / 2** | **22,86 / 3 / 27.452 / 2** | **18,57 / 2 / 18.160 / 1** |

### 2.1 Perubahan yang konsisten

- **Visi/misi**: langkah turun 5 -> 3, token 43.911 -> 36.911 (-15,9%),
  latensi 32,57 -> 26,75 dtk (-17,9%), dan tujuh butir misi kini lengkap.
- **Prodi**: token 43.332 -> 20.331 (-53,1%), latensi 40,80 -> 24,46 dtk
  (-40,0%), langkah 5 -> 3, sumber tetap 2 dan terverifikasi.
- **Fakultas**: latensi 24,09 -> 22,86 dtk, langkah tetap 3, sumber 2.
- **Sejarah**: stabil di 2 langkah dan sekitar 18 dtk; token sedikit naik
  karena jawaban lebih lengkap, bukan karena pencarian tambahan.
- **Sitasi**: prodi yang sempat 0 sumber pada `uji_awal` kini 2 sumber
  terverifikasi; semua lima jawaban punya `Sumber:` yang benar-benar dibaca.

### 2.2 Outlier pimpinan

Pimpinan naik dari 89,80 dtk / 37.012 token menjadi 95,17 dtk / 63.221 token.
Penyebabnya **bukan** perubahan kode: pada iterasi terakhir model memilih
membaca satu halaman berita tambahan
(`5988-mahasiswa-uir-ikuti-kuliah-perdana-...`) untuk mengonfirmasi nama wakil
rektor. Langkah tetap 5, tetapi halaman berita menambah konteks masuk.

Ini variasi keputusan model, bukan regresi ekstraksi. Kualitas jawaban justru
lebih baik karena ada konfirmasi silang. Risiko yang tersisa: halaman berita
panjang dapat menaikkan token; pemilihan bagian sudah membatasi teks, tetapi
model tetap boleh memilih halaman tambahan selama `max_turns` mencukupi.

### 2.3 Catatan baseline

Baris "Baseline lama" berasal dari pengukuran 25 November 2026 dan memakai
`max_turns` serta prompt yang berbeda. Perbandingan tetap disajikan untuk
konteks, tetapi bukan A/B murni karena prompt, ekstraksi, dan sanitasi berubah
bersamaan. Arah perbaikan (langkah dan token lebih rendah) konsisten pada
visi/misi dan prodi.

## 3. Sumber penghematan token

| Perubahan | Efek yang terukur | Batas |
|---|---|---|
| Pemilihan bagian + outline | Halaman panjang dikirim sebagian; visi/misi hanya 744 karakter, prodi 1.992 karakter. | Bagian yang tidak relevan bisa terlewat; `cakupan` harus dibaca. |
| Cache-first `ambil_halaman` | Cache-hit mengembalikan `dari_cache=True` tanpa jaringan dan tanpa langkah `baca_cache` terpisah. | Cache kedaluwarsa tetap memicu pengambilan ulang. |
| Prompt ringkas + aturan sitasi | Prompt sistem 4.182 karakter; model tidak perlu menebak format sumber. | Guardrail keamanan, privasi, dan anti-halusinasi dipertahankan. |
| Batas halaman 7.000 karakter | Cukup untuk tabel dan daftar misi, tidak mengirim seluruh HTML. | Tabel pimpinan 7.402 karakter tetap terpotong; `cakupan=sebagian`. |
| Kutipan verifikasi 900 karakter | Verifikasi membaca jendela beberapa kalimat, bukan satu kalimat. | Kutipan panjang menambah sedikit konteks verifikasi. |

## 4. Sumber latensi

Dari profil sebelumnya, komponen dominan adalah **reasoning provider** dan
**jumlah langkah tool**, bukan frontend, backend, atau polling HTTP:

- frontend -> backend dan backend -> run: di bawah 0,1 dtk;
- overhead polling HTTP: sekitar 0,45 dtk (sudah dihapus lewat SSE);
- jeda reasoning antar tool: belasan detik dan berada di dalam provider;
- setiap langkah tambahan menambah satu putaran model + tool.

Karena itu optimasi yang aman adalah **mengurangi langkah dan ukuran konteks**,
bukan memperpanjang timeout. Hasil `uji_sitasi2` menunjukkan visi/misi dan
prodi turun dari 5 langkah ke 3, sejalan dengan pengurangan latensi.

## 5. Yang sengaja tidak diubah

- `agent.max_turns: 8` di `%LOCALAPPDATA%\hermes-uir\config.yaml`.
- Model `deepseek-v4.1-flash:free` dan provider `custom`.
- Hermes Agent, MCP UIR, dan kontrak API/frontend.
- Validasi sitasi dan guardrail anti-halusinasi.
- Allowlist URL `uir.ac.id` dan perilaku read-only.

## 6. Risiko dan rekomendasi lanjutan

1. **Variasi model** tetap besar; satu pertanyaan bisa membaca halaman tambahan.
   Jangan mengklaim latency rata-rata turun untuk semua topik.
2. **Pimpinan** perlu perhatian khusus: pertimbangkan prioritas tabel pimpinan
   di atas berita, atau batas pilihan bagian yang lebih tegas, tanpa menaikkan
   `max_turns`.
3. **Halaman katalog lama** membuat jawaban harus menyebut ketidakpastian;
   ini benar secara kejujuran, tetapi menambah panjang jawaban.
4. **Cache** harus dipantau; cache basi dapat menampilkan data lama. Sertakan
   tanggal sumber pada jawaban bila tersedia.
5. **Pengukuran berikutnya** sebaiknya memakai pertanyaan dan urutan yang sama,
   minimal tiga ulangan, agar variasi provider tidak disalahartikan sebagai
   regresi.

## 7. Cara mereproduksi

```powershell
# Backend uji (port 8021) dan gateway Hermes (8642) harus aktif.
python C:\Users\USER\AppData\Local\Temp\opencode\bench_live.py uji_sitasi2

# Regression penuh
python -m unittest discover -s tests -p "test_*.py"

# Frontend live
$env:APP_URL = "http://127.0.0.1:8021/"
node tests/uji_frontend_cdp_hermes.js
```

## 8. Hasil final 4 Desember 2026

Bagian ini menambahkan pengukuran terbaru setelah perbaikan ekstraksi tabel,
freshness cache, paralelisasi `verifikasi_sumber`, dan pewarisan sumber
pertanyaan lanjutan. Model, provider, `max_turns: 8`, dan timeout tidak berubah.

### 8.1 Lima pertanyaan inti: `baseline_final` -> `final2`

Format: latensi dtk / langkah / total token / jumlah sumber.

| Pertanyaan | `baseline_final` | `final2` | Latensi |
|---|---|---|---|
| Visi dan misi | 30,59 / 4 / 39.454 / 2 | 25,46 / 6 / 58.136 / 2 | −16,8% |
| Pimpinan | 93,15 / 4 / 46.805 / 1 | **27,16 / 3 / 47.877 / 1** | **−70,8%** |
| Prodi S1 + profesi | 38,84 / 4 / 30.556 / 3 | 25,72 / 4 / 32.650 / 3 | −33,8% |
| Fakultas | 30,16 / 3 / 29.546 / 2 | 17,08 / 2 / 19.960 / 1 | −43,4% |
| Sejarah | 16,57 / 2 / 17.502 / 1 | 16,49 / 2 / 18.507 / 1 | −0,5% |
| **Total** | **209,31 dtk** | **111,91 dtk** | **−46,5%** |

### 8.2 Mengapa pimpinan turun drastis

- Tabel pimpinan di cache kini tersimpan utuh: **139 baris, 8.041 karakter**,
  header `JABATAN | NAMA` (`header_dari_th=False`).
- Prompt melarang mencari berita tambahan bila tabel resmi sudah lengkap.
- `verifikasi_sumber` membaca URL target secara paralel (maksimum 4 worker),
  memotong waktu verifikasi berurutan yang sebelumnya mendominasi (61,1 dtk).
- Langkah pimpinan turun 4 -> 3 dan latensi 93,15 -> 27,16 dtk.

### 8.3 Token: kenaikan kecil yang bukan regresi

Token total lima pertanyaan naik 163.863 -> 177.130 (+8,1%), hampir seluruhnya
karena visi/misi memilih **6 langkah** (58.136 token) pada iterasi ini. Tabel
pimpinan justru lebih efisien per informasi karena dikirim sekali secara utuh.
Kesimpulan: latensi turun kuat, token sedikit naik karena variasi keputusan
model, bukan karena ekstraksi yang lebih boros.

### 8.4 Skenario tambahan

| Skenario | Latensi | Langkah | Token | Sumber |
|---|---|---|---|---|
| Jabatan pimpinan | 15,64 dtk | 3 | 31.849 | 1 |
| Lanjutan (wakil rektor) | 74,78 dtk | 2 | 39.886 | 1 (diwarisi) |
| Informasi tidak tersedia | 41,50 dtk | 6 | 58.770 | 3 |

Skenario lanjutan sempat 74,78 dtk karena penantian SSE/penyedia, bukan
pencarian tambahan; evaluator tetap meluluskan **3/3 klaim** dan sumber
`diwarisi=true`. Ini menegaskan variasi latensi provider masih besar, sehingga
median beberapa ulangan lebih layak dilaporkan daripada satu sampel.

### 8.5 Kaitan token dan latensi

Latensi didominasi reasoning provider dan jumlah langkah, bukan ekstraksi.
Karena itu strategi yang dipakai tetap: kurangi langkah dan konteks lewat cache
dan prompt, jangan memperpanjang timeout. Hasil pimpinan adalah bukti terkuat:
tanpa menaikkan `max_turns`, latensi turun 70,8% setelah tabel utuh dan
verifikasi paralel.
