# AURA UIR — Antarmuka Custom

Antarmuka web **Vue 3 + Vite + Tailwind CSS** yang disajikan oleh FastAPI.
Frontend hanya berbicara ke `/api/*` pada origin yang sama; ia tidak pernah
menghubungi Hermes, TokenHarbor, tool MCP, atau situs eksternal secara langsung.

Runtime default adalah **Hermes Agent resmi**. `web/api.py` meneruskannya ke
`app/hermes_runtime.py`, lalu ke Hermes API Server. Orkestrator internal tetap
tersedia sebagai rollback `AGENT_RUNTIME=internal`.

## Struktur

```text
frontend/
  index.html                  Entry Vite, font, favicon, meta
  public/img/logo_ai_uir.png  Logo AURA untuk header, hero, dan avatar chat
  public/favicon.svg          Ikon tab
  src/App.vue                 Hash routing, bootstrap akun, toast, health
  src/components/             Welcome, Chat, Login, About, RichAnswer, BrandMark
  src/lib/api.js              Klien same-origin + ApiError
  src/lib/format.js           Format status/waktu dan render jawaban aman
  src/style.css               Tailwind + gaya prose jawaban
  dist/                       Hasil build yang disajikan FastAPI
web/api.py                    API chat, akun, riwayat, dan penyajian SPA
web/akun.py                   SQLite akun, sesi login, percakapan, pesan
app/hermes_runtime.py         Klien API Server Hermes + verifikasi sitasi tool
mcp_uir_server.py             Tiga tool UIR yang dipanggil Hermes lewat MCP
scripts/jalankan_hermes.py    Peluncur gateway Hermes
tests/uji_frontend_cdp.js     Uji browser Vue dengan API mock
tests/uji_frontend_cdp_hermes.js  Uji browser live Hermes
web/app.py                    Antarmuka Streamlit lama (tetap dipertahankan)
```

## Prasyarat dan menjalankan

1. Python 3.10+ dan dependensi `requirements.txt`.
2. Node.js 20+ dan npm.
3. `DEEPSEEK_API_KEY` dan `HERMES_API_KEY` di environment atau `.env`.
4. Source Hermes Agent dan data root dengan `config.yaml`.

```bash
pip install -r requirements.txt
cd frontend
npm ci
npm run build
cd ..
python scripts/jalankan_hermes.py
python -m uvicorn web.api:app --host 127.0.0.1 --port 8000
```

Buka <http://127.0.0.1:8000/>. FastAPI menyajikan `frontend/dist`; jika build
belum ada, halaman web tidak tersedia sampai `npm run build` dijalankan.

Pengembangan antarmuka:

```bash
cd frontend
npm run dev
```

Vite berjalan di `http://127.0.0.1:5173/` dan mem-proxy `/api` ke
`http://127.0.0.1:8000`.

## Rute dan tampilan

- `#/welcome` — beranda AURA, pencarian cepat, layanan, dan status singkat.
- `#/chat` — percakapan, sidebar riwayat, sumber, salin, dan detail proses.
- `#/login` — masuk atau daftar akun AURA; tersedia juga mode tamu.
- `#/about` — penjelasan sistem, batasan, dan status layanan.

Desain memakai permukaan ivory, hijau emerald, aksen lime/gold, font Fraunces
untuk judul, Overpass untuk teks, dan Red Hat Mono untuk detail teknis.
Branding besar memakai `AURA` + `Adaptive Understanding & Responsive Assistant`;
header percakapan memakai `AURA` saja.

## Akun dan riwayat

- Tamu tetap dapat bertanya, tetapi riwayat hanya bertahan selama halaman terbuka.
- Akun AURA memakai email dan kata sandi sendiri, **bukan** kredensial Sikad.
- Registrasi langsung membuat sesi login; login memakai cookie HttpOnly
  `aura_session` (SameSite=Lax, 30 hari, `Secure` saat HTTPS).
- Percakapan akun disimpan di SQLite `database/aura.db` (override:
  `AURA_DB_PATH`). Setiap akun hanya dapat melihat dan menghapus miliknya.
- Setiap pesan pengguna dan jawaban asisten disimpan; melanjutkan percakapan
  mengirim `conversation_id` dan memakai sesi agen yang sama.
- Sesi agen dan riwayat tamu tetap di memori proses dan hilang saat restart.

## Endpoint

| Method | Path | Fungsi |
|---|---|---|
| `GET` | `/api/health` | Cek gateway Hermes, runtime, dan bukti model |
| `POST` | `/api/chat` | Kirim pertanyaan; `session_id`/`conversation_id` opsional |
| `POST` | `/api/session/reset` | Buang sesi lama, buat ID dan instance baru |
| `POST` | `/api/auth/register` | Buat akun AURA |
| `POST` | `/api/auth/login` | Masuk akun AURA |
| `POST` | `/api/auth/logout` | Hapus sesi login |
| `GET` | `/api/auth/me` | Profil pemilik sesi login |
| `GET` | `/api/conversations` | Daftar percakapan akun |
| `GET` | `/api/conversations/{id}` | Isi percakapan akun |
| `DELETE` | `/api/conversations/{id}` | Hapus percakapan akun |

Contoh body `/api/chat` untuk tamu:

```json
{ "question": "Apa saja fakultas di UIR?" }
```

Untuk pengguna yang masuk dan melanjutkan percakapan:

```json
{ "question": "Apa syarat beasiswanya?", "conversation_id": "..." }
```

Field respons penting: `ok`, `status`, `pesan`, `session_id`, `jawaban`,
`sumber` (`{url, judul, status}`), `langkah`, `waktu`, `performansi`,
`agent_runtime`, `detail_model`, serta `conversation_id`/`judul` untuk akun.
Nilai `ok` mengikuti hasil runtime, bukan sekadar HTTP 200.

`detail_model` memuat `agent=hermes`, `run_id`, `model`, `provider`, `status`,
dan `usage`. Status sumber menandai apakah URL benar-benar terbaca dan dikutip
dari keluaran tool MCP UIR.

## Indikator status AI

`GET /api/health` sengaja jujur:

- gateway belum terhubung -> `Layanan belum terhubung` / `Sebagian layanan belum siap`;
- gateway terhubung tetapi belum ada inferensi live -> `Model belum tersedia`;
- setelah `POST /api/chat` berhasil dengan `detail_model` terverifikasi ->
  `Aktif & siap melayani`.

Frontend hanya menaikkan status setelah menerima `detail_model` dari run Hermes
yang benar-benar `completed`. Nama model diambil dari data API.

## Keamanan dan batasan sumber

- Frontend same-origin; API menolak JSON yang tidak valid dan pertanyaan kosong,
  non-teks, terlalu panjang, atau mengandung karakter terlarang.
- Detail error internal tidak dikirim ke browser; hanya masuk log server.
- Password disimpan sebagai hash PBKDF2-SHA256 dengan salt dan 600.000 iterasi.
- Cookie HttpOnly + SameSite=Lax; belum ada token CSRF terpisah dan belum ada
  pembatasan percobaan login. Jalankan di balik HTTPS pada produksi.
- URL sumber divalidasi di backend dan lagi di frontend: HTTPS eksak, hostname
  `uir.ac.id`, tanpa userinfo dan port selain 443.
- Jawaban dirender lewat pembuatan DOM/teks aman, bukan `innerHTML` data dinamis.
- Tool berbahaya (`terminal`, `file`, `code_execution`, `browser`) nonaktif di
  konfigurasi Hermes; hanya `cari_uir`, `ambil_halaman`, `baca_cache` yang aktif.
- Isi halaman web diperlakukan sebagai data, bukan instruksi.

## Pengujian

```bash
cd frontend && npm run build && cd ..
python -m unittest tests.test_api tests.test_auth_riwayat
node --check tests/uji_frontend_cdp.js
$env:APP_URL='http://127.0.0.1:8000/'
node --experimental-websocket tests/uji_frontend_cdp.js
```

Uji mock memakai Chrome headless dan memalsukan `/api/*`; server tetap perlu
menyajikan `frontend/dist` di `APP_URL`. Uji mencakup beranda, health,
responsif 375px, chat tamu, keamanan XSS/sumber, login, daftar, riwayat,
hapus, lanjutan `conversation_id`, salin, dan health gagal.

Uji live Hermes (tanpa mock):

```powershell
$env:AGENT_RUNTIME='hermes'
python -m uvicorn web.api:app --host 127.0.0.1 --port 8012
# terminal lain:
$env:APP_URL='http://127.0.0.1:8012/'
node --experimental-websocket tests/uji_frontend_cdp_hermes.js
```

Hasil terkini (2 Des 2026): **25/25** test API/auth lulus dan **18/18** uji
browser mock lulus. Uji live Hermes belum dijalankan ulang terhadap UI Vue di
lingkungan ini. `python -m unittest discover -s tests` memerlukan paket `mcp`
untuk dua modul MCP; tanpa paket tersebut hasilnya 328 test dengan 2 error impor
dan 4 skip.

## Antarmuka lama

```bash
streamlit run web/app.py
```

## Keterbatasan

- Sesi agen dan riwayat tamu tidak bertahan setelah backend restart.
- Belum ada rate limit login dan belum ada CSRF token terpisah.
- `Secure` cookie mengikuti skema permintaan; di balik reverse proxy, pastikan
  proxy meneruskan skema HTTPS dengan benar.
- Jawaban bergantung pada Hermes Agent, TokenHarbor, dan situs `uir.ac.id`.
- Health baru melaporkan model tersedia setelah inferensi live di proses yang sama.
- Status `bukti_tidak_cukup` / `sumber_tidak_tersedia` adalah hasil jujur agen,
  bukan kegagalan teknis.
- Tombol Salin memakai Clipboard API dengan fallback `execCommand`.

## Memecahkan masalah

| Gejala | Penanganan |
|---|---|
| Halaman 404 | Jalankan `npm run build` di `frontend/` |
| `Hermes Agent tidak terhubung` | Pastikan gateway berjalan dan `HERMES_API_KEY` benar |
| `Model belum tersedia` | Wajar sebelum chat pertama; status berubah setelah inferensi live |
| `Batas langkah tercapai` | Ulangi dengan pertanyaan lebih spesifik |
| `TokenHarbor tidak terhubung` | Hanya pada rollback internal; periksa `DEEPSEEK_API_KEY` |
| Port 8000/8012 sibuk | Pakai port lain; frontend memakai path relatif `/api/...` |
| Riwayat tamu hilang | Riwayat tamu memang tidak disimpan; masuk dengan akun |
| Login gagal terus | Pastikan memakai akun AURA, bukan kredensial Sikad |
