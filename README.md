# UIR AI Assistant

Chatbot informasi internal Universitas Islam Riau berbasis **Agentic AI**.
Jawaban faktual diambil dari halaman publik yang benar-benar dibaca,
diverifikasi terhadap teks sumber, dan disertai tautan sumber.

Sumber diprioritaskan berurutan: (1) `uir.ac.id` dan seluruh `*.uir.ac.id`,
(2) situs resmi pemerintah/lembaga seperti PDDikti, BAN-PT, dan kementerian,
(3) jurnal/akademik, lalu (4) situs umum yang kredibel. Pencarian umum lintas
internet aktif bila `BRAVE_SEARCH_API_KEY` atau `SEARXNG_URL` diatur; tanpa itu
sistem tetap jujur melaporkan keterbatasannya.

**Runtime utama saat ini adalah Hermes Agent resmi (NousResearch)**, bukan
orkestrator internal. Reasoning, planning, tool calling, dan execution loop
berjalan di proses Hermes tersendiri. Model aktifnya adalah
**`deepseek-v4.1-flash:free`** melalui TokenHarbor (`https://tokenharbor.ai/v1`).

## Arsitektur singkat

```text
frontend/ (Vue 3 + Vite; Streamlit lama tetap ada)
        -> web/api.py (FastAPI: sesi, akun, riwayat, guardrail adapter, endpoint)
                -> app/hermes_runtime.py (klien API Server; BUKAN agent loop)
                        -> Hermes Agent API Server (127.0.0.1:8642)
                                -> Hermes AIAgent: reasoning + planning + tool loop
                                        -> MCP toolset "uir"
                                                -> mcp_uir_server.py
                                                        -> tools/cari_uir.py        (prioritas UIR)
                                                        -> tools/cari_web.py        (akademik/lembaga/umum)
                                                        -> tools/ambil_halaman.py
                                                        -> tools/baca_cache.py      (cache lintas domain)
                                                        -> tools/verifikasi_sumber.py
                                                        -> tools/web_access.py      (validasi, DNS pinning, robots)

Rollback sementara:
        web/api.py -> app/orchestrator.py -> app/model_client.py
                                      -> TokenHarbor / Ollama
```

`AGENT_RUNTIME=hermes` adalah default. Set `AGENT_RUNTIME=internal` untuk
memakai Orkestrator lama tanpa menghapus file atau fitur apa pun. ID sesi
frontend dipetakan ke header Hermes `X-Hermes-Session-Id` dan
`X-Hermes-Session-Key`; ID sesi internal Hermes tidak pernah dikirim ke browser.

### Pembuktian model dan sitasi

- `GET /api/health` **tidak pernah** mengklaim model aktif hanya dari
  konfigurasi. Sebelum ada inferensi live, `model_tersedia=false` dan
  `model_api=""`, walaupun gateway Hermes sudah siap.
- Setelah `POST /api/chat` berhasil, `detail_model` diambil dari field `runtime`
  status run Hermes. Jika modelnya cocok dengan konfigurasi, status terverifikasi
  disimpan bersama di `app/hermes_runtime.py` sehingga health pada proses yang
  sama ikut berubah menjadi `model_tersedia=true`.
- Frontend juga hanya menaikkan status menjadi `Siap ... Hermes Agent` setelah
  menerima `detail_model` dengan `agent=hermes` dan model DeepSeek yang valid,
  dengan status run `completed` atau status API `batas_langkah_tercapai`
  (jawaban yang diselamatkan tetap berasal dari model terverifikasi).
- Sitasi dibangun hanya dari pesan tool `mcp__uir__*` pada transkrip sesi
  Hermes. URL dari teks jawaban model saja tidak cukup untuk dijadikan bukti.

| Tool | Fungsi |
|---|---|
| `cari_uir` | Cari halaman pada `uir.ac.id` dan seluruh subdomainnya (prioritas utama). |
| `cari_web` | Cari kandidat eksternal: akademik, repositori, lembaga, atau umum bila provider dikonfigurasi. |
| `ambil_halaman` | Ambil dan ekstrak teks satu halaman publik aman; isi selalu data tidak tepercaya. |
| `baca_cache` | Baca cache lokal lintas domain tanpa jaringan; `refresh=true` memaksa ambil ulang. |
| `verifikasi_sumber` | Baca dan nilai 1–5 URL (relevansi, kredibilitas, aktualitas, konflik); hanya halaman terbaca yang boleh dikutip. |

Hasil `cari_uir` dan `cari_web` adalah **kandidat**, bukan bukti. Fakta baru
hanya boleh disimpulkan setelah `ambil_halaman`, `baca_cache`, atau
`verifikasi_sumber` benar-benar membaca halaman. Konflik angka antarsumber
ditampilkan apa adanya; informasi tanpa tanggal tidak boleh disebut "terbaru".
Pertanyaan sensitif memerlukan minimal dua sumber independen.

## Menjalankan

Prasyarat: Python 3.10+, Node.js 20+, dependensi di `requirements.txt`, source
Hermes Agent, dan `DEEPSEEK_API_KEY` serta `HERMES_API_KEY` di
`.env`/environment. Kunci tidak boleh ditulis di source code, frontend, log,
atau laporan.

```bash
pip install -r requirements.txt
cd frontend && npm ci && npm run build && cd ..
python scripts/jalankan_hermes.py
python -m uvicorn web.api:app --host 127.0.0.1 --port 8000
```

Buka <http://127.0.0.1:8000/>. FastAPI menyajikan hasil build
`frontend/dist`. Untuk pengembangan antarmuka, jalankan `npm run dev` di
`frontend/`; Vite mem-proxy `/api` ke `127.0.0.1:8000`. `scripts/jalankan_hermes.py` meluncurkan gateway
Hermes sebagai proses latar, menulis PID/log ke direktori log sementara, dan
tidak mencetak kredensial. Untuk lingkungan pengujian ini, source berada di
`%LOCALAPPDATA%\hermes\hermes-agent` dan data root di
`%LOCALAPPDATA%\hermes-uir`; keduanya dapat diubah lewat `HERMES_SOURCE` dan
`HERMES_HOME`.

Konfigurasi data root Hermes yang diverifikasi: `model.provider=custom`,
`model.default=deepseek-v4.1-flash:free`, `model.base_url=https://tokenharbor.ai/v1`,
`model.key_env=DEEPSEEK_API_KEY`, `agent.max_turns=5`, MCP server `uir` aktif,
`platform_toolsets.api_server=[uir]`, serta `terminal`, `file`,
`code_execution`, dan `browser` dalam keadaan nonaktif.

Rollback sementara:

```bash
$env:AGENT_RUNTIME='internal'          # PowerShell
# AGENT_RUNTIME=internal               # sh/bash
python -m uvicorn web.api:app --host 127.0.0.1 --port 8000
```

`MODEL_PROVIDER=deepseek` memakai jalur internal TokenHarbor;
`MODEL_PROVIDER=ollama` memakai `hermes3:8b` lokal.

## Konfigurasi

| Variable | Default | Fungsi |
|---|---|---|
| `AGENT_RUNTIME` | `hermes` | `hermes` (utama) atau `internal` (rollback) |
| `HERMES_API_URL` | `http://127.0.0.1:8642` | API Server Hermes |
| `HERMES_API_KEY` | — | Kredensial gateway Hermes lokal |
| `HERMES_TIMEOUT` | `180` | Batas tunggu satu run Hermes (detik) |
| `HERMES_POLL` | `0.3` | Interval polling status run (detik) |
| `HERMES_MAX_RETRY` | `2` | Retry maksimal untuk permintaan GET (429/5xx/timeout); POST tidak diulang |
| `HERMES_WAIT_MODE` | `sse` | `sse` menunggu event terminal via stream; `polling` mengembalikan perilaku lama (rollback/A-B) |
| `DEEPSEEK_API_KEY` | — | Kredensial TokenHarbor; dipakai Hermes dan jalur internal |
| `DEEPSEEK_BASE_URL` | `https://tokenharbor.ai/v1` | Base URL TokenHarbor |
| `DEEPSEEK_MODEL` | `deepseek-v4.1-flash:free` | ID model yang diverifikasi |
| `MODEL_PROVIDER` | `deepseek` | Hanya untuk runtime internal |
| `OLLAMA_*` | nilai lama | Hanya rollback internal |
| `BRAVE_SEARCH_API_KEY` | — | Opsional; mengaktifkan pencarian web umum Brave |
| `SEARXNG_URL` | — | Opsional; instance SearXNG HTTPS untuk pencarian umum |
| `SEARXNG_TOKEN` | — | Opsional; token Bearer SearXNG bila instance memerlukannya |

Pencarian UIR, akademik (Crossref/OpenAlex/Semantic Scholar/DataCite),
repositori (GitHub), dan lembaga (BAN-PT) berjalan tanpa kredensial tambahan.
Batas keamanan web (HTTPS 443, redirect maksimal 5, 2 MB, timeout 10 detik,
whitelist content-type) adalah konstanta di `tools/web_access.py` agar tidak
mudah dilonggarkan lewat salah konfigurasi.

`.env` dimuat otomatis saat paket `app` diimpor, tetapi export shell tetap
lebih prioritas (`os.environ.setdefault`).

## Endpoint API

| Method | Path | Fungsi |
|---|---|---|
| `GET` | `/api/health` | Status gateway, runtime, dan bukti model bila sudah ada |
| `POST` | `/api/chat` | Satu giliran percakapan; mendukung `session_id`/`conversation_id` opsional |
| `POST` | `/api/session/reset` | Mengganti ID dan instance sesi |
| `POST` | `/api/auth/register` | Membuat akun AURA dan sesi login |
| `POST` | `/api/auth/login` | Masuk dengan email dan kata sandi AURA |
| `POST` | `/api/auth/logout` | Menghapus sesi login |
| `GET` | `/api/auth/me` | Profil pemilik sesi login |
| `GET` | `/api/conversations` | Daftar percakapan milik akun |
| `GET` | `/api/conversations/{id}` | Isi percakapan milik akun |
| `DELETE` | `/api/conversations/{id}` | Hapus percakapan milik akun |

`POST /api/chat` mempertahankan field lama (`ok`, `status`, `jawaban`, `sumber`,
`langkah`, `pesan`, `session_id`, `waktu`, `performansi`) dan menambahkan
`agent_runtime`, `detail_model`, serta `kandidat`. Field `sumber` hanya berisi
halaman yang benar-benar dibaca dan dikutip; `kandidat` berisi URL hasil
pencarian yang belum dibaca dan tidak boleh dipakai sebagai sitasi. `kandidat`
juga memuat `domain`, `jenis`, dan `status="kandidat"`. Tamu tetap dapat
bertanya tanpa akun; `conversation_id` hanya berlaku untuk pengguna yang sudah
masuk. `performansi` berisi waktu, tool, cache, dan token; tidak berisi
pertanyaan, jawaban, riwayat, atau kredensial.

Akun dan riwayat disimpan di SQLite `database/aura.db` (override dengan
`AURA_DB_PATH`). Cookie sesi `aura_session` bersifat HttpOnly, SameSite=Lax,
berumur 30 hari, dan `Secure` saat permintaan HTTPS.

## Pengujian

```bash
cd frontend && npm run build && cd ..
python -m unittest tests.test_api tests.test_auth_riwayat
node --check tests/uji_frontend_cdp.js
$env:APP_URL='http://127.0.0.1:8000/'
node --experimental-websocket tests/uji_frontend_cdp.js
node --experimental-websocket tests/uji_frontend_cdp_hermes.js   # butuh backend AGENT_RUNTIME=hermes
```

Hasil terkini (2 Des 2026):

- **440 test** unit/integrasi Python lulus tanpa kegagalan
  (`python -m unittest discover -s tests -p "test_*.py"`).
- Test baru Open Web Research mencakup validasi URL/domain, SSRF/IP privat,
  redirect, robots, tipe/ukuran konten, prompt injection, prioritas UIR,
  pencarian eksternal, konflik sumber, cache lintas domain, dan integrasi
  Hermes–MCP–sitasi.
- **25/25** test API dan auth/riwayat lulus.
- **18/18** pemeriksaan browser headless dengan API mock lulus: beranda,
  responsif 375px, chat tamu, XSS/sumber, login, daftar, riwayat, hapus,
  lanjutan `conversation_id`, salin, dan health gagal.
- Uji live Hermes belum dijalankan ulang terhadap UI Vue di lingkungan ini;
  skrip live tetap disediakan untuk backend `AGENT_RUNTIME=hermes`.

Rincian bukti, endpoint, tool, performa, warning, dan rollback ada di
[`LAPORAN_MIGRASI.md`](LAPORAN_MIGRASI.md),
[`LAPORAN_STABILISASI.md`](LAPORAN_STABILISASI.md), dan
[`docs/ARSITEKTUR_HERMES.md`](docs/ARSITEKTUR_HERMES.md).
Baseline pra-migrasi (268 test, 13/13 CDP, 8/8 galat API, 9/9 konkurensi, audit
36 dengan 30 PASS / 6 SKIPPED, rata-rata 39,82 detik) tercatat di
`LAPORAN_FINAL.md` dan tidak dipakai sebagai bukti runtime Hermes.

Catatan port: 8010 dan 8011 adalah demo lama yang sengaja tidak diganggu;
pengujian memakai 8012/8013, gateway Hermes memakai 8642, Ollama rollback 11434.

## Batasan

- Akses web hanya HTTPS publik, tanpa login/CAPTCHA, dengan validasi hostname,
  DNS pinning, penolakan IP privat/metadata cloud, serta robots.txt per host.
- Pencarian umum lintas internet memerlukan `BRAVE_SEARCH_API_KEY` atau
  `SEARXNG_URL`. Tanpa provider tersebut, `cari_web` melaporkan
  `provider_tidak_tersedia` dan tidak berpura-pura mencari seluruh internet.
- Sesi agen dan riwayat tamu hanya di memori proses; akun serta percakapan
  pengguna yang masuk tersimpan di SQLite sampai dihapus.
- Jika bukti kurang, chatbot menjawab jujur `bukti_tidak_cukup` atau
  `sumber_tidak_tersedia`, bukan menebak.
- `agent.max_turns=5`. Argumen tool kini dijelaskan eksplisit di prompt dan
  deskripsi MCP; tidak ada argumen gagal pada 12 run terukur. Bila batas iterasi
  tetap tercapai, API memberi pesan untuk menyederhanakan pertanyaan.
- Gateway masih mencatat warning non-fatal tentang source-update `WinError 5`,
  automatic dependency repair, dan SQLite 3.49.1 journal_mode=DELETE. WAL sengaja
  tidak dipaksa karena Hermes menghindari bug korupsi pada SQLite 3.49.1.
- Streaming SSE tersedia di level Hermes (`/v1/runs/{id}/events`) dan sudah
  diuji, tetapi tidak diaktifkan end-to-end agar kontrak frontend tetap utuh.
- Kredensial wajib disediakan lewat environment/.env dan tidak boleh muncul di
  chat, source code, log, telemetri, atau laporan.

Rincian antarmuka ada di [`README_CUSTOM_UI.md`](README_CUSTOM_UI.md).
