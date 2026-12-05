"""Uji pembungkus MCP UIR: lima tool riset, tanpa agent loop."""

import json
import unittest
from unittest import mock

import mcp_uir_server as server


class UjiServerMcpUir(unittest.TestCase):
    def test_lima_tool_uir(self):
        nama = {alat.name for alat in server.mcp._tool_manager.list_tools()}
        self.assertEqual(
            nama,
            {
                "cari_uir", "cari_web", "ambil_halaman",
                "baca_cache", "verifikasi_sumber",
            },
        )

    def test_deskripsi_tool_baru_menyebut_argumen_wajib(self):
        alat = {x.name: x for x in server.mcp._tool_manager.list_tools()}
        self.assertIn("Argumen WAJIB", alat["cari_web"].description)
        self.assertIn("query", alat["cari_web"].description)
        self.assertIn("Argumen WAJIB", alat["verifikasi_sumber"].description)
        self.assertIn("urls", alat["verifikasi_sumber"].description)

    def test_cari_uir_mengutamakan_url(self):
        hasil = {
            "ok": True,
            "status": "sukses",
            "query": "visi",
            "count": 1,
            "results": [
                {
                    "judul": "Profil UIR",
                    "url": "https://uir.ac.id/profil/",
                    "cuplikan": "Visi UIR",
                }
            ],
        }
        with mock.patch.object(server, "cari_uir", return_value=hasil):
            data = json.loads(server.cari_uir_tool("visi"))
        self.assertEqual(next(iter(data)), "url")
        self.assertEqual(data["url"], "https://uir.ac.id/profil/")
        self.assertEqual(data["count"], 1)

    def _halaman_profil(self):
        teks = (
            "Vision of Universitas Islam Riau\n"
            "Menjadi universitas Islam berkelas dunia.\n\n"
            "Mission of Universitas Islam Riau\n"
            "1. Menerapkan Alquran dan Sunnah.\n"
            "2. Menyelenggarakan pendidikan global."
        )
        return {
            "ok": True,
            "status": "berhasil",
            "url": "https://uir.ac.id/en/profile/",
            "url_diminta": "https://uir.ac.id/en/profile/",
            "judul": "Profile",
            "domain": "uir.ac.id",
            "jenis": "uir",
            "prioritas": 0,
            "tanggal": "",
            "hash_konten": "abc",
            "teks": teks,
            "teks_lengkap": teks,
            "panjang": len(teks),
            "panjang_mentah": 1200,
            "bagian": [
                {
                    "judul": "Vision of Universitas Islam Riau",
                    "teks": "Menjadi universitas Islam berkelas dunia.",
                },
                {
                    "judul": "Mission of Universitas Islam Riau",
                    "teks": (
                        "1. Menerapkan Alquran dan Sunnah.\n"
                        "2. Menyelenggarakan pendidikan global."
                    ),
                },
                {"judul": "Gallery", "teks": ""},
            ],
            "jumlah_bagian": 3,
        }

    def test_ambil_halaman_memilih_bagian_dan_menyimpan_cache(self):
        hasil = self._halaman_profil()
        simpan = {"ok": True, "status": "disimpan", "url": hasil["url"]}
        kosong = {
            "ok": False, "status": "tidak_ditemukan",
            "url": hasil["url"], "data": {},
        }
        with mock.patch.object(server, "baca_cache", return_value=kosong), \
                mock.patch.object(server, "ambil_halaman", return_value=hasil), \
                mock.patch.object(server, "simpan_cache", return_value=simpan) as simpan_mock:
            data = json.loads(server.ambil_halaman_tool(
                hasil["url"], kata_kunci="visi misi"
            ))

        self.assertFalse(data["dari_cache"])
        self.assertIn("Mission of Universitas Islam Riau", data["potongan"])
        self.assertIn("Menerapkan Alquran", data["potongan"])
        self.assertEqual(data["cakupan"], "terpilih")
        self.assertTrue(any(
            item["judul"].startswith("Mission")
            for item in data["bagian_dipilih"]
        ))
        simpan_mock.assert_called_once()

    def test_ambil_halaman_memakai_cache_tanpa_unduh_ulang(self):
        hasil = self._halaman_profil()
        cache = {
            "ok": True,
            "status": "ditemukan",
            "url": hasil["url"],
            "data": hasil,
            "waktu_cache": "2026-01-01T00:00:00+00:00",
            "kedaluwarsa_pada": "2026-01-02T00:00:00+00:00",
        }
        with mock.patch.object(server, "baca_cache", return_value=cache), \
                mock.patch.object(server, "ambil_halaman") as ambil_mock:
            data = json.loads(server.ambil_halaman_tool(
                hasil["url"], kata_kunci="visi misi"
            ))

        ambil_mock.assert_not_called()
        self.assertTrue(data["dari_cache"])
        self.assertIn("Menerapkan Alquran", data["potongan"])

    def test_ambil_halaman_refresh_mengabaikan_cache(self):
        hasil = self._halaman_profil()
        with mock.patch.object(server, "baca_cache") as cache_mock, \
                mock.patch.object(server, "ambil_halaman", return_value=hasil), \
                mock.patch.object(server, "simpan_cache", return_value={"ok": True}):
            data = json.loads(server.ambil_halaman_tool(
                hasil["url"], refresh=True
            ))

        cache_mock.assert_not_called()
        self.assertFalse(data["dari_cache"])

    def test_baca_cache_meneruskan_hasil_aman(self):
        hasil = {
            "ok": False,
            "status": "tidak_ditemukan",
            "url": "https://example.com/",
            "data": {},
        }
        with mock.patch.object(server, "baca_cache", return_value=hasil):
            data = json.loads(server.baca_cache_tool("https://example.com/"))
        self.assertFalse(data["ok"])
        self.assertEqual(data["status"], "tidak_ditemukan")

    def test_baca_cache_memilih_bagian_relevan(self):
        hasil = self._halaman_profil()
        cache = {
            "ok": True,
            "status": "ditemukan",
            "url": hasil["url"],
            "data": hasil,
            "waktu_cache": "2026-01-01T00:00:00+00:00",
            "kedaluwarsa_pada": "2026-01-02T00:00:00+00:00",
        }
        with mock.patch.object(server, "baca_cache", return_value=cache):
            data = json.loads(server.baca_cache_tool(
                hasil["url"], kata_kunci="visi misi"
            ))

        self.assertTrue(data["dari_cache"])
        self.assertIn("Mission of Universitas Islam Riau", data["potongan"])
        self.assertEqual(data["cakupan"], "terpilih")

    def test_verifikasi_meneruskan_kutipan_panjang(self):
        hasil = {
            "ok": True,
            "status": "terverifikasi",
            "klaim": "visi UIR",
            "cukup_bukti": True,
            "jumlah_dibaca": 1,
            "domain_unik": 1,
            "sumber": [
                {
                    "url": "https://uir.ac.id/profil/",
                    "judul": "Profil UIR",
                    "domain": "uir.ac.id",
                    "jenis": "uir",
                    "kutipan": "a" * 800,
                    "alasan": [],
                }
            ],
            "gagal": [],
            "konflik": [],
            "pesan": "",
        }
        with mock.patch.object(server, "verifikasi_sumber", return_value=hasil):
            data = json.loads(server.verifikasi_sumber_tool(
                ["https://uir.ac.id/profil/"], "visi UIR"
            ))
        self.assertEqual(len(data["sumber"][0]["kutipan"]), 800)
        self.assertFalse(data["sumber"][0]["kutipan"].endswith("…"))

    def test_cari_web_mengutamakan_url_dan_kandidat(self):
        hasil = {
            "ok": True,
            "status": "sukses",
            "query": "GraphRAG",
            "kategori": "teknologi",
            "count": 1,
            "provider_dipakai": ["github"],
            "provider_gagal": [],
            "catatan": "Hasil pencarian adalah kandidat.",
            "results": [
                {
                    "judul": "GraphRAG",
                    "url": "https://github.com/microsoft/graphrag",
                    "cuplikan": "Repository",
                    "sumber": "GitHub",
                    "jenis": "repositori",
                    "label": "Repositori kode (github.com)",
                    "prioritas": 3,
                }
            ],
        }
        with mock.patch.object(server, "cari_web", return_value=hasil):
            data = json.loads(server.cari_web_tool("GraphRAG", "teknologi", 3))
        self.assertEqual(next(iter(data)), "url")
        self.assertEqual(data["url"], "https://github.com/microsoft/graphrag")
        self.assertEqual(data["results"][0]["prioritas"], 3)
        self.assertIn("kandidat", data["catatan"])

    def test_verifikasi_sumber_hanya_meneruskan_halaman_terbaca(self):
        hasil = {
            "ok": True,
            "status": "terverifikasi",
            "klaim": "visi UIR",
            "cukup_bukti": True,
            "jumlah_dibaca": 1,
            "domain_unik": 1,
            "sumber": [
                {
                    "url": "https://uir.ac.id/profil/",
                    "judul": "Profil UIR",
                    "domain": "uir.ac.id",
                    "jenis": "uir",
                    "prioritas": 0,
                    "status_baca": "halaman",
                    "relevansi": 80,
                    "kredibilitas": 95,
                    "kutipan": "Visi UIR.",
                    "alasan": ["Dibaca dari halaman."],
                }
            ],
            "gagal": [],
            "konflik": [],
            "pesan": "",
        }
        with mock.patch.object(server, "verifikasi_sumber", return_value=hasil):
            data = json.loads(server.verifikasi_sumber_tool(
                ["https://uir.ac.id/profil/"], "visi UIR"
            ))
        self.assertTrue(data["ok"])
        self.assertTrue(data["cukup_bukti"])
        self.assertEqual(data["sumber"][0]["status_baca"], "halaman")

    def test_respons_tidak_valid_ditangani(self):
        with mock.patch.object(server, "cari_uir", return_value=None):
            data = json.loads(server.cari_uir_tool("visi"))
        self.assertFalse(data["ok"])
        self.assertEqual(data["status"], "respons_tidak_valid")

    def test_cache_segar_ditandai_segar_dan_dari_cache(self):
        hasil = self._halaman_profil()
        cache = {
            "ok": True,
            "status": "ditemukan",
            "url": hasil["url"],
            "data": hasil,
            "waktu_cache": "2026-01-01T00:00:00+00:00",
            "kedaluwarsa_pada": "2026-01-02T00:00:00+00:00",
            "status_kebaruan": "segar",
            "segur": True,
            "segar": True,
            "umur_jam": 1.5,
        }
        with mock.patch.object(server, "baca_cache", return_value=cache), \
                mock.patch.object(server, "ambil_halaman") as ambil_mock:
            data = json.loads(server.ambil_halaman_tool(hasil["url"]))

        ambil_mock.assert_not_called()
        self.assertTrue(data["dari_cache"])
        self.assertFalse(data["stale"])
        self.assertEqual(data["status_kebaruan"], "segar")

    def test_cache_kedaluwarsa_dan_refresh_gagal_jadi_stale(self):
        hasil = self._halaman_profil()
        cache = {
            "ok": False,
            "status": "kedaluwarsa",
            "url": hasil["url"],
            "data": hasil,
            "waktu_cache": "2026-01-01T00:00:00+00:00",
            "kedaluwarsa_pada": "2026-01-02T00:00:00+00:00",
            "status_kebaruan": "kedaluwarsa",
            "segar": False,
            "umur_jam": 30.0,
            "peringatan": "Data cache sudah berumur 30 jam.",
        }
        gagal = {
            "ok": False,
            "status": "gagal",
            "url": hasil["url"],
            "pesan": "Jaringan tidak tersedia.",
        }
        with mock.patch.object(server, "baca_cache", return_value=cache), \
                mock.patch.object(server, "ambil_halaman", return_value=gagal), \
                mock.patch.object(server, "simpan_cache") as simpan_mock:
            data = json.loads(server.ambil_halaman_tool(hasil["url"]))

        simpan_mock.assert_not_called()
        self.assertTrue(data["ok"])
        self.assertTrue(data["dari_cache"])
        self.assertTrue(data["stale"])
        self.assertEqual(data["status_kebaruan"], "kedaluwarsa")
        self.assertIn("30 jam", data["peringatan_cache"])
        self.assertIn("Menerapkan Alquran", data["potongan"])


if __name__ == "__main__":
    unittest.main()
