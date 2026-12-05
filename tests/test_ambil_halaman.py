"""Pengujian unit tool ``ambil_halaman`` tanpa akses internet.

Jalankan dari root proyek::

    python -m unittest discover -s tests -p "test_ambil_halaman.py" -v
"""

import email.message
import inspect
import json
import socket
import unittest
import urllib.error
import urllib.request
from unittest import mock

from tools import ambil_halaman as modul
from tools import web_access


URL = "https://uir.ac.id/informasi/beasiswa/"
ROBOTS_IZINKAN = "User-agent: *\nDisallow: /wp-admin/\n"


class _ResponsHTTP:
    """Tiruan respons yang kompatibel dengan mesin redirect urllib."""

    def __init__(self, isi=b"", kode=200, lokasi=None):
        self.code = kode
        self.status = kode
        self.msg = "OK"
        self.headers = email.message.Message()
        if lokasi:
            self.headers["Location"] = lokasi
        if isinstance(isi, (dict, list)):
            isi = json.dumps(isi)
        self._isi = isi.encode("utf-8") if isinstance(isi, str) else isi

    def info(self):
        return self.headers

    def getcode(self):
        return self.code

    def read(self):
        return self._isi

    def close(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class UjiAmbilHalaman(unittest.TestCase):
    """Uji ekstraksi dan validasi dengan ``_http_get``/``_cek_robots`` di-mock."""

    def setUp(self):
        self.konten = b""
        self.panggil = []

        patcher_http = mock.patch.object(modul, "_http_get")
        patcher_robots = mock.patch.object(modul, "_cek_robots")
        self.http_mock = patcher_http.start()
        self.robots_mock = patcher_robots.start()
        self.addCleanup(patcher_http.stop)
        self.addCleanup(patcher_robots.stop)

        def _http(url):
            self.panggil.append(("http", url))
            isi = self.konten
            return isi.encode("utf-8") if isinstance(isi, str) else isi

        def _robots(url):
            self.panggil.append(("robots", url))

        self.http_mock.side_effect = _http
        self.robots_mock.side_effect = _robots

    def _ambil(self, url=URL):
        self.konten = (
            "<html><head><title>Beasiswa UIR</title></head><body>"
            "<article><p>Informasi beasiswa resmi UIR.</p></article>"
            "</body></html>"
        )
        return modul.ambil_halaman(url)

    # ------------------------------------------------------------------
    # 1. URL valid berhasil diambil
    # ------------------------------------------------------------------
    def test_url_valid_berhasil(self):
        hasil = self._ambil()
        self.assertEqual(hasil["status"], "berhasil")
        self.assertTrue(hasil["ok"])
        self.assertEqual(hasil["url"], URL)
        self.assertEqual(hasil["pesan"], "Berhasil mengambil halaman publik uir.ac.id.")
        self.http_mock.assert_called_once_with(URL)

    # ------------------------------------------------------------------
    # 2. Judul diekstrak
    # ------------------------------------------------------------------
    def test_judul_terekstrak(self):
        hasil = self._ambil()
        self.assertEqual(hasil["judul"], "Beasiswa UIR")

    # ------------------------------------------------------------------
    # 3. Isi <article> diekstrak
    # ------------------------------------------------------------------
    def test_isi_article_terekstrak(self):
        hasil = self._ambil()
        self.assertIn("Informasi beasiswa resmi UIR.", hasil["teks"])

    # ------------------------------------------------------------------
    # 4. Isi <main> diekstrak
    # ------------------------------------------------------------------
    def test_isi_main_terekstrak(self):
        self.konten = (
            "<html><head><title>Profil</title></head><body>"
            "<main><h1>Profil UIR</h1><p>Universitas Islam Riau.</p></main>"
            "</body></html>"
        )
        hasil = modul.ambil_halaman(URL)
        self.assertIn("Profil UIR", hasil["teks"])
        self.assertIn("Universitas Islam Riau.", hasil["teks"])

    # ------------------------------------------------------------------
    # 5. Fallback bila <main>/<article> tidak ada
    # ------------------------------------------------------------------
    def test_fallback_tanpa_main_article(self):
        self.konten = (
            "<html><head><title>Fallback</title></head><body>"
            "<div id='content'><p>Teks dari isi halaman.</p></div>"
            "</body></html>"
        )
        hasil = modul.ambil_halaman(URL)
        self.assertEqual(hasil["status"], "berhasil")
        self.assertIn("Teks dari isi halaman.", hasil["teks"])

    # ------------------------------------------------------------------
    # 6. Script dan style dibuang
    # ------------------------------------------------------------------
    def test_script_dan_style_dibuang(self):
        self.konten = (
            "<html><head><title>Bersih</title>"
            "<script>var rahasia = 'RAHASIA_SCRIPT';</script>"
            "<style>.x { content: 'RAHASIA_STYLE'; }</style>"
            "</head><body><article><p>Teks sahaja.</p></article></body></html>"
        )
        hasil = modul.ambil_halaman(URL)
        self.assertIn("Teks sahaja.", hasil["teks"])
        self.assertNotIn("RAHASIA_SCRIPT", hasil["teks"])
        self.assertNotIn("RAHASIA_STYLE", hasil["teks"])
        self.assertNotIn("var rahasia", hasil["teks"])

    # ------------------------------------------------------------------
    # 7. Navigasi, footer, dan form dibuang
    # ------------------------------------------------------------------
    def test_nav_footer_form_dibuang(self):
        self.konten = (
            "<html><head><title>Bersih</title></head><body>"
            "<nav>MENU_NAVIGASI</nav><header>HEADER_NAV</header>"
            "<article><p>Isi utama.</p></article>"
            "<footer>FOOTER_HALAMAN</footer>"
            "<form><input value='FORM_INPUT'>FORM_LABEL</form>"
            "</body></html>"
        )
        hasil = modul.ambil_halaman(URL)
        self.assertEqual(hasil["teks"], "Isi utama.")
        for penanda in ("MENU_NAVIGASI", "HEADER_NAV", "FOOTER_HALAMAN", "FORM_LABEL"):
            self.assertNotIn(penanda, hasil["teks"])

    # ------------------------------------------------------------------
    # 8. Entity HTML didekode
    # ------------------------------------------------------------------
    def test_entity_html_didekode(self):
        self.konten = (
            "<html><head><title>Beasiswa &amp; UIR</title></head><body>"
            "<article><p>A &amp; B &lt; C &nbsp; D &#39;E&#39;.</p></article>"
            "</body></html>"
        )
        hasil = modul.ambil_halaman(URL)
        self.assertEqual(hasil["judul"], "Beasiswa & UIR")
        self.assertIn("A & B < C D 'E'.", hasil["teks"])
        self.assertNotIn("&amp;", hasil["teks"])
        self.assertNotIn("&nbsp;", hasil["teks"])

    # ------------------------------------------------------------------
    # 9-12. Validasi URL ditolak
    # ------------------------------------------------------------------
    def test_domain_luar_tidak_aman_ditolak(self):
        for url in (
            "http://evil.example/halaman/",
            "https://localhost/halaman/",
            "https://127.0.0.1/halaman/",
            "https://[::1]/halaman/",
            "https://169.254.169.254/latest/meta-data/",
        ):
            with self.subTest(url=url):
                hasil = modul.ambil_halaman(url)
                self.assertEqual(hasil["status"], "validasi_gagal", url)
                self.assertFalse(hasil["ok"])
                self.assertEqual(hasil["teks"], "")
        self.http_mock.assert_not_called()

    def test_http_ditolak(self):
        hasil = modul.ambil_halaman("http://uir.ac.id/halaman/")
        self.assertEqual(hasil["status"], "validasi_gagal")
        self.http_mock.assert_not_called()

    def test_host_lookalike_ditolak(self):
        for url in (
            "https://uir.ac.id.evil.example/halaman/",
            "https://eviluir.ac.id/halaman/",
            "https://uir.ac.id@evil.example/halaman/",
        ):
            with self.subTest(url=url):
                hasil = modul.ambil_halaman(url)
                self.assertEqual(hasil["status"], "validasi_gagal", url)
        self.http_mock.assert_not_called()

    def test_subdomain_uir_diterima(self):
        for url in (
            "https://www.uir.ac.id/halaman/",
            "https://mahasiswa.uir.ac.id/halaman/",
            "https://purse.uir.ac.id/halaman/",
        ):
            with self.subTest(url=url):
                hasil = self._ambil(url)
                self.assertEqual(hasil["status"], "berhasil", url)
                self.assertEqual(hasil["domain"], url.split("//", 1)[1].split("/", 1)[0])

    def test_port_tidak_diizinkan_ditolak(self):
        hasil = modul.ambil_halaman("https://uir.ac.id:8443/halaman/")
        self.assertEqual(hasil["status"], "validasi_gagal")
        self.http_mock.assert_not_called()

    # ------------------------------------------------------------------
    # 13. robots.txt melarang
    # ------------------------------------------------------------------
    def test_diblokir_robots(self):
        self.robots_mock.side_effect = modul._DiblokirRobots(
            "robots.txt melarang akses ke " + URL
        )
        hasil = modul.ambil_halaman(URL)
        self.assertEqual(hasil["status"], "diblokir_robots")
        self.assertFalse(hasil["ok"])
        self.assertIn("melarang", hasil["pesan"])
        self.http_mock.assert_not_called()

    # ------------------------------------------------------------------
    # 16. Konten kosong
    # ------------------------------------------------------------------
    def test_konten_kosong(self):
        self.konten = (
            "<html><head><title>Halaman Kosong</title></head>"
            "<body><script>console.log('x')</script></body></html>"
        )
        hasil = modul.ambil_halaman(URL)
        self.assertEqual(hasil["status"], "konten_kosong")
        self.assertEqual(hasil["judul"], "Halaman Kosong")
        self.assertEqual(hasil["teks"], "")
        self.assertEqual(hasil["panjang"], 0)
        self.assertFalse(hasil["ok"])

    # ------------------------------------------------------------------
    # 17. Timeout tidak bocor
    # ------------------------------------------------------------------
    def test_timeout_tidak_bocor(self):
        self.http_mock.side_effect = modul._SitusTidakTersedia(
            "Gagal menghubungi situs UIR: timed out"
        )
        hasil = modul.ambil_halaman(URL)
        self.assertEqual(hasil["status"], "situs_tidak_tersedia")
        self.assertFalse(hasil["ok"])
        self.assertIn("timed out", hasil["pesan"])
        self.assertEqual(hasil["teks"], "")

    # ------------------------------------------------------------------
    # 18. json.dumps
    # ------------------------------------------------------------------
    def test_hasil_dapat_diserialisasi(self):
        hasil = self._ambil()
        teks_json = json.dumps(hasil, ensure_ascii=False)
        self.assertIsInstance(teks_json, str)
        self.assertEqual(json.loads(teks_json)["status"], "berhasil")

    # ------------------------------------------------------------------
    # 19. Panjang dibatasi konstanta
    # ------------------------------------------------------------------
    def test_panjang_dibatasi(self):
        self.konten = (
            "<html><head><title>Panjang</title></head><body><article><p>"
            + "kata " * 5000
            + "</p></article></body></html>"
        )
        hasil = modul.ambil_halaman(URL)
        self.assertEqual(hasil["status"], "berhasil")
        self.assertTrue(hasil["teks"].endswith("…"))
        self.assertLessEqual(len(hasil["teks"]), modul.BATAS_TEKS + 1)
        self.assertEqual(hasil["panjang"], len(hasil["teks"]))

    # ------------------------------------------------------------------
    # 20. Satu parameter
    # ------------------------------------------------------------------
    def test_fungsi_satu_parameter(self):
        tanda_tangan = inspect.signature(modul.ambil_halaman)
        self.assertEqual(list(tanda_tangan.parameters), ["url"])
        parameter = tanda_tangan.parameters["url"]
        self.assertEqual(parameter.default, inspect.Parameter.empty)
        self.assertFalse(any(
            p.kind in (p.VAR_POSITIONAL, p.VAR_KEYWORD)
            for p in tanda_tangan.parameters.values()
        ))

    # ------------------------------------------------------------------
    # Tambahan: urutan robots sebelum HTTP
    # ------------------------------------------------------------------
    def test_cek_robots_sebelum_http(self):
        self._ambil()
        self.assertEqual(
            self.panggil,
            [("robots", URL), ("http", URL)],
        )

    # ------------------------------------------------------------------
    # Tambahan: username/password ditolak
    # ------------------------------------------------------------------
    def test_username_password_ditolak(self):
        hasil = modul.ambil_halaman("https://user:sandi@uir.ac.id/halaman/")
        self.assertEqual(hasil["status"], "validasi_gagal")
        self.http_mock.assert_not_called()

    # ------------------------------------------------------------------
    # Tambahan: tidak memuat aset eksternal
    # ------------------------------------------------------------------
    def test_tidak_mengambil_aset_eksternal(self):
        self.konten = (
            "<html><head><title>Aset</title>"
            "<link rel='stylesheet' href='https://cdn.example/style.css'>"
            "<script src='https://cdn.example/app.js'></script>"
            "</head><body><article>"
            "<p>Teks saja.</p>"
            "<img src='https://cdn.example/gambar.png'>"
            "<iframe src='https://evil.example/frame'></iframe>"
            "</article></body></html>"
        )
        hasil = modul.ambil_halaman(URL)
        self.assertEqual(hasil["status"], "berhasil")
        self.assertEqual(hasil["teks"], "Teks saja.")
        self.http_mock.assert_called_once_with(URL)
        self.assertEqual(len(self.panggil), 2)  # robots + satu halaman

    # ------------------------------------------------------------------
    # Tambahan: elemen tersembunyi dibuang
    # ------------------------------------------------------------------
    def test_elemen_tersembunyi_dibuang(self):
        self.konten = (
            "<html><head><title>Tersembunyi</title></head><body><article>"
            "<p>Terlihat.</p>"
            "<div style='display: none'>RAHASIA_DISPLAY</div>"
            "<span hidden>RAHASIA_HIDDEN</span>"
            "<b aria-hidden='true'>RAHASIA_ARIA</b>"
            "</article></body></html>"
        )
        hasil = modul.ambil_halaman(URL)
        self.assertEqual(hasil["teks"], "Terlihat.")
        for penanda in ("RAHASIA_DISPLAY", "RAHASIA_HIDDEN", "RAHASIA_ARIA"):
            self.assertNotIn(penanda, hasil["teks"])

    # ------------------------------------------------------------------
    # Tambahan: kelas aksesibilitas tersembunyi dibuang
    # ------------------------------------------------------------------
    def test_kelas_tersembunyi_dibuang(self):
        self.konten = (
            "<html><head><title>Uji</title></head><body><article>"
            "<a class='skip-link screen-reader-text'>Lewati ke konten</a>"
            "<p>Isi tampak.</p></article></body></html>"
        )
        hasil = modul.ambil_halaman(URL)
        self.assertEqual(hasil["teks"], "Isi tampak.")

    # ------------------------------------------------------------------
    # Tambahan: tag tidak seimbang tidak boleh menghilangkan konten
    # ------------------------------------------------------------------
    def test_tag_tidak_seimbang_tidak_menghilangkan_konten(self):
        self.konten = (
            "<html><head><title>Uji</title></head><body>"
            "<nav>Menu <div>Submenu</nav>"
            "<article><p>Konten utama.</p></article>"
            "</body></html>"
        )
        hasil = modul.ambil_halaman(URL)
        self.assertEqual(hasil["status"], "berhasil")
        self.assertIn("Konten utama.", hasil["teks"])
        self.assertNotIn("Submenu", hasil["teks"])

    # ------------------------------------------------------------------
    # Tambahan: <article> kecil (kartu terkait) kalah dari fallback
    # ------------------------------------------------------------------
    def test_article_kecil_tidak_mengalahkan_fallback(self):
        self.konten = (
            "<html><head><title>Uji</title></head><body>"
            "<article>Kartu terkait.</article>"
            "<div><p>" + "Isi utama yang panjang. " * 20 + "</p></div>"
            "</body></html>"
        )
        hasil = modul.ambil_halaman(URL)
        self.assertEqual(hasil["status"], "berhasil")
        self.assertIn("Isi utama yang panjang.", hasil["teks"])
        self.assertIn("Kartu terkait.", hasil["teks"])

    # ------------------------------------------------------------------
    # Tambahan: input bukan teks / exception tak terduga tidak bocor
    # ------------------------------------------------------------------
    def test_input_non_teks_ditolak(self):
        for nilai in (None, 123, [], {}):
            hasil = modul.ambil_halaman(nilai)
            self.assertEqual(hasil["status"], "validasi_gagal", str(nilai))
        self.http_mock.assert_not_called()

    def test_exception_tak_terduga_tidak_bocor(self):
        self.http_mock.side_effect = ValueError("parsing gagal")
        hasil = modul.ambil_halaman(URL)
        self.assertEqual(hasil["status"], "situs_tidak_tersedia")
        self.assertFalse(hasil["ok"])


class UjiRedirectAksesWeb(unittest.TestCase):
    """Uji redirect pada pengambil web aman, termasuk tujuan eksternal."""

    IP_AMAN = "93.184.216.34"

    def setUp(self):
        self.panggil = []
        web_access.reset_robots_cache()
        self.addCleanup(web_access.reset_robots_cache)

    def _ambil(self, url, peta):
        def _permintaan(alamat, ip, **kwargs):
            self.panggil.append(alamat)
            nilai = peta.get(alamat)
            if nilai is None:
                raise AssertionError("URL tidak terduga dalam pengujian: " + alamat)
            if isinstance(nilai, Exception):
                raise nilai
            kode, header, isi = nilai
            return kode, header, isi

        with mock.patch.object(web_access, "cek_robots", return_value=None), \
                mock.patch.object(web_access, "resolve_aman", return_value=[self.IP_AMAN]), \
                mock.patch.object(web_access, "_permintaan_http", side_effect=_permintaan):
            return web_access.ambil_url(url)

    def test_redirect_internal_aman_diikuti(self):
        awal = "https://uir.ac.id/halaman-awal/"
        tujuan = "https://uir.ac.id/halaman-tujuan/"
        hasil = self._ambil(awal, {
            awal: (302, {"location": tujuan}, b""),
            tujuan: (
                200,
                {"content-type": "text/html"},
                b"<html><head><title>Tujuan Aman</title></head>"
                b"<body><p>Isi halaman tujuan.</p></body></html>",
            ),
        })

        self.assertTrue(hasil.ok)
        self.assertEqual(hasil.url_akhir, tujuan)
        self.assertEqual(hasil.redirect, 1)
        self.assertIn(tujuan, self.panggil)

    def test_redirect_eksternal_aman_diikuti(self):
        awal = "https://uir.ac.id/halaman-awal/"
        tujuan = "https://example.com/tujuan/"
        hasil = self._ambil(awal, {
            awal: (301, {"location": tujuan}, b""),
            tujuan: (200, {"content-type": "text/html"}, b"<html>ok</html>"),
        })

        self.assertTrue(hasil.ok)
        self.assertEqual(hasil.url_akhir, tujuan)
        self.assertEqual(hasil.redirect, 1)

    def test_redirect_http_ditolak(self):
        awal = "https://uir.ac.id/halaman-awal/"
        with self.assertRaises(web_access.AksesWebDitolak) as konteks:
            self._ambil(awal, {
                awal: (
                    301,
                    {"location": "http://uir.ac.id/halaman-tujuan/"},
                    b"",
                ),
            })

        self.assertEqual(konteks.exception.status, web_access.STATUS_VALIDASI_GAGAL)
        self.assertEqual(self.panggil, [awal])

    def test_redirect_ke_ip_privat_ditolak(self):
        awal = "https://uir.ac.id/halaman-awal/"
        with self.assertRaises(web_access.AksesWebDitolak) as konteks:
            self._ambil(awal, {
                awal: (
                    302,
                    {"location": "https://127.0.0.1/admin"},
                    b"",
                ),
            })

        self.assertEqual(konteks.exception.status, web_access.STATUS_VALIDASI_GAGAL)
        self.assertEqual(self.panggil, [awal])

    def test_redirect_berlebihan_ditolak(self):
        awal = "https://uir.ac.id/awal/"
        peta = {awal: (302, {"location": "https://uir.ac.id/halaman-0/"}, b"")}
        for nomor in range(web_access.MAX_REDIRECT + 2):
            sekarang = "https://uir.ac.id/halaman-%d/" % nomor
            berikut = "https://uir.ac.id/halaman-%d/" % (nomor + 1)
            peta[sekarang] = (302, {"location": berikut}, b"")

        with self.assertRaises(web_access.AksesWebDitolak) as konteks:
            self._ambil(awal, peta)

        self.assertEqual(
            konteks.exception.status, web_access.STATUS_REDIRECT_BERLEBIHAN
        )


class UjiEkstraksiTabel(unittest.TestCase):
    """Tabel harus utuh: header dan pasangan nama/jabatan tidak dipisah."""

    def setUp(self):
        self.konten = b""
        patcher_http = mock.patch.object(modul, "_http_get")
        patcher_robots = mock.patch.object(modul, "_cek_robots")
        self.http_mock = patcher_http.start()
        self.robots_mock = patcher_robots.start()
        self.addCleanup(patcher_http.stop)
        self.addCleanup(patcher_robots.stop)

        def _http(url):
            isi = self.konten
            return isi.encode("utf-8") if isinstance(isi, str) else isi

        self.http_mock.side_effect = _http
        self.robots_mock.side_effect = lambda url: None

    HTML_TABEL = (
        "<html><head><title>Pimpinan UIR</title></head><body>"
        "<main><h1>Pimpinan Universitas Islam Riau</h1>"
        "<p>Berikut daftar pimpinan periode 2024-2028.</p>"
        "<table><caption>Pimpinan UIR</caption>"
        "<thead><tr><th>No</th><th>Nama</th><th>Jabatan</th></tr></thead>"
        "<tbody>"
        "<tr><td>1</td><td>Prof. Dr. H. Syafrinaldi</td><td>Rektor</td></tr>"
        "<tr><td>2</td><td>Dr. H. Firdaus</td><td>Wakil Rektor I</td></tr>"
        "<tr><td>3</td><td>Dr. Hj. Siti Aminah</td><td>Wakil Rektor II</td></tr>"
        "</tbody></table>"
        "<p>Demikian daftar pimpinan.</p>"
        "</main></body></html>"
    )

    def test_tabel_diekstrak_sebagai_bagian_tersendiri(self):
        self.konten = self.HTML_TABEL
        hasil = modul.ambil_halaman(URL)

        tabel = hasil["tabel"]
        self.assertEqual(len(tabel), 1)
        self.assertEqual(tabel[0]["header"], ["No", "Nama", "Jabatan"])
        self.assertEqual(tabel[0]["jumlah_baris"], 3)
        self.assertEqual(tabel[0]["jumlah_kolom"], 3)
        self.assertTrue(tabel[0]["header_dari_th"])

        bagian_tabel = [x for x in hasil["bagian"] if x.get("jenis") == "tabel"]
        self.assertEqual(len(bagian_tabel), 1)
        isi = bagian_tabel[0]["teks"]
        self.assertIn("| No | Nama | Jabatan |", isi)
        self.assertIn("| 1 | Prof. Dr. H. Syafrinaldi | Rektor |", isi)
        self.assertIn("| 2 | Dr. H. Firdaus | Wakil Rektor I |", isi)
        self.assertIn("| 3 | Dr. Hj. Siti Aminah | Wakil Rektor II |", isi)

    def test_tabel_tidak_menempel_pada_paragraf(self):
        self.konten = self.HTML_TABEL
        hasil = modul.ambil_halaman(URL)

        for item in hasil["bagian"]:
            if item.get("jenis") == "tabel":
                self.assertNotIn("Berikut daftar", item["teks"])
                self.assertNotIn("Demikian daftar", item["teks"])
            else:
                self.assertNotIn("| No | Nama |", item["teks"])

    def test_tabel_tanpa_th_tetap_menyimpan_baris_pertama(self):
        self.konten = (
            "<html><head><title>Daftar</title></head><body><main>"
            "<table><tr><td>Nama</td><td>Jabatan</td></tr>"
            "<tr><td>Rektor</td><td>Prof. A</td></tr></table>"
            "</main></body></html>"
        )
        hasil = modul.ambil_halaman(URL)
        self.assertEqual(hasil["tabel"][0]["header"], ["Nama", "Jabatan"])
        self.assertFalse(hasil["tabel"][0]["header_dari_th"])
        self.assertEqual(hasil["tabel"][0]["jumlah_baris"], 1)


if __name__ == "__main__":
    unittest.main()
