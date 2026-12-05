"""Klien resmi Hermes Agent API Server untuk aplikasi UIR.

Modul ini HANYA menjembatani FastAPI ke Hermes Agent. Ia tidak membuat tool,
tidak merencanakan pencarian, dan tidak menjalankan agent loop. Reasoning,
planning, tool calling, dan eksekusi dilakukan oleh Hermes Agent di proses
tersendiri melalui ``http://127.0.0.1:8642``.

Bukti bahwa DeepSeek benar-benar dipakai diambil dari field ``runtime`` pada
status run Hermes, bukan dari label frontend. Kredensial dibaca dari
environment variable; tidak pernah dicetak atau disimpan di source code.
"""

import json
import logging
import os
import re
import secrets
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from app import telemetri
from app.system_prompt import SYSTEM_PROMPT
from tools import web_access

LOGGER = logging.getLogger(__name__)

HERMES_API_URL = os.environ.get("HERMES_API_URL", "http://127.0.0.1:8642").rstrip("/")
HERMES_API_KEY = os.environ.get("HERMES_API_KEY", "")
HERMES_TIMEOUT = float(os.environ.get("HERMES_TIMEOUT", "180"))
HERMES_POLL = float(os.environ.get("HERMES_POLL", "0.3"))
# SSE resmi Hermes dipakai untuk menunggu akhir run. Set ke ``polling`` bila
# ingin kembali ke perilaku lama tanpa mengubah kontrak API/frontend.
HERMES_WAIT_MODE = os.environ.get("HERMES_WAIT_MODE", "sse").strip().lower()
# Hanya permintaan baca (GET) yang diulang otomatis. POST /v1/runs sengaja
# tidak diulang agar satu pertanyaan tidak menghasilkan dua eksekusi agen.
HERMES_MAX_RETRY = max(0, min(3, int(os.environ.get("HERMES_MAX_RETRY", "2"))))
HERMES_RETRY_DELAY = max(0.1, float(os.environ.get("HERMES_RETRY_DELAY", "0.5")))
HERMES_RETRY_MAX_DELAY = float(os.environ.get("HERMES_RETRY_MAX_DELAY", "5"))
HERMES_MODEL = os.environ.get("DEEPSEEK_MODEL", "deepseek-v4.1-flash:free")
HERMES_PROVIDER = "custom"

_STATUS_AKIR = {"completed", "failed", "cancelled", "interrupted", "unknown"}
_URL_RE = re.compile(r"https://[^\s\"'<>)\},\\]+", re.IGNORECASE)
_TOOL_BACA = frozenset({"ambil_halaman", "baca_cache", "verifikasi_sumber"})
_TOOL_CARI = frozenset({"cari_uir", "cari_web"})

# Bukti model live harus dapat dibaca oleh instance lain (termasuk instance
# HermesRuntime() yang dibuat module-level health() untuk GET /api/health).
_KUNCI_TERVERIFIKASI = threading.Lock()
_MODEL_TERVERIFIKASI = {"model": "", "provider": "", "waktu": 0.0}


def _catat_model_terverifikasi(model, provider=""):
    """Simpan bukti inferensi live, bukan sekadar konfigurasi."""
    with _KUNCI_TERVERIFIKASI:
        _MODEL_TERVERIFIKASI["model"] = str(model or "")
        _MODEL_TERVERIFIKASI["provider"] = str(provider or "")
        _MODEL_TERVERIFIKASI["waktu"] = time.time()


def _baca_model_terverifikasi():
    with _KUNCI_TERVERIFIKASI:
        return dict(_MODEL_TERVERIFIKASI)


class HermesError(Exception):
    """Induk exception untuk kegagalan akses Hermes Agent."""


class HermesTidakTersedia(HermesError):
    def __init__(self, pesan, kode=None):
        super().__init__(pesan)
        self.kode = kode


class HermesTimeout(HermesError):
    pass


class HermesResponsTidakValid(HermesError):
    pass


class HermesModelTidakSesuai(HermesError):
    pass


def _model_cocok(model):
    """Terima ID persis dan varian tanpa suffix ``:free``."""
    if not isinstance(model, str) or not model.strip():
        return False
    model = model.strip()
    if model == HERMES_MODEL:
        return True
    return model == HERMES_MODEL.split(":")[0]


class HermesRuntime:
    """Satu klien untuk satu sesi pengguna.

    Instance dibuat oleh ``web.api.PenyimpananSesi``. ``session_id`` aplikasi
    dipetakan ke session ID Hermes yang tidak pernah dikirim ke frontend.
    """

    def __init__(self, api_url=None, api_key=None, timeout=None, poll=None):
        self.api_url = (api_url or HERMES_API_URL).rstrip("/")
        self.api_key = api_key if api_key is not None else HERMES_API_KEY
        self.timeout = float(timeout if timeout is not None else HERMES_TIMEOUT)
        self.poll = max(0.2, float(poll if poll is not None else HERMES_POLL))
        self.model_terverifikasi = ""
        self.panggilan = 0

    # ------------------------------------------------------------------
    # HTTP dasar
    # ------------------------------------------------------------------
    def _permintaan(self, jalur, data=None, metode=None, timeout=None, session_id=None):
        if not self.api_key:
            raise HermesTidakTersedia("HERMES_API_KEY belum dikonfigurasi.", "kunci_tidak_tersedia")

        alamat = self.api_url + jalur
        badan = None
        kepala = {
            "Authorization": "Bearer " + self.api_key,
            "Accept": "application/json",
        }
        if data is not None:
            badan = json.dumps(data).encode("utf-8")
            kepala["Content-Type"] = "application/json"
        if session_id:
            # Memori jangka panjang dan transkrip dipisah per pengguna.
            kepala["X-Hermes-Session-Id"] = session_id
            kepala["X-Hermes-Session-Key"] = "uir:" + session_id

        permintaan = urllib.request.Request(
            alamat, data=badan, headers=kepala, method=metode
        )
        batas = self.timeout if timeout is None else timeout
        # Idempoten: GET boleh diulang; POST /v1/runs tidak boleh diulang.
        boleh_ulang = metode in (None, "GET")
        jumlah_percobaan = HERMES_MAX_RETRY + 1 if boleh_ulang else 1
        isi = ""

        for percobaan in range(jumlah_percobaan):
            try:
                with urllib.request.urlopen(permintaan, timeout=batas) as respons:
                    isi = respons.read().decode("utf-8", "replace")
                break
            except urllib.error.HTTPError as exc:
                if exc.code in (401, 403):
                    raise HermesTidakTersedia(
                        "Hermes Agent menolak kredensial API.", "kunci_tidak_tersedia"
                    ) from exc
                if exc.code not in (429,) and not 500 <= exc.code < 600:
                    raise HermesResponsTidakValid(
                        "Hermes Agent mengembalikan HTTP %d." % exc.code
                    ) from exc
                kode = "rate_limit" if exc.code == 429 else "hermes_5xx"
                pesan = (
                    "Hermes Agent sedang dibatasi frekuensi permintaannya."
                    if kode == "rate_limit" else
                    "Hermes Agent mengalami gangguan server."
                )
                if percobaan + 1 >= jumlah_percobaan:
                    detik = self._detik_tunggu(exc.headers.get("Retry-After"))
                    if detik:
                        pesan += " Coba lagi dalam %d detik." % detik
                    raise HermesTidakTersedia(pesan, kode) from exc
                time.sleep(self._jeda_ulang(percobaan, exc.headers.get("Retry-After")))
            except (socket.timeout, TimeoutError):
                if percobaan + 1 >= jumlah_percobaan:
                    raise HermesTimeout(
                        "Permintaan ke Hermes Agent melewati batas waktu."
                    ) from None
                time.sleep(self._jeda_ulang(percobaan, None))
            except urllib.error.URLError:
                if percobaan + 1 >= jumlah_percobaan:
                    raise HermesTidakTersedia(
                        "Hermes Agent tidak dapat dihubungi.", "koneksi_gagal"
                    ) from None
                time.sleep(self._jeda_ulang(percobaan, None))
            except OSError:
                if percobaan + 1 >= jumlah_percobaan:
                    raise HermesTidakTersedia(
                        "Koneksi ke Hermes Agent gagal.", "koneksi_gagal"
                    ) from None
                time.sleep(self._jeda_ulang(percobaan, None))

        try:
            return json.loads(isi) if isi.strip() else {}
        except (ValueError, UnicodeDecodeError):
            raise HermesResponsTidakValid("Respons Hermes Agent bukan JSON valid.") from None

    @staticmethod
    def _detik_tunggu(nilai):
        """Ambil detik dari Retry-After bila berupa angka; abaikan format tanggal."""
        try:
            detik = int(float(str(nilai).strip()))
        except (TypeError, ValueError):
            return 0
        return max(0, min(detik, 60))

    @staticmethod
    def _jeda_ulang(percobaan, retry_after=None):
        jeda = HERMES_RETRY_DELAY * (2 ** min(percobaan, 3))
        detik = HermesRuntime._detik_tunggu(retry_after)
        if detik:
            jeda = max(jeda, detik)
        return min(jeda, HERMES_RETRY_MAX_DELAY)

    # ------------------------------------------------------------------
    # Kesehatan: tidak mengklaim model aktif sebelum inferensi berhasil
    # ------------------------------------------------------------------
    def health(self):
        try:
            status = self._permintaan("/health", timeout=min(10, self.timeout))
        except HermesError as exc:
            LOGGER.warning("Health Hermes gagal: %s", exc)
            return {
                "ok": False,
                "model": HERMES_MODEL,
                "model_api": "",
                "model_tersedia": False,
                "jumlah_model": 0,
                "penyedia": "tokenharbor",
                "lokal": False,
                "agent_runtime": "hermes",
                "pesan": "Hermes Agent tidak dapat dihubungi.",
            }

        siap = str(status.get("status") or "").lower() == "ok"
        bukti = _baca_model_terverifikasi()
        model_aktual = self.model_terverifikasi or bukti.get("model", "")
        terverifikasi = siap and _model_cocok(model_aktual)
        return {
            "ok": siap,
            "model": HERMES_MODEL,
            "model_api": model_aktual,
            "model_tersedia": terverifikasi,
            "jumlah_model": 1 if terverifikasi else 0,
            "penyedia": "tokenharbor",
            "lokal": False,
            "agent_runtime": "hermes",
            "pesan": (
                "Hermes Agent siap dan model TokenHarbor terverifikasi."
                if terverifikasi else
                "Hermes Agent siap; model belum diverifikasi lewat inferensi live."
                if siap else
                "Hermes Agent tidak siap."
            ),
        }

    # ------------------------------------------------------------------
    # Eksekusi melalui Hermes Agent
    # ------------------------------------------------------------------
    def _mulai_run(self, pertanyaan, session_hermes):
        data = {
            "input": pertanyaan,
            "session_id": session_hermes,
            "instructions": SYSTEM_PROMPT,
            "model": HERMES_MODEL,
            "provider": HERMES_PROVIDER,
        }
        # Setiap pertanyaan sengaja menjadi run baru tanpa idempotency key,
        # sehingga tidak ada jawaban lama yang diputar ulang.
        telemetri.tandai("hermes_run_post_mulai")
        with telemetri.ukur("hermes_run_post"):
            hasil = self._permintaan(
                "/v1/runs", data=data, metode="POST", session_id=session_hermes
            )
        telemetri.tandai("hermes_run_post_selesai")
        if not isinstance(hasil, dict) or not hasil.get("run_id"):
            raise HermesResponsTidakValid("Hermes tidak mengembalikan run_id.")
        self.panggilan += 1
        return str(hasil["run_id"])

    def _tunggu_sse(self, run_id, session_hermes=None):
        """Tunggu event terminal lewat SSE resmi ``/v1/runs/{id}/events``.

        Hanya nama event yang dibaca. Isi ``preview``, ``text``, dan ``output``
        tidak disimpan, sehingga tidak ada teks halaman atau kredensial yang
        masuk log/telemetri.
        """
        if not self.api_key:
            raise HermesTidakTersedia(
                "HERMES_API_KEY belum dikonfigurasi.", "kunci_tidak_tersedia"
            )
        alamat = (
            self.api_url + "/v1/runs/"
            + urllib.parse.quote(run_id, safe="") + "/events"
        )
        kepala = {
            "Authorization": "Bearer " + self.api_key,
            "Accept": "text/event-stream",
        }
        if session_hermes:
            kepala["X-Hermes-Session-Id"] = session_hermes
            kepala["X-Hermes-Session-Key"] = "uir:" + session_hermes
        permintaan = urllib.request.Request(alamat, headers=kepala, method="GET")
        batas = min(self.timeout, 30.0)
        with urllib.request.urlopen(permintaan, timeout=batas) as respons:
            for baris in respons:
                if not baris.startswith(b"data: "):
                    continue
                try:
                    peristiwa = json.loads(baris[6:].decode("utf-8", "replace"))
                except (ValueError, UnicodeDecodeError):
                    continue
                if not isinstance(peristiwa, dict):
                    continue
                nama = str(peristiwa.get("event") or "").lower()
                if nama in _STATUS_AKIR or nama in (
                    "run.completed", "run.failed", "run.cancelled", "run.interrupted"
                ):
                    # Kembalikan payload terminal: ia memuat ``turn_exit_reason``
                    # yang tidak tersedia pada GET status (mis. batas langkah).
                    return peristiwa
        return None

    def _tunggu_run(self, run_id, session_hermes=None):
        mulai = time.monotonic()
        jalur = "/v1/runs/" + urllib.parse.quote(run_id, safe="")
        telemetri.tandai("hermes_polling_mulai")

        if HERMES_WAIT_MODE == "sse":
            try:
                telemetri.tambah("sse")
                with telemetri.ukur("tunggu_sse"):
                    terminal = self._tunggu_sse(run_id, session_hermes)
                if terminal:
                    with telemetri.ukur("status_akhir"):
                        status = self._permintaan(jalur)
                    if isinstance(status, dict):
                        # Lengkapi status dengan alasan terminal dari SSE,
                        # karena GET status tidak selalu menyertakannya.
                        if isinstance(terminal, dict):
                            for kunci in (
                                "turn_exit_reason", "failure_reason", "error",
                            ):
                                if terminal.get(kunci) and not status.get(kunci):
                                    status[kunci] = terminal[kunci]
                        telemetri.tandai("hermes_polling_selesai")
                        return status
            except (HermesError, OSError, TimeoutError, ValueError) as exc:
                telemetri.tambah("sse_gagal")
                LOGGER.warning(
                    "SSE Hermes tidak dapat dipakai (%s); beralih ke polling.",
                    type(exc).__name__,
                )

        while True:
            telemetri.tambah("polling")
            with telemetri.ukur("polling_status"):
                status = self._permintaan(jalur)
            if not isinstance(status, dict):
                raise HermesResponsTidakValid("Status run Hermes tidak valid.")
            keadaan = str(status.get("status") or "").lower()
            if keadaan in _STATUS_AKIR:
                telemetri.tandai("hermes_polling_selesai")
                return status
            if time.monotonic() - mulai >= self.timeout:
                raise HermesTimeout("Run Hermes Agent melewati batas waktu.")
            time.sleep(self.poll)

    def _kumpulkan_url(self, objek, keluaran=None):
        if keluaran is None:
            keluaran = []
        if isinstance(objek, str):
            for cocok in _URL_RE.findall(objek):
                url = web_access.validasi_url_publik(cocok.rstrip(".,;:!?\\"))
                if url and url not in keluaran:
                    keluaran.append(url)
        elif isinstance(objek, dict):
            for nilai in objek.values():
                self._kumpulkan_url(nilai, keluaran)
        elif isinstance(objek, (list, tuple)):
            for nilai in objek:
                self._kumpulkan_url(nilai, keluaran)
        return keluaran

    @staticmethod
    def _urai_json(isi):
        """Urai isi tool JSON, termasuk pembungkus MCP milik Hermes.

        Hermes membungkus hasil tool MCP sebagai teks
        ``<untrusted_tool_result ...>`` yang berisi
        ``{"result": "<json string>", "structuredContent": {...}}``. Bila
        pembungkus itu tidak dibuka, field ``ok``/``status``/``sumber`` tidak
        terlihat dan halaman yang benar-benar dibaca salah dianggap kandidat.
        Pembungkus dibuka maksimal tiga lapis agar tidak ada loop tak terbatas.
        """
        if not isinstance(isi, str):
            return None
        teks = isi.strip()
        awal = teks.find("{")
        akhir = teks.rfind("}")
        if awal < 0 or akhir <= awal:
            return None
        try:
            data = json.loads(teks[awal:akhir + 1])
        except (ValueError, TypeError):
            return None

        for _ in range(3):
            if not isinstance(data, dict):
                return None
            dalam = data.get("structuredContent")
            if isinstance(dalam, dict):
                data = dalam
                continue
            hasil = data.get("result")
            if isinstance(hasil, str) and hasil.strip().startswith("{"):
                try:
                    lanjutan = json.loads(hasil)
                except (ValueError, TypeError):
                    break
                if isinstance(lanjutan, dict):
                    data = lanjutan
                    continue
            break
        return data if isinstance(data, dict) else None

    def _tool_dan_sumber(self, session_hermes, sejak=None):
        """Ambil keluaran tool UIR dari sesi Hermes untuk verifikasi sitasi.

        Hanya pesan ``role=tool`` dari ``mcp__uir__*`` yang dihitung.
        Perbedaan penting:

        * ``cari_uir``/``cari_web`` menghasilkan KANDIDAT (belum dibaca);
        * ``ambil_halaman``/``baca_cache``/``verifikasi_sumber`` menghasilkan
          halaman TERBACA yang boleh menjadi sitasi.

        Returns
        -------
        tuple
            ``(jumlah_tool, url_terbaca, url_kandidat, info_url)``.
        """
        telemetri.tandai("hermes_transkrip_mulai")
        try:
            with telemetri.ukur("transkrip_sumber"):
                pesan = self._permintaan(
                    "/api/sessions/" + urllib.parse.quote(session_hermes, safe="") + "/messages",
                    timeout=min(20, self.timeout),
                )
        except HermesError:
            telemetri.tandai("hermes_transkrip_selesai")
            return 0, [], [], {}

        daftar = None
        if isinstance(pesan, dict):
            daftar = pesan.get("messages")
            if not isinstance(daftar, list):
                daftar = pesan.get("data")
        if not isinstance(daftar, list):
            daftar = pesan if isinstance(pesan, list) else []

        jumlah_tool = 0
        url_terbaca = []
        url_kandidat = []
        info_url = {}

        for item in daftar:
            if not isinstance(item, dict):
                continue
            peran = str(item.get("role") or item.get("type") or "").lower()
            if "tool" not in peran:
                continue
            nama = str(item.get("tool_name") or "")
            isi = item.get("content")
            if not nama.startswith("mcp__uir__") and "source=\"mcp__uir__" not in str(isi):
                continue
            if sejak is not None:
                try:
                    if float(item.get("timestamp") or 0) < float(sejak) - 0.5:
                        continue
                except (TypeError, ValueError):
                    pass
            jumlah_tool += 1

            pendek = nama.rsplit("__", 1)[-1] if "__" in nama else nama
            if not pendek and "source=\"mcp__uir__" in str(isi):
                cocok = re.search(r"mcp__uir__([a-zA-Z_]+)", str(isi))
                pendek = cocok.group(1) if cocok else ""
            data = self._urai_json(isi)

            # Metadata publik dari hasil tool (judul/jenis/tanggal), bila ada.
            if isinstance(data, dict):
                url_meta = web_access.validasi_url_publik(data.get("url"))
                if url_meta:
                    info_url[url_meta] = {
                        "judul": data.get("judul") or "",
                        "jenis": data.get("jenis") or "",
                        "tanggal": data.get("tanggal") or "",
                        "domain": data.get("domain") or web_access.domain_dari_url(url_meta),
                        "hash_konten": data.get("hash_konten") or "",
                    }
                if pendek == "verifikasi_sumber":
                    for sumber in data.get("sumber") or []:
                        if not isinstance(sumber, dict):
                            continue
                        url_sumber = web_access.validasi_url_publik(sumber.get("url"))
                        if not url_sumber:
                            continue
                        if url_sumber not in url_terbaca:
                            url_terbaca.append(url_sumber)
                        info_url[url_sumber] = {
                            "judul": sumber.get("judul") or "",
                            "jenis": sumber.get("jenis") or "",
                            "tanggal": sumber.get("tanggal") or "",
                            "domain": sumber.get("domain") or web_access.domain_dari_url(url_sumber),
                            "hash_konten": sumber.get("hash_konten") or "",
                        }
                    continue

            daftar_url = self._kumpulkan_url(isi)

            # ambil_halaman/baca_cache mengembalikan ``url`` kanonis (hasil
            # akhir setelah redirect) dan ``url_diminta``. Hanya URL kanonis
            # yang benar-benar dibaca; URL yang dialihkan tetap kandidat agar
            # tidak dikutip sebagai halaman yang isinya tidak pernah dibaca.
            if isinstance(data, dict) and pendek in ("ambil_halaman", "baca_cache"):
                url_kanonis = web_access.validasi_url_publik(data.get("url"))
                if not url_kanonis and daftar_url:
                    url_kanonis = daftar_url[0]
                terbaca = True
                if pendek == "baca_cache":
                    terbaca = str(data.get("status") or "") == "ditemukan"
                elif data.get("ok") is not True:
                    terbaca = False
                if terbaca and url_kanonis:
                    if url_kanonis not in url_terbaca:
                        url_terbaca.append(url_kanonis)
                for url in daftar_url:
                    if terbaca and url == url_kanonis:
                        continue
                    if url not in url_kandidat:
                        url_kandidat.append(url)
                continue

            for url in daftar_url:
                if pendek in _TOOL_BACA:
                    # Tanpa JSON yang dapat diurai, perlakukan konservatif
                    # sebagai terbaca (perilaku lama).
                    if url not in url_terbaca:
                        url_terbaca.append(url)
                elif pendek in _TOOL_CARI:
                    if url not in url_kandidat:
                        url_kandidat.append(url)
                else:
                    # Tool tak dikenal: jangan jadikan bukti otomatis.
                    if url not in url_kandidat:
                        url_kandidat.append(url)

        # URL yang sudah terbaca tidak perlu tampil sebagai kandidat.
        url_kandidat = [u for u in url_kandidat if u not in url_terbaca]
        telemetri.tandai("hermes_transkrip_selesai")
        return jumlah_tool, url_terbaca, url_kandidat, info_url

    def _sumber_warisan(self, session_hermes, url_terbaca, info_url):
        """Sumber giliran sebelumnya, khusus bila giliran ini tidak membaca apa pun.

        Pertanyaan lanjutan seperti "siapa saja wakil rektornya?" sering
        dijawab langsung dari konteks percakapan tanpa memanggil tool. Jawaban
        seperti itu tetap faktual dan harus menyertakan tautan sumber. Halaman
        yang sudah dibaca pada giliran sebelumnya dalam sesi yang sama dipakai
        kembali dan ditandai sebagai warisan, bukan pembacaan baru.
        """
        if url_terbaca:
            return url_terbaca, info_url, False

        _, url_lama, _, info_lama = self._tool_dan_sumber(session_hermes)
        if not url_lama:
            return url_terbaca, info_url, False

        gabungan = dict(info_lama or {})
        gabungan.update(info_url or {})
        return list(url_lama), gabungan, True

    def _bangun_status_sumber(
        self, jawaban, url_terbaca, url_kandidat, info_url, warisan=False
    ):
        """Susun status per URL; hanya halaman terbaca yang boleh jadi sitasi."""
        if warisan:
            # Pertanyaan lanjutan boleh memakai halaman yang sudah dibaca pada
            # giliran sebelumnya. Sumbernya tetap nyata (bukan karangan), tetapi
            # ditandai ``diwarisi`` agar audit tidak menyamakannya dengan
            # pembacaan baru pada giliran ini.
            url_jawaban = list(url_terbaca)
        else:
            url_jawaban = [
                url for url in self._kumpulkan_url(jawaban) if url in url_terbaca
            ]

        # Model kadang menulis URL tanpa skema. Cocokkan host+path agar halaman
        # yang benar-benar terbaca tetap dihitung tanpa melonggarkan validasi.
        for url in url_terbaca:
            if url in url_jawaban:
                continue
            target = re.sub(r"^https?://", "", url, flags=re.I)
            target = re.sub(r"^www\.", "", target, flags=re.I).rstrip("/")
            if target and re.search(
                r"(?:https?://)?(?:www\.)?" + re.escape(target) + r"/?(?![\w\-/%])",
                str(jawaban or ""),
                re.I,
            ):
                url_jawaban.append(url)

        status_sumber = {}
        for url in url_terbaca:
            detail = {
                "retrieved": True,
                "read": True,
                "evidence": True,
                "used": True,
                "cited": url in url_jawaban,
                "alasan": ["dibaca oleh tool Hermes Agent"],
            }
            if warisan:
                detail["diwarisi"] = True
                detail["alasan"] = [
                    "dibaca pada giliran sebelumnya dalam sesi yang sama"
                ]
            detail.update({
                kunci: nilai for kunci, nilai in (info_url.get(url) or {}).items()
                if nilai
            })
            status_sumber[url] = detail

        for url in url_kandidat:
            if url in status_sumber:
                continue
            detail = {
                "retrieved": True,
                "read": False,
                "evidence": False,
                "used": False,
                "cited": False,
                "alasan": ["kandidat pencarian; belum dibaca"],
            }
            detail.update({
                kunci: nilai for kunci, nilai in (info_url.get(url) or {}).items()
                if nilai
            })
            status_sumber[url] = detail
        return url_jawaban, status_sumber

    @staticmethod
    def _garis_sumber(nilai):
        """Apakah baris ini pembuka bagian Sumber (termasuk Markdown)?"""
        bersih = re.sub(r"^[\s*_#>\-]+", "", str(nilai or "").strip())
        return bool(
            re.match(r"^sumber(?:\s+berdasarkan bagian)?\s*:", bersih, re.I)
        )

    def _rapikan_sumber_jawaban(self, jawaban, url_jawaban, info_url):
        """Tulis ulang bagian Sumber hanya dari URL yang benar-benar terbaca."""
        teks = str(jawaban or "").rstrip()
        if not teks:
            return teks

        baris = teks.splitlines()
        for indeks, nilai in enumerate(baris):
            if self._garis_sumber(nilai):
                baris = baris[:indeks]
                break
        isi = "\n".join(baris).rstrip()

        if not url_jawaban:
            return (
                isi + "\n\nCatatan: jawaban ini tidak merujuk halaman resmi "
                "UIR yang terbaca, sehingga belum dapat diverifikasi."
            )

        sumber = []
        for url in url_jawaban:
            judul = str(((info_url or {}).get(url) or {}).get("judul") or "").strip()
            sumber.append("- " + url + ((" — " + judul) if judul else ""))
        return isi + "\n\nSumber:\n" + "\n".join(sumber)

    def tanya(self, pertanyaan, session_id):
        """Jalankan satu giliran percakapan sepenuhnya di Hermes Agent."""
        if not isinstance(session_id, str) or not session_id:
            session_id = secrets.token_urlsafe(24)
        session_hermes = "uir-" + re.sub(r"[^A-Za-z0-9_-]", "_", session_id)[:200]

        try:
            run_id = self._mulai_run(pertanyaan, session_hermes)
            status = self._tunggu_run(run_id, session_hermes)
        except HermesTidakTersedia as exc:
            status_map = {
                "kunci_tidak_tersedia": "kunci_tidak_tersedia",
                "rate_limit": "rate_limit",
                "hermes_5xx": "hermes_5xx",
                "koneksi_gagal": "penyedia_tidak_tersedia",
            }
            status = status_map.get(exc.kode, "penyedia_tidak_tersedia")
            return {
                "ok": False, "status": status, "jawaban": "", "pesan": str(exc),
                "sumber_terbaca": [], "status_sumber": {}, "langkah": 0,
                "runtime": {"agent": "hermes", "run_id": ""},
            }
        except HermesTimeout as exc:
            return {
                "ok": False, "status": "timeout", "jawaban": "", "pesan": str(exc),
                "sumber_terbaca": [], "status_sumber": {}, "langkah": 0,
                "runtime": {"agent": "hermes", "run_id": run_id if "run_id" in locals() else ""},
            }
        except HermesError as exc:
            LOGGER.exception("Gagal menjalankan Hermes Agent")
            return {
                "ok": False, "status": "respons_tidak_valid", "jawaban": "", "pesan": str(exc),
                "sumber_terbaca": [], "status_sumber": {}, "langkah": 0,
                "runtime": {"agent": "hermes", "run_id": run_id if "run_id" in locals() else ""},
            }

        telemetri.tandai("hermes_status_akhir")
        keadaan = str(status.get("status") or "").lower()
        info = status.get("runtime") if isinstance(status.get("runtime"), dict) else {}
        model_aktual = info.get("model") or status.get("model") or ""
        penyedia_aktual = info.get("provider") or ""
        rinci = {
            "agent": "hermes",
            "run_id": str(status.get("run_id") or run_id),
            "model": str(model_aktual),
            "provider": str(penyedia_aktual),
            "status": keadaan,
            "usage": status.get("usage") if isinstance(status.get("usage"), dict) else {},
        }

        if keadaan != "completed":
            teks_status = json.dumps(status, ensure_ascii=False).lower()
            batas_langkah = (
                "iteration_budget" in teks_status
                or "iteration budget" in teks_status
                or "maximum iterations" in teks_status
                or "max_iterations" in teks_status
                or keadaan == "cancelled"
            )
            keluaran = status.get("output")
            jawaban_sebagian = keluaran.strip() if isinstance(keluaran, str) else ""

            # Hermes menandai run "failed" ketika anggaran langkah habis,
            # padahal jawaban akhir sudah dihasilkan dan bukti halaman sudah
            # terbaca. Jangan buang jawaban yang sah: kembalikan sebagai
            # batas langkah dengan sitasi terverifikasi, agar pengguna tetap
            # mendapat jawaban jujur dan tidak kehilangan bukti.
            if batas_langkah and jawaban_sebagian and _model_cocok(model_aktual):
                self.model_terverifikasi = str(model_aktual)
                _catat_model_terverifikasi(model_aktual, penyedia_aktual)
                jumlah_tool, url_terbaca, url_kandidat, info_url = (
                    self._tool_dan_sumber(session_hermes, status.get("created_at"))
                )
                url_terbaca, info_url, warisan = self._sumber_warisan(
                    session_hermes, url_terbaca, info_url
                )
                url_jawaban, status_sumber = self._bangun_status_sumber(
                    jawaban_sebagian, url_terbaca, url_kandidat, info_url,
                    warisan=warisan,
                )
                # Bagian "Sumber" ditulis ulang dari URL yang benar-benar
                # terbaca saja, agar URL tak terbaca tidak tampil sebagai sitasi.
                jawaban_sebagian = self._rapikan_sumber_jawaban(
                    jawaban_sebagian, url_jawaban, info_url
                )
                telemetri.tandai("hermes_jawaban_siap")
                return {
                    "ok": True,
                    "status": "batas_langkah_tercapai",
                    "jawaban": jawaban_sebagian,
                    "pesan": (
                        "Jawaban disusun dari bukti yang terbaca, tetapi agen "
                        "mencapai batas langkah; sebagian pemeriksaan lanjutan "
                        "mungkin belum lengkap."
                    ),
                    "sumber_terbaca": url_terbaca,
                    "sumber_kandidat": url_kandidat,
                    "status_sumber": status_sumber,
                    "langkah": jumlah_tool,
                    "runtime": rinci,
                }

            status_kode = (
                "batas_langkah_tercapai" if batas_langkah
                else "penyedia_tidak_tersedia"
            )
            pesan = (
                "Batas langkah agen tercapai. Coba pertanyaan yang lebih spesifik "
                "atau singkat agar pencarian lebih cepat selesai."
                if status_kode == "batas_langkah_tercapai" else
                "Hermes Agent tidak menyelesaikan permintaan."
            )
            return {
                "ok": False, "status": status_kode, "jawaban": "",
                "pesan": pesan,
                "sumber_terbaca": [], "status_sumber": {}, "langkah": 0,
                "runtime": rinci,
            }

        if not _model_cocok(model_aktual):
            LOGGER.error("Model Hermes berbeda dari konfigurasi: %s", model_aktual)
            return {
                "ok": False, "status": "model_tidak_tersedia", "jawaban": "",
                "pesan": "Model yang digunakan Hermes tidak sesuai dengan konfigurasi TokenHarbor.",
                "sumber_terbaca": [], "status_sumber": {}, "langkah": 0,
                "runtime": rinci,
            }
        jawaban = status.get("output")
        if not isinstance(jawaban, str):
            jawaban = ""
        jawaban = jawaban.strip()
        if jawaban:
            self.model_terverifikasi = str(model_aktual)
            _catat_model_terverifikasi(model_aktual, penyedia_aktual)

        jumlah_tool, url_terbaca, url_kandidat, info_url = self._tool_dan_sumber(
            session_hermes, status.get("created_at")
        )
        url_terbaca, info_url, warisan = self._sumber_warisan(
            session_hermes, url_terbaca, info_url
        )
        url_jawaban, status_sumber = self._bangun_status_sumber(
            jawaban, url_terbaca, url_kandidat, info_url, warisan=warisan
        )

        if not jawaban:
            return {
                "ok": False, "status": "sumber_tidak_tersedia", "jawaban": "",
                "pesan": "Hermes Agent tidak menghasilkan jawaban akhir.",
                "sumber_terbaca": url_terbaca, "sumber_kandidat": url_kandidat,
                "status_sumber": status_sumber,
                "langkah": jumlah_tool, "runtime": rinci,
            }

        # Samakan perilaku dengan cabang batas langkah: bagian "Sumber" hanya
        # memuat URL yang benar-benar terbaca.
        jawaban = self._rapikan_sumber_jawaban(jawaban, url_jawaban, info_url)

        telemetri.tandai("hermes_jawaban_siap")
        return {
            "ok": True,
            "status": "berhasil",
            "jawaban": jawaban,
            "pesan": "",
            "sumber_terbaca": url_terbaca,
            "sumber_kandidat": url_kandidat,
            "status_sumber": status_sumber,
            "langkah": jumlah_tool,
            "runtime": rinci,
        }


def health():
    """Pemeriksaan ringan untuk ``GET /api/health``.

    Tidak pernah mengklaim model aktif hanya dari konfigurasi; status
    ``model_tersedia`` baru benar setelah ``HermesRuntime.tanya()`` berhasil
    dan buktinya disimpan bersama di modul ini.
    """
    return HermesRuntime().health()
