"""Tool ``baca_cache``: menyimpan dan membaca hasil ``ambil_halaman`` di SQLite.

Cache bertahan setelah aplikasi ditutup karena disimpan dalam file database.
Tool ini MURNI lokal: tidak melakukan permintaan jaringan apa pun.

Sejak Open Web Research, cache berlaku lintas domain publik. URL kanonis,
waktu pengambilan, masa berlaku, hash konten, domain, jenis sumber, dan
metadata tanggal disimpan agar sitasi dapat diaudit. Masa berlaku dibedakan:
halaman UIR lebih lama, halaman dinamis (berita/pengumuman/jadwal) lebih singkat.

Pengguna dapat meminta pembaruan dengan ``baca_cache(url, refresh=True)``;
fungsi akan mengembalikan status ``perlu_refresh`` tanpa mengakses internet,
lalu pemanggil wajib memakai ``ambil_halaman``.
"""

import json
import logging
import sqlite3
import urllib.parse
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

from tools import web_access

LOGGER = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Konstanta yang mudah diubah
# ---------------------------------------------------------------------------

TTL_JAM = 24          # kompatibilitas pengujian/pemanggil lama
TTL_JAM_UIR = 24
TTL_JAM_RESMI = 12
TTL_JAM_AKADEMIK = 12
TTL_JAM_UMUM = 6
TTL_JAM_DINAMIS = 1
# Informasi pimpinan mudah berubah: jangan tampilkan data lama sebagai
# "terbaru" hanya karena masih dalam TTL umum. Sebaliknya sejarah/profil
# hampir tidak berubah sehingga tidak perlu diunduh ulang setiap hari.
TTL_JAM_PIMPINAN = 6
TTL_JAM_SEJARAH = 168

# Lokasi database relatif terhadap root proyek (induk folder ``tools``).
_PATH_DATABASE = Path(__file__).resolve().parent.parent / "database" / "cache.db"

MAX_URL = web_access.MAX_URL

STATUS_DITEMUKAN = "ditemukan"
STATUS_TIDAK_DITEMUKAN = "tidak_ditemukan"
STATUS_KEDALUWARSA = "kedaluwarsa"
STATUS_PERLU_REFRESH = "perlu_refresh"
STATUS_VALIDASI_GAGAL = "validasi_gagal"
STATUS_DATABASE_ERROR = "database_error"

STATUS_TERSIMPAN = "tersimpan"
STATUS_DATA_TIDAK_VALID = "data_tidak_valid"

_KOLOM_V2 = {
    "domain": "TEXT NOT NULL DEFAULT ''",
    "jenis": "TEXT NOT NULL DEFAULT 'umum'",
    "hash_konten": "TEXT NOT NULL DEFAULT ''",
    "content_type": "TEXT NOT NULL DEFAULT ''",
    "tanggal": "TEXT NOT NULL DEFAULT ''",
    "tanggal_pembaruan": "TEXT NOT NULL DEFAULT ''",
    "metadata": "TEXT NOT NULL DEFAULT '{}'",
}

_SQL_BUAT_TABEL = """
CREATE TABLE IF NOT EXISTS cache_halaman (
    url TEXT PRIMARY KEY,
    judul TEXT NOT NULL,
    teks TEXT NOT NULL,
    panjang INTEGER NOT NULL,
    waktu_pengambilan TEXT NOT NULL,
    waktu_cache TEXT NOT NULL
)
"""

_PATH_DINAMIS = (
    "berita", "news", "pengumuman", "agenda", "event", "jadwal",
    "pmb", "pendaftaran", "hasil", "pengumuman-hasil", "siaran-pers",
)
_PATH_PIMPINAN = ("pimpinan", "rektor", "leadership", "struktur-organisasi")
_PATH_AKADEMIK = ("program-pendidikan", "program-studi", "program studi", "akreditasi")
_PATH_SEJARAH = ("sejarah", "tentang-uir", "about-uir")


# ---------------------------------------------------------------------------
# Helper privat
# ---------------------------------------------------------------------------

def _sekarang():
    """Waktu UTC saat ini (dapat di-mock dalam pengujian)."""
    return datetime.now(timezone.utc)


def _iso(waktu):
    """Format ISO 8601 UTC dengan presisi detik."""
    return waktu.astimezone(timezone.utc).isoformat(timespec="seconds")


def _parse_waktu(teks):
    """Ubah string ISO menjadi datetime UTC; None bila tidak valid."""
    if not isinstance(teks, str) or not teks:
        return None
    try:
        hasil = datetime.fromisoformat(teks)
    except ValueError:
        return None
    if hasil.tzinfo is None:
        hasil = hasil.replace(tzinfo=timezone.utc)
    return hasil.astimezone(timezone.utc)


def ttl_untuk(url):
    """Masa berlaku cache dalam jam, berbeda menurut jenis dan jalur halaman."""
    jenis = web_access.jenis_sumber(url)
    if jenis == "uir":
        jalur = ""
        try:
            jalur = (urllib.parse.urlsplit(url).path or "").lower()
        except ValueError:
            jalur = ""
        # Pimpinan paling dinamis; berita/jadwal juga singkat.
        if any(segmen in jalur for segmen in _PATH_PIMPINAN):
            return TTL_JAM_PIMPINAN
        if any(segmen in jalur for segmen in _PATH_DINAMIS):
            return TTL_JAM_DINAMIS
        if any(segmen in jalur for segmen in _PATH_AKADEMIK):
            return TTL_JAM_AKADEMIK
        # Profil (termasuk visi/misi) dan sejarah sangat jarang berubah.
        if (
            any(segmen in jalur for segmen in _PATH_SEJARAH)
            or jalur.rstrip("/") in ("/profil", "/en/profile")
        ):
            return TTL_JAM_SEJARAH
        return TTL_JAM_UIR
    if jenis in ("pemerintah", "jurnal", "akademik"):
        return TTL_JAM_RESMI
    return TTL_JAM_UMUM


def _migrasi(koneksi):
    """Tambahkan kolom baru pada database lama tanpa menghapus data."""
    koneksi.execute(_SQL_BUAT_TABEL)
    ada = {
        str(baris[1]).lower()
        for baris in koneksi.execute("PRAGMA table_info(cache_halaman)").fetchall()
    }
    for nama, tipe in _KOLOM_V2.items():
        if nama not in ada:
            try:
                koneksi.execute(
                    "ALTER TABLE cache_halaman ADD COLUMN %s %s" % (nama, tipe)
                )
            except sqlite3.Error:
                LOGGER.debug("Kolom cache %s sudah ada atau gagal ditambah", nama)


def _koneksi():
    """Buka koneksi, pastikan folder/tabel/kolom ada. Pemanggil wajib menutupnya."""
    _PATH_DATABASE.parent.mkdir(parents=True, exist_ok=True)
    koneksi = sqlite3.connect(str(_PATH_DATABASE))
    koneksi.row_factory = sqlite3.Row
    # Verifikasi beberapa URL dapat berjalan paralel dan menulis cache;
    # beri waktu tunggu agar tidak langsung "database is locked".
    koneksi.execute("PRAGMA busy_timeout = 10000")
    _migrasi(koneksi)
    return koneksi


def _int_aman(nilai, bawaan=0):
    """Ubah metadata lama/rusak menjadi int tanpa melempar exception."""
    try:
        return int(nilai)
    except (TypeError, ValueError):
        return bawaan


def _hasil_baca(status, ok, url, data=None, waktu_cache="", kedaluwarsa=""):
    """Bangun dictionary hasil baca_cache yang aman untuk json.dumps()."""
    return {
        "ok": ok,
        "status": status,
        "url": url,
        "data": data,
        "waktu_cache": waktu_cache,
        "kedaluwarsa_pada": kedaluwarsa,
        "pesan": "",
    }


def _hasil_simpan(status, ok, url, pesan):
    """Bangun dictionary hasil simpan_cache yang aman untuk json.dumps()."""
    return {
        "ok": ok,
        "status": status,
        "url": url,
        "pesan": pesan,
    }


def _validasi(url):
    """Kembalikan (alamat_tervalidasi, pesan_gagal). Tidak pernah buat jaringan."""
    if not isinstance(url, str) or not url.strip() or len(url.strip()) > MAX_URL:
        return None, "URL harus berupa teks tidak kosong dan tidak terlalu panjang."
    alamat = web_access.validasi_url_publik(url)
    if alamat is None:
        return None, (
            "URL tidak valid: hanya HTTPS publik tanpa username/password dan "
            "tanpa port selain 443 yang diizinkan."
        )
    return alamat, ""


# ---------------------------------------------------------------------------
# API publik
# ---------------------------------------------------------------------------

def baca_cache(url, refresh=False):
    """Baca halaman dari cache bila masih berlaku.

    Tidak ada permintaan internet di dalam fungsi ini. ``refresh=True``
    memaksa pemanggil mengambil ulang halaman (status ``perlu_refresh``).
    """
    tampil = url if isinstance(url, str) else str(url)
    alamat, galat = _validasi(url)
    if alamat is None:
        hasil = _hasil_baca(STATUS_VALIDASI_GAGAL, False, tampil)
        hasil["pesan"] = galat
        return hasil

    if refresh:
        hasil = _hasil_baca(STATUS_PERLU_REFRESH, False, alamat)
        hasil["pesan"] = "Refresh diminta; ambil ulang halaman dengan ambil_halaman."
        return hasil

    try:
        with closing(_koneksi()) as koneksi:
            baris = koneksi.execute(
                """SELECT url, judul, teks, panjang, waktu_pengambilan, waktu_cache,
                          domain, jenis, hash_konten, content_type, tanggal,
                          tanggal_pembaruan, metadata
                   FROM cache_halaman WHERE url = ?""",
                (alamat,),
            ).fetchone()
    except (sqlite3.Error, OSError) as exc:
        LOGGER.warning("Gagal membaca cache: %s", exc)
        hasil = _hasil_baca(STATUS_DATABASE_ERROR, False, alamat)
        hasil["pesan"] = "Database cache tidak dapat dibaca: %s" % exc
        return hasil
    except Exception:
        LOGGER.exception("Kesalahan tak terduga saat membaca cache")
        hasil = _hasil_baca(STATUS_DATABASE_ERROR, False, alamat)
        hasil["pesan"] = "Terjadi kesalahan saat mengakses database cache."
        return hasil

    if baris is None:
        hasil = _hasil_baca(STATUS_TIDAK_DITEMUKAN, False, alamat)
        hasil["pesan"] = "Tidak ada cache untuk URL tersebut."
        return hasil

    dibuat = _parse_waktu(baris["waktu_cache"])
    if dibuat is None:
        hasil = _hasil_baca(STATUS_DATABASE_ERROR, False, alamat)
        hasil["pesan"] = "Data cache memiliki waktu yang tidak valid."
        return hasil

    jam = ttl_untuk(alamat)
    habis = dibuat + timedelta(hours=jam)
    umur_jam = max(0.0, (_sekarang() - dibuat).total_seconds() / 3600.0)

    metadata = {}
    try:
        if baris["metadata"]:
            metadata = json.loads(baris["metadata"])
    except (TypeError, ValueError):
        metadata = {}
    if not isinstance(metadata, dict):
        metadata = {}

    data = {
        "url": baris["url"],
        "judul": baris["judul"],
        "teks": baris["teks"],
        "panjang": baris["panjang"],
        "waktu": baris["waktu_pengambilan"],
        # Bedakan kapan kita mengambil dari kapan sumber dipublikasikan.
        "diambil_pada": baris["waktu_pengambilan"],
        "tanggal_publikasi": baris["tanggal"] or "",
        "domain": baris["domain"] or web_access.domain_dari_url(alamat),
        "jenis": baris["jenis"] or web_access.jenis_sumber(alamat),
        "prioritas": web_access.prioritas_sumber(alamat),
        "hash_konten": baris["hash_konten"] or web_access.hash_konten(baris["teks"]),
        "content_type": baris["content_type"] or "",
        "tanggal": baris["tanggal"] or "",
        "tanggal_pembaruan": baris["tanggal_pembaruan"] or "",
        "tidak_tepercaya": True,
    }
    data["bagian"] = (
        metadata.get("bagian") if isinstance(metadata.get("bagian"), list) else []
    )
    data["tabel"] = (
        metadata.get("tabel") if isinstance(metadata.get("tabel"), list) else []
    )
    data["jumlah_bagian"] = len(data["bagian"])
    data["panjang_lengkap"] = _int_aman(
        metadata.get("panjang_lengkap"), len(data["teks"])
    )
    data["panjang_mentah"] = _int_aman(metadata.get("panjang_mentah"), 0)
    hasil = _hasil_baca(
        STATUS_DITEMUKAN, True, alamat,
        data=data,
        waktu_cache=_iso(dibuat),
        kedaluwarsa=_iso(habis),
    )
    hasil["pesan"] = "Cache ditemukan dan masih berlaku."
    hasil["ttl_jam"] = jam
    hasil["umur_jam"] = round(umur_jam, 2)
    hasil["segar"] = True
    hasil["status_kebaruan"] = "segar"

    if _sekarang() >= habis:
        hasil = _hasil_baca(
            STATUS_KEDALUWARSA, False, alamat,
            data=data,
            waktu_cache=_iso(dibuat),
            kedaluwarsa=_iso(habis),
        )
        hasil["pesan"] = "Cache sudah melewati masa berlaku %d jam." % jam
        hasil["ttl_jam"] = jam
        hasil["umur_jam"] = round(umur_jam, 2)
        hasil["segar"] = False
        hasil["status_kebaruan"] = "kedaluwarsa"
        hasil["peringatan"] = (
            "Data cache sudah berumur %.1f jam (TTL %d jam). Jangan tampilkan "
            "sebagai informasi terkini; ambil ulang halaman untuk memastikan."
            % (umur_jam, jam)
        )
    return hasil


def simpan_cache(hasil):
    """Simpan/memperbarui cache dari dictionary hasil ``ambil_halaman``.

    Hanya hasil dengan ``ok=True`` dan ``status='berhasil'`` yang disimpan.
    Metadata tambahan (domain, jenis, hash, tanggal) disimpan bila tersedia;
    bila tidak tersedia, nilainya kosong dan tidak dikarang.
    """
    tampil = ""
    if isinstance(hasil, dict):
        tampil = hasil.get("url") if isinstance(hasil.get("url"), str) else str(hasil.get("url"))
    else:
        tampil = str(hasil)

    if not isinstance(hasil, dict):
        return _hasil_simpan(
            STATUS_DATA_TIDAK_VALID, False, tampil, "Hasil harus berupa dictionary."
        )

    alamat, galat = _validasi(hasil.get("url"))
    if alamat is None:
        return _hasil_simpan(STATUS_DATA_TIDAK_VALID, False, tampil, galat)

    if hasil.get("ok") is not True or hasil.get("status") != "berhasil":
        return _hasil_simpan(
            STATUS_DATA_TIDAK_VALID, False, alamat,
            "Hanya hasil dengan ok=True dan status='berhasil' yang disimpan.",
        )

    judul = hasil.get("judul", "")
    teks = hasil.get("teks")
    # ``ambil_halaman`` membatasi field ``teks`` agar kontrak lama tetap aman,
    # tetapi menyimpan versi lengkap di ``teks_lengkap``. Cache harus menyimpan
    # versi lengkap agar tidak mengulang pemotongan yang sama.
    lengkap = hasil.get("teks_lengkap")
    if isinstance(lengkap, str) and isinstance(teks, str) and len(lengkap) > len(teks):
        teks = lengkap
    if not isinstance(judul, str) or not isinstance(teks, str) or not teks.strip():
        return _hasil_simpan(
            STATUS_DATA_TIDAK_VALID, False, alamat,
            "Judul harus teks dan isi halaman tidak boleh kosong.",
        )

    panjang = hasil.get("panjang")
    if isinstance(panjang, bool) or not isinstance(panjang, int) or panjang < 0:
        panjang = len(teks)

    waktu_pengambilan = hasil.get("waktu")
    if _parse_waktu(waktu_pengambilan) is None:
        waktu_pengambilan = _iso(_sekarang())
    else:
        waktu_pengambilan = _iso(_parse_waktu(waktu_pengambilan))

    domain = hasil.get("domain")
    if not isinstance(domain, str) or not domain:
        domain = web_access.domain_dari_url(alamat)
    jenis = hasil.get("jenis")
    if not isinstance(jenis, str) or not jenis:
        jenis = web_access.jenis_sumber(alamat)
    hash_konten = hasil.get("hash_konten")
    if not isinstance(hash_konten, str) or not hash_konten:
        hash_konten = web_access.hash_konten(teks)
    content_type = hasil.get("content_type")
    if not isinstance(content_type, str):
        content_type = ""
    tanggal = hasil.get("tanggal")
    if not isinstance(tanggal, str):
        tanggal = ""
    tanggal_pembaruan = hasil.get("tanggal_pembaruan")
    if not isinstance(tanggal_pembaruan, str):
        tanggal_pembaruan = ""
    metadata = hasil.get("metadata")
    if not isinstance(metadata, dict):
        metadata = {
            "situs": hasil.get("situs", ""),
            "deskripsi": hasil.get("deskripsi", ""),
            "tanggal_sumber": hasil.get("tanggal_sumber", ""),
            "url_diminta": hasil.get("url_diminta", ""),
        }
    else:
        metadata = dict(metadata)

    # Simpan bagian dan ukuran asli agar pembacaan berikutnya dapat memilih
    # bagian relevan tanpa mengambil ulang halaman. Isinya tetap teks halaman.
    if isinstance(hasil.get("bagian"), list):
        metadata["bagian"] = hasil["bagian"]
    if isinstance(hasil.get("tabel"), list):
        metadata["tabel"] = hasil["tabel"]
    metadata["jumlah_bagian"] = len(metadata.get("bagian") or [])
    metadata["panjang_lengkap"] = len(teks)
    metadata["panjang_mentah"] = hasil.get("panjang_mentah") or 0

    try:
        with closing(_koneksi()) as koneksi:
            koneksi.execute(
                """INSERT INTO cache_halaman
                       (url, judul, teks, panjang, waktu_pengambilan, waktu_cache,
                        domain, jenis, hash_konten, content_type, tanggal,
                        tanggal_pembaruan, metadata)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(url) DO UPDATE SET
                       judul = excluded.judul,
                       teks = excluded.teks,
                       panjang = excluded.panjang,
                       waktu_pengambilan = excluded.waktu_pengambilan,
                       waktu_cache = excluded.waktu_cache,
                       domain = excluded.domain,
                       jenis = excluded.jenis,
                       hash_konten = excluded.hash_konten,
                       content_type = excluded.content_type,
                       tanggal = excluded.tanggal,
                       tanggal_pembaruan = excluded.tanggal_pembaruan,
                       metadata = excluded.metadata""",
                (
                    alamat, judul, teks, panjang, waktu_pengambilan,
                    _iso(_sekarang()), domain, jenis, hash_konten, content_type,
                    tanggal, tanggal_pembaruan,
                    json.dumps(metadata, ensure_ascii=False),
                ),
            )
            koneksi.commit()
    except (sqlite3.Error, OSError) as exc:
        LOGGER.warning("Gagal menyimpan cache: %s", exc)
        return _hasil_simpan(
            STATUS_DATABASE_ERROR, False, alamat,
            "Database cache tidak dapat ditulis: %s" % exc,
        )
    except Exception:
        LOGGER.exception("Kesalahan tak terduga saat menyimpan cache")
        return _hasil_simpan(
            STATUS_DATABASE_ERROR, False, alamat,
            "Terjadi kesalahan saat menulis database cache.",
        )

    return _hasil_simpan(
        STATUS_TERSIMPAN, True, alamat, "Hasil halaman berhasil disimpan ke cache."
    )
