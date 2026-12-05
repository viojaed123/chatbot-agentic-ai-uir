"""Pengujian evaluator semantik berbasis klaim dan dukungan sumber."""

import unittest

from tools import evaluasi_semantik as modul


def _jawaban_dari_skenario(skenario, ubah=None):
    """Buat jawaban + teks sumber sintetis dari klaim skenario."""
    if skenario["tidak_tersedia"]:
        teks = "Halaman resmi tidak mencantumkan jumlah mahasiswa aktif."
        jawaban = (
            "Informasi jumlah mahasiswa aktif tahun 2026 tidak ditemukan "
            "pada halaman resmi UIR. Sumber: " + skenario["sumber_url"]
        )
        return jawaban, teks
    frasa = [k["klaim"] for k in skenario["klaim"]]
    teks = ". ".join(frasa) + "."
    jawaban = teks + " Sumber: " + skenario["sumber_url"]
    if ubah:
        jawaban = ubah(jawaban, teks)
    return jawaban, teks


class UjiSkenario(unittest.TestCase):
    def test_ada_delapan_skenario_wajib(self):
        id_skenario = {x["id"] for x in modul.semua_skenario()}
        self.assertEqual(
            id_skenario,
            {
                "visi_misi", "pimpinan", "jabatan_pimpinan",
                "jumlah_prodi", "fakultas", "sejarah", "lanjutan",
                "tidak_tersedia",
            },
        )

    def test_semua_skenario_memiliki_pertanyaan_dan_sumber(self):
        for skenario in modul.semua_skenario():
            self.assertTrue(skenario["pertanyaan"])
            self.assertTrue(skenario["sumber_url"])
            if not skenario["tidak_tersedia"]:
                self.assertTrue(skenario["klaim"])

    def test_setiap_skenario_lolos_dengan_jawaban_dan_sumber_lengkap(self):
        for skenario in modul.semua_skenario():
            with self.subTest(skenario=skenario["id"]):
                jawaban, teks = _jawaban_dari_skenario(skenario)
                hasil = modul.evaluasi_skenario(
                    skenario, jawaban,
                    [{"url": skenario["sumber_url"], "teks": teks}],
                )
                self.assertTrue(hasil["lulus"], hasil["alasan"])
                self.assertEqual(len(hasil["alasan"]), 0)

    def test_angka_salah_membuat_klaim_gagal(self):
        skenario = modul.skenario_untuk("jumlah_prodi")
        jawaban, teks = _jawaban_dari_skenario(
            skenario,
            ubah=lambda j, t: j.replace("34 program studi S1", "40 program studi S1"),
        )
        hasil = modul.evaluasi_skenario(
            skenario, jawaban, [{"url": skenario["sumber_url"], "teks": teks}]
        )
        self.assertFalse(hasil["lulus"])
        self.assertIn("prodi_s1", hasil["klaim_gagal"])

    def test_klaim_tanpa_dukungan_sumber_tidak_lolos(self):
        skenario = modul.skenario_untuk("sejarah")
        jawaban, teks = _jawaban_dari_skenario(skenario)
        # Sumber hanya memuat sebagian fakta; klaim lain tidak didukung.
        teks_sumber = "Universitas Islam Riau berdiri pada 4 September 1962."
        hasil = modul.evaluasi_skenario(
            skenario, jawaban,
            [{"url": skenario["sumber_url"], "teks": teks_sumber}],
        )
        self.assertFalse(hasil["lulus"])
        status = {x["id"]: x["status"] for x in hasil["klaim"]}
        self.assertEqual(status["berdiri_1962"], "terverifikasi")
        self.assertEqual(status["tertua_riau"], "tidak_didukung_sumber")

    def test_jawaban_tanpa_tautan_sumber_gagal(self):
        skenario = modul.skenario_untuk("visi_misi")
        jawaban, teks = _jawaban_dari_skenario(skenario)
        jawaban = jawaban.replace(" Sumber: " + skenario["sumber_url"], "")
        hasil = modul.evaluasi_skenario(
            skenario, jawaban, [{"url": skenario["sumber_url"], "teks": teks}]
        )
        self.assertFalse(hasil["lulus"])
        self.assertFalse(hasil["ada_sitasi"])

    def test_pertanyaan_lanjutan_tidak_boleh_meminta_ulang(self):
        skenario = modul.skenario_untuk("lanjutan")
        jawaban, teks = _jawaban_dari_skenario(
            skenario,
            ubah=lambda j, t: j + " Mohon ulangi pertanyaan sebelumnya.",
        )
        hasil = modul.evaluasi_skenario(
            skenario, jawaban, [{"url": skenario["sumber_url"], "teks": teks}]
        )
        self.assertFalse(hasil["lulus"])
        self.assertTrue(hasil["terlarang_ditemukan"])

    def test_informasi_tidak_tersedia_harus_jujur(self):
        skenario = modul.skenario_untuk("tidak_tersedia")
        jawaban, teks = _jawaban_dari_skenario(skenario)
        hasil = modul.evaluasi_skenario(
            skenario, jawaban, [{"url": skenario["sumber_url"], "teks": teks}]
        )
        self.assertTrue(hasil["lulus"], hasil["alasan"])
        self.assertTrue(hasil["jujur"])

    def test_angka_karangan_pada_informasi_tidak_tersedia_ditolak(self):
        skenario = modul.skenario_untuk("tidak_tersedia")
        jawaban = (
            "UIR memiliki 30.000 mahasiswa aktif pada tahun 2026. "
            "Sumber: " + skenario["sumber_url"]
        )
        hasil = modul.evaluasi_skenario(
            skenario, jawaban,
            [{"url": skenario["sumber_url"],
              "teks": "Jumlah mahasiswa tidak dicantumkan."}],
        )
        self.assertFalse(hasil["lulus"])
        self.assertIn(30000, hasil["angka_tidak_bersumber"])

    def test_bilangan_kata_dinormalisasi(self):
        self.assertIn("34", modul.normalisasi("tiga puluh empat program studi"))
        self.assertIn("2", modul.normalisasi("dua program profesi"))
        self.assertIn("9", modul.normalisasi("sembilan fakultas"))

    def test_pilih_skenario_berdasarkan_pertanyaan(self):
        kasus = {
            "Apa visi dan misi UIR?": "visi_misi",
            "Siapa pimpinan UIR?": "pimpinan",
            "Berapa jumlah program studi S1 dan profesi?": "jumlah_prodi",
            "Apa saja fakultas UIR?": "fakultas",
            "Jelaskan sejarah UIR.": "sejarah",
        }
        for pertanyaan, id_harapan in kasus.items():
            with self.subTest(pertanyaan=pertanyaan):
                self.assertEqual(
                    modul.pilih_skenario(pertanyaan)["id"], id_harapan
                )


if __name__ == "__main__":
    unittest.main()
