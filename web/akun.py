"""Akun mahasiswa, sesi login, dan riwayat percakapan berbasis SQLite.

Modul ini hanya mengelola data akun dan riwayat. Penalaran chatbot tetap
berada di runtime agen; tidak ada panggilan model atau tool dari sini.
"""

import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DATABASE = ROOT / "database" / "aura.db"
NAMA_COOKIE = "aura_session"
UMUR_SESI_HARI = 30
MIN_PANJANG_SANDI = 8
MAX_PANJANG_SANDI = 128
ITERASI_SANDI = 600_000
EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[^@\s]{2,}$")

SKEMA = """
CREATE TABLE IF NOT EXISTS pengguna (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email TEXT NOT NULL UNIQUE COLLATE NOCASE,
    nama TEXT NOT NULL DEFAULT '',
    kata_sandi TEXT NOT NULL,
    dibuat TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sesi_login (
    token_hash TEXT PRIMARY KEY,
    pengguna_id INTEGER NOT NULL REFERENCES pengguna(id) ON DELETE CASCADE,
    kedaluwarsa TEXT NOT NULL,
    dibuat TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_sesi_login_pengguna ON sesi_login(pengguna_id);

CREATE TABLE IF NOT EXISTS percakapan (
    id TEXT PRIMARY KEY,
    pengguna_id INTEGER NOT NULL REFERENCES pengguna(id) ON DELETE CASCADE,
    judul TEXT NOT NULL DEFAULT 'Percakapan baru',
    sesi_agen TEXT,
    dibuat TEXT NOT NULL,
    diperbarui TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_percakapan_pengguna
    ON percakapan(pengguna_id, diperbarui DESC);

CREATE TABLE IF NOT EXISTS pesan (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    percakapan_id TEXT NOT NULL REFERENCES percakapan(id) ON DELETE CASCADE,
    peran TEXT NOT NULL CHECK (peran IN ('user', 'assistant')),
    konten TEXT NOT NULL DEFAULT '',
    sumber TEXT NOT NULL DEFAULT '[]',
    status TEXT NOT NULL DEFAULT '',
    ok INTEGER NOT NULL DEFAULT 1,
    meta TEXT NOT NULL DEFAULT '{}',
    dibuat TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_pesan_percakapan ON pesan(percakapan_id, id);
"""


def _waktu() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _hash_sandi(sandi: str) -> str:
    garam = secrets.token_bytes(16)
    turunan = hashlib.pbkdf2_hmac(
        "sha256", sandi.encode("utf-8"), garam, ITERASI_SANDI
    )
    return "pbkdf2_sha256${}${}${}".format(
        ITERASI_SANDI, garam.hex(), turunan.hex()
    )


def _cocok_sandi(sandi: str, tersimpan: str) -> bool:
    try:
        algoritma, iterasi, garam, turunan = tersimpan.split("$", 3)
        if algoritma != "pbkdf2_sha256":
            return False
        hasil = hashlib.pbkdf2_hmac(
            "sha256",
            sandi.encode("utf-8"),
            bytes.fromhex(garam),
            int(iterasi),
        )
        return hmac.compare_digest(hasil.hex(), turunan)
    except (TypeError, ValueError):
        return False


def _normalisasi_email(email: Any) -> str:
    if not isinstance(email, str):
        raise ValueError("Email tidak valid.")
    hasil = email.strip().lower()
    if len(hasil) > 254 or not EMAIL_RE.fullmatch(hasil):
        raise ValueError("Email tidak valid.")
    return hasil


def _validasi_sandi(sandi: Any) -> str:
    if not isinstance(sandi, str):
        raise ValueError("Kata sandi tidak valid.")
    if "\x00" in sandi:
        raise ValueError("Kata sandi mengandung karakter yang tidak diizinkan.")
    if len(sandi) < MIN_PANJANG_SANDI:
        raise ValueError(
            "Kata sandi minimal {} karakter.".format(MIN_PANJANG_SANDI)
        )
    if len(sandi) > MAX_PANJANG_SANDI:
        raise ValueError("Kata sandi terlalu panjang.")
    return sandi


def _judul_dari(pertanyaan: str) -> str:
    teks = " ".join(str(pertanyaan or "").split())
    if not teks:
        return "Percakapan baru"
    return teks[:60].rstrip() + ("..." if len(teks) > 60 else "")


def _json_aman(nilai: Any, bawaan: Any) -> Any:
    try:
        return json.loads(nilai) if isinstance(nilai, str) else bawaan
    except (TypeError, ValueError):
        return bawaan


def _baris_pengguna(baris: sqlite3.Row) -> Dict[str, Any]:
    return {
        "id": int(baris["id"]),
        "email": str(baris["email"]),
        "nama": str(baris["nama"] or ""),
    }


class AkunStore:
    """Penyimpanan akun dan riwayat; satu file SQLite per aplikasi."""

    def __init__(self, path: Optional[Path] = None):
        self.path = Path(path or os.environ.get("AURA_DB_PATH") or DEFAULT_DATABASE)
        self._siap = False
        self._kunci = threading.RLock()

    def _siapkan(self) -> None:
        if self._siap:
            return
        with self._kunci:
            if self._siap:
                return
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self._koneksi() as koneksi:
                koneksi.executescript(SKEMA)
            self._siap = True

    @contextmanager
    def _koneksi(self):
        koneksi = sqlite3.connect(str(self.path), timeout=10)
        koneksi.row_factory = sqlite3.Row
        koneksi.execute("PRAGMA foreign_keys = ON")
        koneksi.execute("PRAGMA busy_timeout = 5000")
        try:
            yield koneksi
            koneksi.commit()
        except Exception:
            koneksi.rollback()
            raise
        finally:
            koneksi.close()

    def daftar(self, email: Any, sandi: Any, nama: Any = "") -> Dict[str, Any]:
        self._siapkan()
        email_bersih = _normalisasi_email(email)
        sandi_bersih = _validasi_sandi(sandi)
        nama_bersih = " ".join(str(nama or "").split())[:120]
        waktu = _waktu()
        try:
            with self._koneksi() as koneksi:
                kursor = koneksi.execute(
                    "INSERT INTO pengguna (email, nama, kata_sandi, dibuat) "
                    "VALUES (?, ?, ?, ?)",
                    (email_bersih, nama_bersih, _hash_sandi(sandi_bersih), waktu),
                )
                pengguna_id = int(kursor.lastrowid)
        except sqlite3.IntegrityError as galat:
            raise ValueError("Email sudah terdaftar.") from galat
        return {"id": pengguna_id, "email": email_bersih, "nama": nama_bersih}

    def masuk(self, email: Any, sandi: Any) -> Optional[Dict[str, Any]]:
        self._siapkan()
        try:
            email_bersih = _normalisasi_email(email)
        except ValueError:
            return None
        if not isinstance(sandi, str) or not sandi:
            return None
        with self._koneksi() as koneksi:
            baris = koneksi.execute(
                "SELECT * FROM pengguna WHERE email = ?", (email_bersih,)
            ).fetchone()
        if baris is None or not _cocok_sandi(sandi, str(baris["kata_sandi"])):
            return None
        return _baris_pengguna(baris)

    def buat_sesi(self, pengguna_id: int) -> str:
        self._siapkan()
        token = secrets.token_urlsafe(32)
        sekarang = datetime.now(timezone.utc)
        kedaluwarsa = sekarang + timedelta(days=UMUR_SESI_HARI)
        with self._koneksi() as koneksi:
            koneksi.execute(
                "DELETE FROM sesi_login WHERE kedaluwarsa <= ?",
                (sekarang.isoformat(timespec="seconds"),),
            )
            koneksi.execute(
                "INSERT INTO sesi_login "
                "(token_hash, pengguna_id, kedaluwarsa, dibuat) "
                "VALUES (?, ?, ?, ?)",
                (
                    _hash_token(token),
                    int(pengguna_id),
                    kedaluwarsa.isoformat(timespec="seconds"),
                    sekarang.isoformat(timespec="seconds"),
                ),
            )
        return token

    def pengguna_dari_token(self, token: Optional[str]) -> Optional[Dict[str, Any]]:
        if not isinstance(token, str) or not token:
            return None
        self._siapkan()
        sekarang = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with self._koneksi() as koneksi:
            baris = koneksi.execute(
                "SELECT p.* FROM sesi_login s "
                "JOIN pengguna p ON p.id = s.pengguna_id "
                "WHERE s.token_hash = ? AND s.kedaluwarsa > ?",
                (_hash_token(token), sekarang),
            ).fetchone()
        return _baris_pengguna(baris) if baris else None

    def hapus_sesi(self, token: Optional[str]) -> None:
        if not isinstance(token, str) or not token:
            return
        self._siapkan()
        with self._koneksi() as koneksi:
            koneksi.execute(
                "DELETE FROM sesi_login WHERE token_hash = ?",
                (_hash_token(token),),
            )

    def daftar_percakapan(self, pengguna_id: int) -> List[Dict[str, Any]]:
        self._siapkan()
        with self._koneksi() as koneksi:
            baris = koneksi.execute(
                "SELECT p.id, p.judul, p.dibuat, p.diperbarui, "
                "COUNT(m.id) AS jumlah_pesan "
                "FROM percakapan p "
                "LEFT JOIN pesan m ON m.percakapan_id = p.id "
                "WHERE p.pengguna_id = ? "
                "GROUP BY p.id "
                "ORDER BY p.diperbarui DESC",
                (int(pengguna_id),),
            ).fetchall()
        return [
            {
                "id": str(item["id"]),
                "judul": str(item["judul"]),
                "dibuat": str(item["dibuat"]),
                "diperbarui": str(item["diperbarui"]),
                "jumlah_pesan": int(item["jumlah_pesan"] or 0),
            }
            for item in baris
        ]

    def _ambil_baris_percakapan(
        self, koneksi: sqlite3.Connection, pengguna_id: int, percakapan_id: str
    ) -> Optional[sqlite3.Row]:
        return koneksi.execute(
            "SELECT * FROM percakapan WHERE id = ? AND pengguna_id = ?",
            (percakapan_id, int(pengguna_id)),
        ).fetchone()

    def ambil_percakapan(
        self, pengguna_id: int, percakapan_id: str
    ) -> Optional[Dict[str, Any]]:
        self._siapkan()
        with self._koneksi() as koneksi:
            baris = self._ambil_baris_percakapan(
                koneksi, pengguna_id, str(percakapan_id)
            )
            if baris is None:
                return None
            pesan = koneksi.execute(
                "SELECT * FROM pesan WHERE percakapan_id = ? ORDER BY id ASC",
                (str(percakapan_id),),
            ).fetchall()
        keluaran = {
            "id": str(baris["id"]),
            "judul": str(baris["judul"]),
            "dibuat": str(baris["dibuat"]),
            "diperbarui": str(baris["diperbarui"]),
            "pesan": [],
        }
        for item in pesan:
            meta = _json_aman(item["meta"], {})
            if not isinstance(meta, dict):
                meta = {}
            keluaran["pesan"].append({
                "id": int(item["id"]),
                "peran": str(item["peran"]),
                "konten": str(item["konten"] or ""),
                "sumber": _json_aman(item["sumber"], []),
                "status": str(item["status"] or ""),
                "ok": bool(item["ok"]),
                "waktu": str(item["dibuat"]),
                "performansi": meta.get("performansi") or {},
                "langkah": meta.get("langkah") or 0,
            })
        return keluaran

    def buat_percakapan(
        self, pengguna_id: int, pertanyaan: str = ""
    ) -> Dict[str, Any]:
        self._siapkan()
        percakapan_id = secrets.token_urlsafe(12)
        waktu = _waktu()
        judul = _judul_dari(pertanyaan)
        with self._koneksi() as koneksi:
            koneksi.execute(
                "INSERT INTO percakapan "
                "(id, pengguna_id, judul, sesi_agen, dibuat, diperbarui) "
                "VALUES (?, ?, ?, NULL, ?, ?)",
                (percakapan_id, int(pengguna_id), judul, waktu, waktu),
            )
        return {
            "id": percakapan_id,
            "judul": judul,
            "dibuat": waktu,
            "diperbarui": waktu,
            "sesi_agen": None,
        }

    def sesi_percakapan(
        self, pengguna_id: int, percakapan_id: str
    ) -> Optional[str]:
        self._siapkan()
        with self._koneksi() as koneksi:
            baris = self._ambil_baris_percakapan(
                koneksi, pengguna_id, str(percakapan_id)
            )
        return str(baris["sesi_agen"]) if baris and baris["sesi_agen"] else None

    def hapus_percakapan(self, pengguna_id: int, percakapan_id: str) -> bool:
        self._siapkan()
        with self._koneksi() as koneksi:
            kursor = koneksi.execute(
                "DELETE FROM percakapan WHERE id = ? AND pengguna_id = ?",
                (str(percakapan_id), int(pengguna_id)),
            )
        return kursor.rowcount > 0

    def simpan_pertukaran(
        self,
        pengguna_id: int,
        percakapan_id: str,
        pertanyaan: str,
        jawaban: Dict[str, Any],
        sesi_agen: str,
    ) -> bool:
        """Simpan satu pasang pesan dan perbarui sesi percakapan."""
        self._siapkan()
        waktu = str(jawaban.get("waktu") or _waktu())
        meta = {
            "performansi": jawaban.get("performansi") or {},
            "langkah": jawaban.get("langkah") or 0,
        }
        with self._koneksi() as koneksi:
            baris = self._ambil_baris_percakapan(
                koneksi, pengguna_id, str(percakapan_id)
            )
            if baris is None:
                return False
            jumlah_user = koneksi.execute(
                "SELECT COUNT(*) FROM pesan "
                "WHERE percakapan_id = ? AND peran = 'user'",
                (str(percakapan_id),),
            ).fetchone()[0]
            if jumlah_user == 0:
                koneksi.execute(
                    "UPDATE percakapan SET judul = ? WHERE id = ?",
                    (_judul_dari(pertanyaan), str(percakapan_id)),
                )
            koneksi.execute(
                "INSERT INTO pesan "
                "(percakapan_id, peran, konten, sumber, status, ok, meta, dibuat) "
                "VALUES (?, 'user', ?, '[]', '', 1, '{}', ?)",
                (str(percakapan_id), str(pertanyaan), waktu),
            )
            koneksi.execute(
                "INSERT INTO pesan "
                "(percakapan_id, peran, konten, sumber, status, ok, meta, dibuat) "
                "VALUES (?, 'assistant', ?, ?, ?, ?, ?, ?)",
                (
                    str(percakapan_id),
                    str(jawaban.get("konten") or ""),
                    json.dumps(jawaban.get("sumber") or [], ensure_ascii=False),
                    str(jawaban.get("status") or ""),
                    1 if jawaban.get("ok") else 0,
                    json.dumps(meta, ensure_ascii=False),
                    waktu,
                ),
            )
            koneksi.execute(
                "UPDATE percakapan SET sesi_agen = ?, diperbarui = ? WHERE id = ?",
                (str(sesi_agen), waktu, str(percakapan_id)),
            )
        return True
