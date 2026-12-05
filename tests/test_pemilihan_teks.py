"""Pengujian modul pemilihan teks halaman berbasis bagian.

Modul ini tidak mengarang teks: semua keluaran berasal dari teks/bagian yang
diberikan. Pengujian memastikan bagian relevan terpilih, anggaran dihormati,
dan permintaan bagian yang tidak ada tidak diam-diam mengirim seluruh halaman.
"""

import unittest

from tools import pemilihan_teks as modul


BAGIAN = [
    {
        "judul": "Vision of Universitas Islam Riau",
        "teks": "Menjadi universitas Islam berkelas dunia.",
    },
    {
        "judul": "Mission of Universitas Islam Riau",
        "teks": (
            "1. Menerapkan Alquran dan Sunnah.\n"
            "2. Menyelenggarakan pendidikan global berbasis iman dan takwa.\n"
            "3. Mengembangkan ilmu pengetahuan dan teknologi."
        ),
    },
    {
        "judul": "Gallery",
        "teks": "",
    },
    {
        "judul": "Mission of Universitas Islam Riau",
        "teks": (
            "1. Menerapkan Alquran dan Sunnah.\n"
            "2. Menyelenggarakan pendidikan global berbasis iman dan takwa.\n"
            "3. Mengembangkan ilmu pengetahuan dan teknologi."
        ),
    },
]


class UjiPemilihanTeks(unittest.TestCase):
    def test_kata_kunci_memilih_bagian_relevan(self):
        hasil = modul.pilih_teks(
            "", BAGIAN, kata_kunci="visi misi", batas=7000
        )
        self.assertEqual(hasil["mode"], "kata_kunci")
        self.assertEqual(hasil["cakupan"], "terpilih")
        self.assertIn("Vision of Universitas Islam Riau", hasil["teks"])
        self.assertIn("Mission of Universitas Islam Riau", hasil["teks"])
        self.assertIn("Menerapkan Alquran", hasil["teks"])
        self.assertNotIn("Gallery", hasil["teks"])

    def test_bagian_identik_dibuang(self):
        hasil = modul.pilih_teks("", BAGIAN, kata_kunci="", batas=7000)
        self.assertEqual(hasil["jumlah_bagian"], 3)
        self.assertEqual(hasil["teks"].count("Menerapkan Alquran"), 1)

    def test_outline_tidak_memuat_judul_noise(self):
        hasil = modul.pilih_teks("", BAGIAN, kata_kunci="visi", batas=7000)
        judul = [item["judul"] for item in hasil["outline"]]
        self.assertNotIn("Gallery", judul)
        # Indeks tetap indeks asli agar permintaan bagian tetap valid.
        self.assertTrue(all(isinstance(item["indeks"], int) for item in hasil["outline"]))

    def test_pilih_bagian_berdasarkan_indeks(self):
        hasil = modul.pilih_teks(
            "", BAGIAN, kata_kunci="", batas=7000, pilih_bagian="1"
        )
        self.assertEqual(hasil["mode"], "bagian")
        self.assertIn("Menerapkan Alquran", hasil["teks"])
        self.assertNotIn("berkelas dunia", hasil["teks"])

    def test_pilih_bagian_berdasarkan_judul(self):
        hasil = modul.pilih_teks(
            "", BAGIAN, kata_kunci="", batas=7000, pilih_bagian="vision"
        )
        self.assertIn("berkelas dunia", hasil["teks"])
        self.assertNotIn("Alquran", hasil["teks"])

    def test_pilih_bagian_tidak_ditemukan_tidak_mengirim_semua(self):
        hasil = modul.pilih_teks(
            "", BAGIAN, kata_kunci="", batas=7000, pilih_bagian="tidak ada"
        )
        self.assertEqual(hasil["cakupan"], "bagian_tidak_ditemukan")
        self.assertEqual(hasil["teks"], "")
        self.assertIn("tidak ditemukan", hasil["pesan"])

    def test_tanpa_bagian_memilih_paragraf_datar(self):
        teks = (
            "Paragraf pembuka yang tidak relevan.\n\n"
            "Beasiswa UIR dibuka setiap tahun untuk mahasiswa berprestasi.\n\n"
            "Paragraf penutup yang juga tidak relevan."
        )
        hasil = modul.pilih_teks(teks, [], kata_kunci="beasiswa", batas=7000)
        self.assertEqual(hasil["mode"], "paragraf")
        self.assertIn("Beasiswa UIR dibuka", hasil["teks"])
        self.assertNotIn("Paragraf pembuka", hasil["teks"])

    def test_anggaran_dihormati_dan_cakupan_jujur(self):
        teks = "\n\n".join(
            "Paragraf %d berisi penjelasan panjang tentang program studi." % i
            for i in range(40)
        )
        hasil = modul.pilih_teks(teks, [], kata_kunci="", batas=300)
        self.assertLessEqual(len(hasil["teks"]), 320)
        self.assertEqual(hasil["cakupan"], "sebagian")

    def test_tanpa_kata_kunci_dan_tanpa_bagian_mengirim_teks_datar(self):
        hasil = modul.pilih_teks("Isi halaman.", [], kata_kunci="", batas=7000)
        self.assertEqual(hasil["mode"], "datar")
        self.assertEqual(hasil["cakupan"], "lengkap")
        self.assertEqual(hasil["teks"], "Isi halaman.")

    def test_bagian_kosong_dan_kueri_kosong_aman(self):
        hasil = modul.pilih_teks("", [], kata_kunci="", batas=7000)
        self.assertEqual(hasil["teks"], "")
        self.assertEqual(hasil["cakupan"], "lengkap")
        self.assertEqual(hasil["outline"], [])

    def test_batas_tidak_valid_dikembalikan_ke_default(self):
        hasil = modul.pilih_teks("teks", [], kata_kunci="", batas=10)
        self.assertEqual(hasil["batas"], modul.BATAS_DEFAULT)

    def test_tabel_kecil_dikirim_lengkap_walau_batas_halaman_kecil(self):
        teks = (
            "| No | Nama | Jabatan |\n"
            "| --- | --- | --- |\n"
            "| 1 | Prof. A | Rektor |\n"
            "| 2 | Dr. B | Wakil Rektor I |\n"
            "| 3 | Dr. C | Wakil Rektor II |"
        )
        bagian = [{
            "judul": "Pimpinan UIR",
            "teks": teks,
            "jenis": "tabel",
            "jumlah_baris": 3,
            "jumlah_kolom": 3,
        }]
        hasil = modul.pilih_teks(
            teks, bagian, kata_kunci="pimpinan", batas=500
        )
        self.assertIn("Prof. A", hasil["teks"])
        self.assertIn("Wakil Rektor II", hasil["teks"])
        self.assertEqual(len(hasil["tabel"]), 1)
        self.assertTrue(hasil["tabel"][0]["lengkap"])
        self.assertEqual(hasil["tabel"][0]["baris_terkirim"], 3)
        self.assertEqual(hasil["tabel"][0]["jumlah_baris"], 3)

    def test_tabel_besar_dipotong_per_baris_utuh(self):
        baris = [
            "| %d | Nama Pimpinan Nomor %d | Jabatan %d |" % (i, i, i)
            for i in range(1, 401)
        ]
        teks = "\n".join(
            ["| No | Nama | Jabatan |", "| --- | --- | --- |"] + baris
        )
        self.assertGreater(len(teks), modul.BATAS_TABEL)
        bagian = [{
            "judul": "Pimpinan UIR",
            "teks": teks,
            "jenis": "tabel",
            "jumlah_baris": len(baris),
            "jumlah_kolom": 3,
        }]
        hasil = modul.pilih_teks(
            teks, bagian, kata_kunci="pimpinan", batas=7000
        )
        self.assertEqual(len(hasil["tabel"]), 1)
        status = hasil["tabel"][0]
        self.assertFalse(status["lengkap"])
        self.assertLess(status["baris_terkirim"], status["jumlah_baris"])
        self.assertIn("tabel dipotong", hasil["teks"])
        # Setiap baris tabel yang terkirim harus utuh (tidak terpotong di
        # tengah sel); baris penanda penutup dikecualikan.
        for line in hasil["teks"].splitlines():
            if line.startswith("|") and "tabel dipotong" not in line:
                self.assertTrue(line.rstrip().endswith("|"), line)
        self.assertIn("| No | Nama | Jabatan |", hasil["teks"])


if __name__ == "__main__":
    unittest.main()
