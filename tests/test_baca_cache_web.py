"""Pengujian unit cache lintas domain ``tools.baca_cache``.

Database diarahkan ke folder sementara agar cache asli proyek tidak tersentuh
dan setiap pengujian berdiri sendiri.
"""

import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from tools import baca_cache as modul


class _BasisCache(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.dbpath = Path(self.temp.name) / "cache.db"
        patcher = mock.patch.object(modul, "_PATH_DATABASE", self.dbpath)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _hasil(self, url, teks="Isi halaman yang bermakna.", **tambahan):
        hasil = {
            "ok": True,
            "status": "berhasil",
            "url": url,
            "judul": "Judul Halaman",
            "teks": teks,
            "panjang": len(teks),
            "waktu": "2026-01-01T00:00:00+00:00",
        }
        hasil.update(tambahan)
        return hasil


class UjiValidasi(_BasisCache):
    def test_url_tidak_aman_ditolak(self):
        for url in (
            "http://uir.ac.id/",
            "https://127.0.0.1/",
            "https://uir.ac.id:8443/",
            "https://uir.ac.id.evil.example/",
            "",
            None,
        ):
            with self.subTest(url=url):
                hasil = modul.baca_cache(url)
                self.assertFalse(hasil["ok"])
                self.assertEqual(hasil["status"], "validasi_gagal")

    def test_url_eksternal_aman_diterima(self):
        hasil = modul.baca_cache("https://example.com/paper")
        self.assertEqual(hasil["status"], "tidak_ditemukan")
        self.assertEqual(hasil["url"], "https://example.com/paper")

    def test_refresh_tanpa_jaringan(self):
        hasil = modul.baca_cache("https://uir.ac.id/profil/", refresh=True)
        self.assertFalse(hasil["ok"])
        self.assertEqual(hasil["status"], "perlu_refresh")
        self.assertIn("ambil_halaman", hasil["pesan"])


class UjiSimpanDanBaca(_BasisCache):
    def test_simpan_lalu_baca_metadata_lengkap(self):
        url = "https://uir.ac.id/profil/"
        teks = "Visi UIR adalah menjadi universitas Islam terkemuka."
        simpan = modul.simpan_cache(self._hasil(
            url, teks,
            domain="uir.ac.id", jenis="uir",
            tanggal="2025-01-02", tanggal_pembaruan="2025-02-03",
            hash_konten="hash-uji", content_type="text/html",
            metadata={"situs": "UIR"},
        ))
        self.assertTrue(simpan["ok"])
        self.assertEqual(simpan["status"], "tersimpan")

        baca = modul.baca_cache(url)
        self.assertTrue(baca["ok"])
        self.assertEqual(baca["status"], "ditemukan")
        data = baca["data"]
        self.assertEqual(data["url"], url)
        self.assertEqual(data["teks"], teks)
        self.assertEqual(data["domain"], "uir.ac.id")
        self.assertEqual(data["jenis"], "uir")
        self.assertEqual(data["hash_konten"], "hash-uji")
        self.assertEqual(data["tanggal"], "2025-01-02")
        self.assertEqual(data["tanggal_pembaruan"], "2025-02-03")
        self.assertTrue(data["tidak_tepercaya"])
        self.assertTrue(baca["waktu_cache"])
        self.assertTrue(baca["kedaluwarsa_pada"])
        self.assertEqual(baca["ttl_jam"], modul.ttl_untuk(url))
        self.assertTrue(baca["segar"])
        self.assertEqual(baca["status_kebaruan"], "segar")
        self.assertIn("umur_jam", baca)
        self.assertEqual(data["diambil_pada"], data["waktu"])
        self.assertEqual(data["tanggal_publikasi"], "2025-01-02")

    def test_cache_lintas_domain(self):
        url = "https://example.com/paper"
        self.assertTrue(modul.simpan_cache(self._hasil(url))["ok"])
        baca = modul.baca_cache(url)
        self.assertTrue(baca["ok"])
        self.assertEqual(baca["data"]["domain"], "example.com")
        self.assertEqual(baca["data"]["jenis"], "umum")
        self.assertEqual(baca["ttl_jam"], modul.TTL_JAM_UMUM)

    def test_hash_dihitung_bila_tidak_diberikan(self):
        url = "https://example.com/x"
        teks = "Teks untuk hash."
        self.assertTrue(modul.simpan_cache(self._hasil(url, teks))["ok"])
        baca = modul.baca_cache(url)
        from tools import web_access
        self.assertEqual(baca["data"]["hash_konten"], web_access.hash_konten(teks))

    def test_data_tidak_valid_tidak_disimpan(self):
        kasus = [
            None,
            {"ok": True, "status": "berhasil", "url": "https://uir.ac.id/x"},
            {"ok": False, "status": "gagal", "url": "https://uir.ac.id/x"},
            {"ok": True, "status": "berhasil", "url": "https://uir.ac.id/x",
             "judul": "J", "teks": "   "},
            {"ok": True, "status": "berhasil", "url": "https://uir.ac.id/x",
             "judul": 123, "teks": "isi"},
        ]
        for data in kasus:
            with self.subTest(data=data):
                hasil = modul.simpan_cache(data)
                self.assertFalse(hasil["ok"])
                self.assertEqual(hasil["status"], "data_tidak_valid")

    def test_simpan_ulang_memperbarui_bukan_menggandakan(self):
        url = "https://uir.ac.id/berita/x"
        self.assertTrue(modul.simpan_cache(self._hasil(url, "Versi satu."))["ok"])
        self.assertTrue(modul.simpan_cache(self._hasil(url, "Versi dua."))["ok"])
        baca = modul.baca_cache(url)
        self.assertEqual(baca["data"]["teks"], "Versi dua.")
        with closing(sqlite3.connect(str(self.dbpath))) as koneksi:
            jumlah = koneksi.execute(
                "SELECT COUNT(*) FROM cache_halaman WHERE url = ?", (url,)
            ).fetchone()[0]
        self.assertEqual(jumlah, 1)


class UjiMasaBerlaku(_BasisCache):
    def test_ttl_berbeda_menurut_jenis_dan_jalur(self):
        self.assertEqual(
            modul.ttl_untuk("https://uir.ac.id/profil/"), modul.TTL_JAM_SEJARAH
        )
        self.assertEqual(
            modul.ttl_untuk("https://uir.ac.id/profil/pimpinan-uir/"),
            modul.TTL_JAM_PIMPINAN,
        )
        self.assertEqual(
            modul.ttl_untuk("https://uir.ac.id/program-pendidikan/"),
            modul.TTL_JAM_AKADEMIK,
        )
        self.assertEqual(modul.ttl_untuk("https://uir.ac.id/berita/terbaru/"), 1)
        self.assertEqual(modul.ttl_untuk("https://purse.uir.ac.id/pmb/"), 1)
        self.assertEqual(
            modul.ttl_untuk("https://kemdiktisaintek.go.id/berita"), 12
        )
        self.assertEqual(modul.ttl_untuk("https://example.com/paper"), 6)

    def test_profil_lebih_lama_dari_pimpinan(self):
        profil = "https://uir.ac.id/profil/"
        pimpinan = "https://uir.ac.id/profil/pimpinan-uir/"
        self.assertTrue(modul.simpan_cache(self._hasil(profil))["ok"])
        self.assertTrue(modul.simpan_cache(self._hasil(pimpinan))["ok"])
        nanti = datetime.now(timezone.utc) + timedelta(hours=8)
        with mock.patch.object(modul, "_sekarang", return_value=nanti):
            baca_profil = modul.baca_cache(profil)
            baca_pimpinan = modul.baca_cache(pimpinan)
        self.assertTrue(baca_profil["ok"])
        self.assertEqual(baca_profil["status_kebaruan"], "segar")
        self.assertFalse(baca_pimpinan["ok"])
        self.assertEqual(baca_pimpinan["status"], "kedaluwarsa")
        self.assertEqual(baca_pimpinan["status_kebaruan"], "kedaluwarsa")
        self.assertTrue(baca_pimpinan["peringatan"])

    def test_cache_kedaluwarsa(self):
        url = "https://uir.ac.id/berita/terbaru/"
        self.assertTrue(modul.simpan_cache(self._hasil(url))["ok"])
        nanti = datetime.now(timezone.utc) + timedelta(days=2)
        with mock.patch.object(modul, "_sekarang", return_value=nanti):
            baca = modul.baca_cache(url)
        self.assertFalse(baca["ok"])
        self.assertEqual(baca["status"], "kedaluwarsa")
        self.assertEqual(baca["data"]["teks"], "Isi halaman yang bermakna.")
        self.assertFalse(baca["segar"])
        self.assertEqual(baca["status_kebaruan"], "kedaluwarsa")
        self.assertTrue(baca["peringatan"])
        self.assertGreaterEqual(baca["umur_jam"], 47)

    def test_halaman_dinamis_lebih_cepat_kedaluwarsa(self):
        url = "https://uir.ac.id/berita/terbaru/"
        self.assertTrue(modul.simpan_cache(self._hasil(url))["ok"])
        nanti = datetime.now(timezone.utc) + timedelta(hours=2)
        with mock.patch.object(modul, "_sekarang", return_value=nanti):
            baca = modul.baca_cache(url)
        self.assertEqual(baca["status"], "kedaluwarsa")

    def test_migrasi_tabel_lama_tanpa_menghapus_data(self):
        with closing(sqlite3.connect(str(self.dbpath))) as koneksi:
            koneksi.execute(
                """CREATE TABLE cache_halaman (
                       url TEXT PRIMARY KEY,
                       judul TEXT NOT NULL,
                       teks TEXT NOT NULL,
                       panjang INTEGER NOT NULL,
                       waktu_pengambilan TEXT NOT NULL,
                       waktu_cache TEXT NOT NULL
                   )"""
            )
            koneksi.execute(
                "INSERT INTO cache_halaman VALUES (?,?,?,?,?,?)",
                ("https://uir.ac.id/lama/", "Lama", "isi lama", 8,
                 "2026-01-01T00:00:00+00:00", "2026-01-01T00:00:00+00:00"),
            )
            koneksi.commit()

        koneksi = modul._koneksi()
        try:
            kolom = {
                baris[1]
                for baris in koneksi.execute(
                    "PRAGMA table_info(cache_halaman)"
                ).fetchall()
            }
            baris = koneksi.execute(
                "SELECT judul, teks, domain FROM cache_halaman"
            ).fetchone()
        finally:
            koneksi.close()

        for nama in ("domain", "jenis", "hash_konten", "content_type",
                     "tanggal", "tanggal_pembaruan", "metadata"):
            self.assertIn(nama, kolom)
        self.assertEqual(baris["judul"], "Lama")
        self.assertEqual(baris["teks"], "isi lama")


if __name__ == "__main__":
    unittest.main()
