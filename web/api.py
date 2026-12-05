"""Adapter API FastAPI untuk UIR AI Assistant.

Modul ini HANYA menjembatani frontend dengan :class:`app.orchestrator.Orkestrator`.
Tidak ada tool yang dipanggil langsung dari sini, tidak ada koneksi langsung ke
penyedia model selain lewat Orkestrator, dan tidak ada perubahan pada format
hasil internal.

Sesi disimpan sementara di memori. Artinya: bila server dimatikan, riwayat dan
bukti sesi ikut hilang. Ini disengaja agar tidak menambah penyimpanan privat.
"""

import json
import logging
import os
import re
import secrets
import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, Optional, Tuple

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.exceptions import HTTPException as StarletteHTTPException

from app import hermes_runtime, model_client, telemetri
from app.orchestrator import Orkestrator
from tools import web_access
from web.akun import AkunStore, NAMA_COOKIE, UMUR_SESI_HARI
from web.helpers import cek_model as cek_ollama, sumber_terverifikasi

LOGGER = logging.getLogger(__name__)

MAX_PERTANYAAN = 2000
MAX_SESI = 100
MAX_JUDUL = 200

SESSION_ID_RE = re.compile(r"^[A-Za-z0-9_-]{16,64}$")


class ChatMasuk(BaseModel):
    """Body ``POST /api/chat``.

    ``session_id`` boleh kosong pada pertanyaan pertama. Field dibiarkan longgar
    agar validasi pesan error bisa dibuat konsisten di dalam endpoint.
    """

    session_id: Optional[str] = None
    conversation_id: Optional[str] = None
    question: str = ""


class ResetMasuk(BaseModel):
    """Body ``POST /api/session/reset``."""

    session_id: Optional[str] = None


class MasukAkun(BaseModel):
    """Body login/daftar akun mahasiswa."""

    email: str = ""
    password: str = ""
    nama: str = ""


class _FrontendSPA(StaticFiles):
    """Sajikan aset Vite dan jatuhkan rute SPA ke index.html."""

    async def get_response(self, path, scope):
        try:
            return await super().get_response(path, scope)
        except StarletteHTTPException as galat:
            if galat.status_code != 404 or path.startswith(("api/", "assets/")):
                raise
            return await super().get_response("index.html", scope)


@dataclass
class _Sesi:
    """Satu sesi percakapan milik satu pengguna."""

    id: str
    orkestrator: Any
    runtime: Any = None
    kunci: threading.RLock = field(default_factory=threading.RLock)


class PenyimpananSesi:
    """Penyimpanan sesi dalam memori, aman untuk permintaan bersamaan."""

    def __init__(
        self,
        pembuat_orkestrator: Callable[[], Any] = Orkestrator,
        pembuat_runtime: Optional[Callable[[], Any]] = None,
    ):
        self._pembuat = pembuat_orkestrator
        self._pembuat_runtime = pembuat_runtime
        self._data: Dict[str, _Sesi] = {}
        self._kunci = threading.RLock()

    def _buat_terkunci(self) -> Tuple[str, _Sesi]:
        """Buat sesi baru. Pemanggil harus memegang ``self._kunci``."""
        while True:
            session_id = secrets.token_urlsafe(24)
            if session_id not in self._data:
                break

        if len(self._data) >= MAX_SESI:
            # dict menjaga urutan sisipan, jadi ini sesi paling lama.
            lama = next(iter(self._data))
            del self._data[lama]
            LOGGER.info("Sesi lama dibuang karena batas %d sesi tercapai.", MAX_SESI)

        sesi = _Sesi(
            id=session_id,
            orkestrator=self._pembuat(),
            runtime=self._pembuat_runtime() if self._pembuat_runtime else None,
        )
        self._data[session_id] = sesi
        return session_id, sesi

    def dapatkan(self, session_id: Optional[str]) -> Tuple[str, _Sesi]:
        """Ambil sesi yang dikenal, atau buat sesi baru yang ID-nya dibuat server."""
        if isinstance(session_id, str) and SESSION_ID_RE.fullmatch(session_id):
            with self._kunci:
                sesi = self._data.get(session_id)
                if sesi is not None:
                    return session_id, sesi

        # ID yang tidak dikenal tidak dipercaya. Kami mengeluarkan ID baru.
        with self._kunci:
            return self._buat_terkunci()

    def reset(self, session_id: Optional[str]) -> Tuple[str, _Sesi]:
        """Hapus sesi lama dan buat sesi baru dengan instance Orkestrator baru."""
        with self._kunci:
            if isinstance(session_id, str) and SESSION_ID_RE.fullmatch(session_id):
                self._data.pop(session_id, None)
            return self._buat_terkunci()


def _waktu():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _respons(status, pesan, http_status=200, **tambahan):
    isi = {
        "ok": bool(http_status < 400),
        "status": status,
        "pesan": pesan,
    }
    isi.update(tambahan)
    return JSONResponse(status_code=http_status, content=isi)


def _bersihkan_pertanyaan(nilai):
    """Kembalikan (pertanyaan, pesan_galat)."""
    if not isinstance(nilai, str):
        return None, "Pertanyaan harus berupa teks."
    pertanyaan = nilai.strip()
    if not pertanyaan:
        return None, "Pertanyaan tidak boleh kosong."
    if len(pertanyaan) > MAX_PERTANYAAN:
        return None, f"Pertanyaan terlalu panjang. Maksimal {MAX_PERTANYAAN} karakter."
    if "\x00" in pertanyaan:
        return None, "Pertanyaan mengandung karakter yang tidak diizinkan."
    return pertanyaan, ""


def _judul_sumber(orkestrator):
    """Peta URL -> judul dari bukti internal bila tersedia."""
    peta = {}
    bukti = getattr(orkestrator, "bukti", None) or []
    if not isinstance(bukti, (list, tuple)):
        return peta

    for rekam in bukti:
        if not isinstance(rekam, dict):
            continue
        url = web_access.validasi_url_publik(rekam.get("url"))
        judul = rekam.get("judul")
        if url and isinstance(judul, str) and judul.strip():
            peta[url] = judul.strip()[:MAX_JUDUL]
    return peta


def _status_sumber_api(hasil):
    """Status sumber per halaman, bukan sekadar daftar URL."""
    nilai = hasil.get("status_sumber")
    if not isinstance(nilai, dict):
        return {}

    aman = {}
    for url, detail in nilai.items():
        if not isinstance(detail, dict):
            continue
        aman[str(url)] = {
            kunci: detail.get(kunci)
            for kunci in (
                "retrieved", "read", "evidence", "used", "cited",
                "judul", "domain", "jenis", "tanggal", "hash_konten",
                "http", "panjang_teks", "skor", "alasan", "diwarisi",
            )
            if kunci in detail
        }
    return aman


def _log_status_sumber(session_id, status_sumber):
    """Log terstruktur per permintaan dan per halaman."""

    if not isinstance(status_sumber, dict):
        return

    LOGGER.info("status_sumber permintaan session=%s halaman=%d",
                session_id, len(status_sumber))

    for url, detail in status_sumber.items():
        if not isinstance(detail, dict):
            continue

        LOGGER.info("status_sumber halaman %s", json.dumps({
            "session": session_id,
            "url": url,
            "retrieved": bool(detail.get("retrieved")),
            "read": bool(detail.get("read")),
            "evidence": bool(detail.get("evidence")),
            "used": bool(detail.get("used")),
            "cited": bool(detail.get("cited")),
            "http": detail.get("http"),
            "panjang_teks": detail.get("panjang_teks", 0),
            "skor": detail.get("skor", 0.0),
            "alasan": detail.get("alasan", []),
        }, ensure_ascii=False, default=str))


def _sumber_api(hasil, orkestrator):
    """Hanya kembalikan URL yang sudah terverifikasi backend."""
    urls = sumber_terverifikasi(hasil)
    if not urls:
        return []

    judul = _judul_sumber(orkestrator)
    status = _status_sumber_api(hasil)
    keluaran = []

    for url in urls:
        item = {"url": url, "judul": judul.get(url, "")}
        detail = status.get(url)
        if detail:
            if not item["judul"] and isinstance(detail.get("judul"), str):
                item["judul"] = detail["judul"].strip()[:MAX_JUDUL]
            item["status"] = detail
        keluaran.append(item)

    return keluaran


def _kandidat_api(hasil):
    """Kandidat pencarian dipisahkan dari sumber terverifikasi.

    Kandidat belum dibaca, jadi tidak boleh dipakai sebagai sitasi. Field ini
    hanya membantu audit/eksplorasi dan tidak dimasukkan ke daftar ``sumber``.
    """
    nilai = hasil.get("sumber_kandidat")
    if not isinstance(nilai, list):
        return []

    status = _status_sumber_api(hasil)
    keluaran = []
    for url in nilai:
        alamat = web_access.validasi_url_publik(url)
        if not alamat or alamat in keluaran:
            continue
        detail = status.get(alamat) or {}
        if detail.get("read") or detail.get("cited"):
            continue
        item = {
            "url": alamat,
            "judul": detail.get("judul") if isinstance(detail.get("judul"), str) else "",
            "domain": detail.get("domain") or web_access.domain_dari_url(alamat),
            "jenis": detail.get("jenis") or web_access.jenis_sumber(alamat),
            "status": "kandidat",
        }
        keluaran.append(item)
    return keluaran


def create_app(
    pembuat_orkestrator: Callable[[], Any] = Orkestrator,
    penyimpanan: Optional[PenyimpananSesi] = None,
    direktori_frontend: Optional[Path] = None,
    pembuat_runtime: Optional[Callable[[], Any]] = None,
    runtime_aktif: Optional[str] = None,
    penyimpanan_akun: Optional[AkunStore] = None,
) -> FastAPI:
    """Buat aplikasi FastAPI. Parameter memudahkan pengujian tanpa jaringan."""
    app = FastAPI(
        title="UIR AI Assistant API",
        description="Adapter API untuk chatbot Agentic AI UIR.",
        version="1.0.0",
    )
    akun_store = penyimpanan_akun or AkunStore()
    app.state.akun_store = akun_store

    def _pengguna(request: Request):
        return akun_store.pengguna_dari_token(request.cookies.get(NAMA_COOKIE))

    def _pasang_cookie(respons: JSONResponse, token: str, request: Request):
        respons.set_cookie(
            NAMA_COOKIE,
            token,
            max_age=UMUR_SESI_HARI * 24 * 60 * 60,
            httponly=True,
            samesite="lax",
            secure=request.url.scheme == "https",
            path="/",
        )
        respons.headers["Cache-Control"] = "no-store"
        return respons

    def _tanpa_cache(respons: JSONResponse):
        respons.headers["Cache-Control"] = "no-store"
        return respons

    def _simpan_riwayat(pengguna, percakapan, pertanyaan, jawaban, sesi_agen):
        if not pengguna or not percakapan:
            return
        try:
            akun_store.simpan_pertukaran(
                pengguna["id"],
                percakapan["id"],
                pertanyaan,
                jawaban,
                sesi_agen,
            )
        except Exception:
            LOGGER.exception("Riwayat percakapan gagal disimpan")

    if runtime_aktif is None:
        runtime_aktif = os.environ.get("AGENT_RUNTIME", "hermes")
    # Injeksi orkestrator tiruan (unit test / modul demo) secara eksplisit
    # memilih runtime internal agar perilaku lama tetap teruji.
    if pembuat_orkestrator is not Orkestrator:
        runtime_aktif = "internal"
    runtime_aktif = "hermes" if str(runtime_aktif).lower() == "hermes" else "internal"
    app.state.agent_runtime = runtime_aktif

    if runtime_aktif == "hermes" and pembuat_runtime is None:
        pembuat_runtime = hermes_runtime.HermesRuntime
    pembuat = pembuat_runtime if runtime_aktif == "hermes" else None
    sesi_store = penyimpanan or PenyimpananSesi(pembuat_orkestrator, pembuat)

    @app.exception_handler(RequestValidationError)
    async def _validasi_gagal(request: Request, exc: RequestValidationError):
        return _respons(
            "validasi_gagal",
            "Permintaan tidak valid. Periksa format JSON yang dikirim.",
            400,
        )

    @app.exception_handler(Exception)
    async def _kesalahan_internal(request: Request, exc: Exception):
        LOGGER.exception("Kesalahan tak terduga pada API")
        return _respons(
            "kesalahan_internal",
            "Terjadi kesalahan internal. Detail telah dicatat dalam log.",
            500,
        )

    @app.post("/api/auth/register")
    def daftar_akun(body: MasukAkun, request: Request):
        try:
            pengguna = akun_store.daftar(body.email, body.password, body.nama)
        except ValueError as galat:
            return _respons("validasi_gagal", str(galat), 400)
        token = akun_store.buat_sesi(pengguna["id"])
        return _pasang_cookie(
            _respons(
                "berhasil",
                "Akun mahasiswa berhasil dibuat.",
                200,
                pengguna=pengguna,
            ),
            token,
            request,
        )

    @app.post("/api/auth/login")
    def login(body: MasukAkun, request: Request):
        pengguna = akun_store.masuk(body.email, body.password)
        if pengguna is None:
            return _tanpa_cache(
                _respons(
                    "belum_masuk",
                    "Email atau kata sandi salah.",
                    401,
                )
            )
        token = akun_store.buat_sesi(pengguna["id"])
        return _pasang_cookie(
            _respons("berhasil", "Berhasil masuk.", 200, pengguna=pengguna),
            token,
            request,
        )

    @app.post("/api/auth/logout")
    def logout(request: Request):
        akun_store.hapus_sesi(request.cookies.get(NAMA_COOKIE))
        respons = _tanpa_cache(_respons("berhasil", "Berhasil keluar.", 200))
        respons.delete_cookie(NAMA_COOKIE, path="/")
        return respons

    @app.get("/api/auth/me")
    def saya(request: Request):
        pengguna = _pengguna(request)
        if pengguna is None:
            return _tanpa_cache(
                _respons("belum_masuk", "Belum masuk.", 401)
            )
        return _tanpa_cache(
            _respons("berhasil", "", 200, pengguna=pengguna)
        )

    @app.get("/api/conversations")
    def daftar_percakapan(request: Request):
        pengguna = _pengguna(request)
        if pengguna is None:
            return _tanpa_cache(
                _respons("belum_masuk", "Silakan masuk terlebih dahulu.", 401)
            )
        return _tanpa_cache(
            _respons(
                "berhasil",
                "",
                200,
                conversations=akun_store.daftar_percakapan(pengguna["id"]),
            )
        )

    @app.get("/api/conversations/{percakapan_id}")
    def detail_percakapan(percakapan_id: str, request: Request):
        pengguna = _pengguna(request)
        if pengguna is None:
            return _tanpa_cache(
                _respons("belum_masuk", "Silakan masuk terlebih dahulu.", 401)
            )
        percakapan = akun_store.ambil_percakapan(
            pengguna["id"], percakapan_id
        )
        if percakapan is None:
            return _respons("tidak_ditemukan", "Percakapan tidak ditemukan.", 404)
        return _tanpa_cache(
            _respons("berhasil", "", 200, conversation=percakapan)
        )

    @app.delete("/api/conversations/{percakapan_id}")
    def hapus_percakapan(percakapan_id: str, request: Request):
        pengguna = _pengguna(request)
        if pengguna is None:
            return _tanpa_cache(
                _respons("belum_masuk", "Silakan masuk terlebih dahulu.", 401)
            )
        if not akun_store.hapus_percakapan(pengguna["id"], percakapan_id):
            return _respons("tidak_ditemukan", "Percakapan tidak ditemukan.", 404)
        return _tanpa_cache(
            _respons("berhasil", "Percakapan dihapus.", 200)
        )

    @app.get("/api/health")
    def health():
        try:
            if runtime_aktif == "hermes":
                status = hermes_runtime.health()
            else:
                status = cek_ollama()
        except Exception:
            LOGGER.exception("Pemeriksaan penyedia model gagal")
            # Jangan salah melaporkan Ollama saat konfigurasi aktif TokenHarbor.
            aktif = model_client.penyedia_aktif()
            status = {
                "ok": False,
                "model": model_client.DEEPSEEK_MODEL,
                "model_api": "",
                "model_tersedia": False,
                "penyedia": aktif,
                "lokal": aktif == "ollama",
                "pesan": "Pemeriksaan penyedia model gagal.",
            }

        # Status lama (sebelum migrasi) hanya berisi data Ollama. Jika kedua
        # field penyedia tidak ada, perlakukan sebagai rollback Ollama agar
        # kontrak lama tetap berfungsi. Untuk API cloud, field lokal berasal
        # dari cek_model dan bernilai False.
        penyedia = status.get("penyedia")
        lokal = status.get("lokal")
        if penyedia is None and lokal is None:
            penyedia, lokal = "ollama", True
        else:
            penyedia = penyedia or ("ollama" if lokal else "deepseek")
            lokal = bool(lokal) if lokal is not None else penyedia == "ollama"

        return {
            "ok": bool(status.get("ok")),
            "model": status.get("model", ""),
            # ID model dari metadata penyedia (/models), bila tersedia.
            "model_api": status.get("model_api", ""),
            "model_tersedia": bool(status.get("model_tersedia")),
            "penyedia": penyedia,
            # Tetap disertakan untuk klien lama, namun nilainya mengikuti
            # penyedia aktif, bukan diforce true.
            "lokal": bool(lokal),
            "agent_runtime": runtime_aktif,
            "pesan": status.get("pesan", ""),
            "waktu": _waktu(),
        }

    @app.post("/api/chat")
    def chat(body: ChatMasuk, request: Request):
        telemetri.mulai()
        telemetri.tandai("api_terima")
        pengguna = _pengguna(request)
        percakapan = None

        def tambahan_riwayat():
            if not percakapan:
                return {}
            return {
                "conversation_id": percakapan["id"],
                "judul": percakapan["judul"],
            }

        try:
            with telemetri.ukur("validasi"):
                pertanyaan, galat = _bersihkan_pertanyaan(body.question)
            telemetri.tandai("validasi_selesai")
            if galat:
                return _respons("validasi_gagal", galat, 400)

            sesi_masukan = body.session_id
            if body.conversation_id:
                if pengguna is None:
                    return _respons(
                        "belum_masuk",
                        "Silakan masuk untuk membuka percakapan tersimpan.",
                        401,
                    )
                percakapan = akun_store.ambil_percakapan(
                    pengguna["id"], body.conversation_id
                )
                if percakapan is None:
                    return _respons(
                        "tidak_ditemukan",
                        "Percakapan tidak ditemukan.",
                        404,
                    )
                sesi_masukan = (
                    akun_store.sesi_percakapan(
                        pengguna["id"], body.conversation_id
                    )
                    or body.session_id
                )
            elif pengguna is not None:
                percakapan = akun_store.buat_percakapan(
                    pengguna["id"], pertanyaan
                )

            with telemetri.ukur("pengambilan_sesi"):
                session_id, sesi = sesi_store.dapatkan(sesi_masukan)
            telemetri.tandai("sesi_selesai")

            try:
                # Kunci per sesi mencegah dua permintaan mengubah sesi yang sama
                # secara bersamaan. Agent runtime dipilih sekali per aplikasi.
                with sesi.kunci:
                    if runtime_aktif == "hermes":
                        if sesi.runtime is None:
                            raise RuntimeError("Runtime Hermes tidak tersedia untuk sesi ini.")
                        telemetri.tandai("hermes_mulai")
                        hasil = sesi.runtime.tanya(pertanyaan, session_id)
                        telemetri.tandai("hermes_selesai")
                    else:
                        telemetri.tandai("orkestrator_mulai")
                        hasil = sesi.orkestrator.tanya(pertanyaan)
                        telemetri.tandai("orkestrator_selesai")
            except Exception:
                LOGGER.exception("Agent runtime gagal memproses pertanyaan")
                waktu = _waktu()
                performansi = telemetri.selesai()
                _simpan_riwayat(
                    pengguna,
                    percakapan,
                    pertanyaan,
                    {
                        "konten": "",
                        "sumber": [],
                        "status": "kesalahan_internal",
                        "ok": False,
                        "waktu": waktu,
                        "performansi": performansi,
                        "langkah": 0,
                    },
                    session_id,
                )
                return _respons(
                    "kesalahan_internal",
                    "Terjadi kesalahan internal. Detail telah dicatat dalam log.",
                    500,
                    session_id=session_id,
                    jawaban="",
                    sumber=[],
                    performansi=performansi,
                    **tambahan_riwayat(),
                )

            if not isinstance(hasil, dict):
                waktu = _waktu()
                performansi = telemetri.selesai()
                _simpan_riwayat(
                    pengguna,
                    percakapan,
                    pertanyaan,
                    {
                        "konten": "",
                        "sumber": [],
                        "status": "respons_tidak_valid",
                        "ok": False,
                        "waktu": waktu,
                        "performansi": performansi,
                        "langkah": 0,
                    },
                    session_id,
                )
                return _respons(
                    "respons_tidak_valid",
                    "Hasil Orkestrator tidak dapat dibaca.",
                    500,
                    session_id=session_id,
                    jawaban="",
                    sumber=[],
                    performansi=performansi,
                    **tambahan_riwayat(),
                )

            try:
                langkah = int(hasil.get("langkah", 0))
            except (TypeError, ValueError):
                langkah = 0

            telemetri.tambah("langkah", langkah)

            jawaban = hasil.get("jawaban")
            pesan = hasil.get("pesan")

            status_sumber = _status_sumber_api(hasil)
            _log_status_sumber(session_id, status_sumber)
            telemetri.tandai("respons_siap")
            trace_id = telemetri.aktif()["trace_id"] if telemetri.aktif() else ""
            waktu = _waktu()
            sumber = _sumber_api(hasil, sesi.orkestrator)
            kandidat = _kandidat_api(hasil)
            performansi = telemetri.selesai()

            _simpan_riwayat(
                pengguna,
                percakapan,
                pertanyaan,
                {
                    "konten": str(jawaban) if isinstance(jawaban, str) else "",
                    "sumber": sumber,
                    "status": str(hasil.get("status", "")),
                    "ok": bool(hasil.get("ok")),
                    "waktu": waktu,
                    "performansi": performansi,
                    "langkah": langkah,
                },
                session_id,
            )

            telemetri.tandai("respons_kirim")
            return _respons(
                str(hasil.get("status", "")),
                str(pesan) if pesan else "",
                200,
                session_id=session_id,
                jawaban=str(jawaban) if isinstance(jawaban, str) else "",
                sumber=sumber,
                kandidat=kandidat,
                status_sumber=status_sumber,
                langkah=langkah,
                waktu=waktu,
                performansi=performansi,
                trace_id=trace_id,
                agent_runtime=runtime_aktif,
                detail_model=hasil.get("runtime") if isinstance(hasil.get("runtime"), dict) else {},
                **tambahan_riwayat(),
                # ok mengikuti hasil agent runtime, bukan status HTTP.
                **{"ok": bool(hasil.get("ok"))},
            )
        finally:
            # Pastikan konteks thread dibersihkan walau ada return lebih awal.
            telemetri.selesai()

    @app.post("/api/session/reset")
    def reset(body: ResetMasuk):
        session_id, _ = sesi_store.reset(body.session_id)
        return _respons(
            "berhasil",
            "Percakapan baru dimulai. Riwayat sesi hanya disimpan sementara.",
            200,
            session_id=session_id,
        )

    @app.api_route(
        "/api/{jalur:path}",
        methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    )
    def api_tidak_dikenal(jalur: str):
        return _respons(
            "tidak_ditemukan",
            f"Endpoint API tidak ditemukan: {jalur}",
            404,
        )

    folder = direktori_frontend
    if folder is None:
        folder = Path(__file__).resolve().parent.parent / "frontend" / "dist"

    # Frontend belum tentu ada saat pengujian API dijalankan.
    if folder.is_dir():
        app.mount(
            "/",
            _FrontendSPA(directory=str(folder), html=True),
            name="frontend",
        )

    return app


app = create_app()


if __name__ == "__main__":
    # Satu perintah untuk demonstrasi: python -m web.api
    import uvicorn

    uvicorn.run("web.api:app", host="127.0.0.1", port=8000, log_level="info")
