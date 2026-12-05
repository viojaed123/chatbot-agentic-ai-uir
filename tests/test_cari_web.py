"""Pengujian unit ``tools.cari_web`` tanpa jaringan.

Penyedia diganti tiruan sehingga yang diuji adalah pemilihan penyedia,
prioritas UIR, status kandidat, dan kejujuran saat pencarian umum tidak aktif.
"""

import unittest
from unittest import mock

from tools import cari_web as modul


def _kandidat(judul, url, prioritas=3, sumber="uji"):
    return {
        "judul": judul,
        "url": url,
        "cuplikan": "",
        "sumber": sumber,
        "jenis": "umum",
        "prioritas": prioritas,
        "label": "Situs umum",
        "tanggal": "",
        "status": "kandidat",
    }


class UjiValidasiQuery(unittest.TestCase):
    def test_query_kosong_atau_bukan_teks(self):
        for nilai in ("", "   ", None, 123, ["a"]):
            with self.subTest(query=nilai):
                hasil = modul.cari_web(nilai)
                self.assertFalse(hasil["ok"])
                self.assertEqual(hasil["status"], "validasi_gagal")
                self.assertEqual(hasil["results"], [])

    def test_query_terlalu_panjang(self):
        hasil = modul.cari_web("x" * (modul.web_access.MAX_QUERY + 1))
        self.assertFalse(hasil["ok"])
        self.assertEqual(hasil["status"], "validasi_gagal")


class UjiKandidat(unittest.TestCase):
    def test_kandidat_aman_dan_berstatus_kandidat(self):
        item = modul._kandidat(
            "Judul", "https://example.com/paper", cuplikan="<b>Abstrak</b>"
        )
        self.assertEqual(item["status"], "kandidat")
        self.assertEqual(item["url"], "https://example.com/paper")
        self.assertEqual(item["cuplikan"], "Abstrak")

    def test_kandidat_url_tidak_aman_ditolak(self):
        for url in (
            "http://example.com/",
            "https://127.0.0.1/",
            "https://uir.ac.id.evil.example/",
            "https://eviluir.ac.id/",
            "bukan-url",
        ):
            with self.subTest(url=url):
                self.assertIsNone(modul._kandidat("X", url))

    def test_unik_membuang_duplikat(self):
        hasil = modul._unik([
            _kandidat("A", "https://example.com/a"),
            _kandidat("A lagi", "https://example.com/a"),
            _kandidat("B", "https://example.com/b"),
        ])
        self.assertEqual(
            [x["url"] for x in hasil],
            ["https://example.com/a", "https://example.com/b"],
        )


class UjiProvider(unittest.TestCase):
    def test_kategori_otomatis(self):
        self.assertEqual(modul._kategori_otomatis("penelitian jurnal"), "akademik")
        self.assertEqual(modul._kategori_otomatis("contoh python github"), "teknologi")
        self.assertEqual(modul._kategori_otomatis("akreditasi ban-pt"), "resmi")
        self.assertEqual(modul._kategori_otomatis("cuaca hari ini"), "umum")

    def test_penyedia_per_kategori(self):
        self.assertIn("crossref", modul._penyedia_untuk("akademik"))
        self.assertIn("github", modul._penyedia_untuk("teknologi"))
        self.assertIn("banpt", modul._penyedia_untuk("resmi"))
        self.assertEqual(modul._penyedia_untuk("umum"), ["brave", "searxng"])

    def test_provider_tersedia_tanpa_kredensial(self):
        with mock.patch.object(modul, "BRAVE_API_KEY", ""), \
                mock.patch.object(modul, "SEARXNG_URL", ""):
            aktif = modul.provider_tersedia()
        for nama in ("crossref", "openalex", "semanticscholar", "datacite", "github", "banpt"):
            self.assertIn(nama, aktif)
        self.assertNotIn("brave", aktif)
        self.assertNotIn("searxng", aktif)

    def test_provider_tersedia_dengan_kredensial(self):
        with mock.patch.object(modul, "BRAVE_API_KEY", "kunci"), \
                mock.patch.object(modul, "SEARXNG_URL", "https://searx.example"):
            aktif = modul.provider_tersedia()
        self.assertIn("brave", aktif)
        self.assertIn("searxng", aktif)


class UjiPencarian(unittest.TestCase):
    def test_topik_uir_memprioritaskan_cari_uir(self):
        hasil_uir = {
            "ok": True,
            "status": "sukses",
            "results": [
                {"judul": "Profil UIR", "url": "https://purse.uir.ac.id/profil/"},
                {"judul": "Palsu", "url": "https://uir.ac.id.evil.example/"},
            ],
        }
        with mock.patch.object(modul, "cari_uir", return_value=hasil_uir) as pencarian, \
                mock.patch.dict(modul._PENYEDIA, {
                    "brave": mock.Mock(side_effect=modul.ProviderTidakTersedia("mati")),
                    "searxng": mock.Mock(side_effect=modul.ProviderTidakTersedia("mati")),
                }, clear=False):
            hasil = modul.cari_web("visi UIR")

        pencarian.assert_called_once()
        self.assertTrue(hasil["ok"])
        self.assertEqual(hasil["status"], "sukses")
        self.assertEqual(hasil["results"][0]["url"], "https://purse.uir.ac.id/profil/")
        self.assertEqual(hasil["results"][0]["prioritas"], 0)
        self.assertIn("cari_uir", hasil["provider_dipakai"])
        # Kandidat domain palsu tidak boleh muncul.
        self.assertNotIn(
            "https://uir.ac.id.evil.example/",
            [x["url"] for x in hasil["results"]],
        )

    def test_hasil_selalu_kandidat(self):
        hasil_uir = {
            "ok": True,
            "status": "sukses",
            "results": [{"judul": "Profil", "url": "https://uir.ac.id/profil/"}],
        }
        with mock.patch.object(modul, "cari_uir", return_value=hasil_uir), \
                mock.patch.dict(modul._PENYEDIA, {
                    "brave": mock.Mock(return_value=[]),
                    "searxng": mock.Mock(return_value=[]),
                }, clear=False):
            hasil = modul.cari_web("UIR")
        self.assertTrue(hasil["results"])
        self.assertTrue(all(x["status"] == "kandidat" for x in hasil["results"]))
        self.assertIn("kandidat", hasil["catatan"])

    def test_pencarian_umum_tanpa_provider_jujur(self):
        with mock.patch.object(modul, "BRAVE_API_KEY", ""), \
                mock.patch.object(modul, "SEARXNG_URL", ""), \
                mock.patch.object(modul, "_kategori_otomatis", return_value="umum"):
            hasil = modul.cari_web("cuaca hari ini")
        self.assertFalse(hasil["ok"])
        self.assertEqual(hasil["status"], "provider_tidak_tersedia")
        self.assertIn("BRAVE_SEARCH_API_KEY", hasil["catatan"])
        self.assertIn("SEARXNG_URL", hasil["catatan"])

    def test_routing_akademik_memakai_penyedia_akademik(self):
        akademik = mock.Mock(return_value=[
            _kandidat("Paper", "https://doi.org/10.1/abc", prioritas=2),
        ])
        penyedia = {
            "crossref": akademik,
            "openalex": mock.Mock(return_value=[]),
            "semanticscholar": mock.Mock(return_value=[]),
            "datacite": mock.Mock(return_value=[]),
        }
        with mock.patch.dict(modul._PENYEDIA, penyedia, clear=False):
            hasil = modul.cari_web("penelitian tentang LLM", kategori="akademik")

        self.assertTrue(akademik.called)
        self.assertTrue(hasil["ok"])
        self.assertIn("crossref", hasil["provider_dipakai"])
        self.assertEqual(hasil["results"][0]["url"], "https://doi.org/10.1/abc")

    def test_routing_teknologi_dan_resmi(self):
        github = mock.Mock(return_value=[_kandidat("Repo", "https://github.com/a/b")])
        openalex = mock.Mock(return_value=[])
        with mock.patch.dict(modul._PENYEDIA, {
            "github": github, "openalex": openalex,
        }, clear=False):
            hasil = modul.cari_web("library python", kategori="teknologi")
        self.assertTrue(github.called)
        self.assertTrue(hasil["ok"])

        banpt = mock.Mock(return_value=[
            _kandidat("Akreditasi", "https://banpt.or.id/dokumen/1", prioritas=1),
        ])
        with mock.patch.object(
            modul, "cari_uir",
            return_value={"ok": False, "status": "tidak_ada_hasil", "results": []},
        ), mock.patch.dict(modul._PENYEDIA, {
            "banpt": banpt, "openalex": mock.Mock(return_value=[]),
        }, clear=False):
            hasil = modul.cari_web("akreditasi UIR", kategori="resmi")
        self.assertTrue(banpt.called)
        self.assertTrue(hasil["ok"])

    def test_provider_gagal_dilaporkan_bukan_disembunyikan(self):
        gagal = mock.Mock(side_effect=RuntimeError("rusak"))
        with mock.patch.dict(modul._PENYEDIA, {
            "crossref": gagal,
            "openalex": mock.Mock(return_value=[]),
            "semanticscholar": mock.Mock(return_value=[]),
            "datacite": mock.Mock(return_value=[]),
        }, clear=False):
            hasil = modul.cari_web("jurnal", kategori="akademik")
        self.assertIn("crossref", hasil["provider_gagal"])
        self.assertFalse(hasil["ok"])
        self.assertEqual(hasil["status"], "provider_tidak_tersedia")

    def test_batas_hasil_dipotong(self):
        banyak = [_kandidat("H%d" % i, "https://example.com/%d" % i) for i in range(20)]
        with mock.patch.dict(modul._PENYEDIA, {
            "crossref": mock.Mock(return_value=banyak),
            "openalex": mock.Mock(return_value=[]),
            "semanticscholar": mock.Mock(return_value=[]),
            "datacite": mock.Mock(return_value=[]),
        }, clear=False):
            hasil = modul.cari_web("jurnal", kategori="akademik", batas=3)
        self.assertLessEqual(len(hasil["results"]), 3)


if __name__ == "__main__":
    unittest.main()
