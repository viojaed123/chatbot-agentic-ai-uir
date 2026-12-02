"""Pengujian login mahasiswa dan riwayat percakapan per akun."""

import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from web.akun import AkunStore
from web.api import create_app


class Orketru:
    def __init__(self, nomor):
        self.nomor = nomor
        self.riwayat = []

    def tanya(self, pertanyaan):
        self.riwayat.append(pertanyaan)
        return {
            "ok": True,
            "status": "berhasil",
            "pesan": "",
            "jawaban": "ork{}:{}".format(self.nomor, pertanyaan),
            "sumber": [],
            "sumber_terbaca": [],
            "langkah": 1,
        }


class PembuatOrketru:
    def __init__(self):
        self.daftar = []

    def __call__(self):
        ork = Orketru(len(self.daftar))
        self.daftar.append(ork)
        return ork


class TestAkunDanRiwayat(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = AkunStore(Path(self.temp.name) / "uji.db")
        self.pembuat = PembuatOrketru()
        self.app = create_app(
            pembuat_orkestrator=self.pembuat,
            direktori_frontend=Path(self.temp.name) / "tanpa-frontend",
            penyimpanan_akun=self.store,
        )
        self.client = TestClient(self.app, raise_server_exceptions=False)

    def tearDown(self):
        self.client.close()
        self.temp.cleanup()

    def daftar(self, email, sandi="rahasia123"):
        return self.client.post(
            "/api/auth/register",
            json={"email": email, "password": sandi, "nama": "Mahasiswa"},
        )

    def test_daftar_login_me_logout(self):
        respons = self.daftar("a@uir.ac.id")
        self.assertEqual(respons.status_code, 200)
        self.assertEqual(respons.json()["pengguna"]["email"], "a@uir.ac.id")

        me = self.client.get("/api/auth/me")
        self.assertEqual(me.status_code, 200)
        self.assertEqual(me.json()["pengguna"]["nama"], "Mahasiswa")

        self.assertEqual(self.daftar("a@uir.ac.id").status_code, 400)
        self.assertEqual(
            self.daftar("b@uir.ac.id", "pendek").status_code, 400
        )

        logout = self.client.post("/api/auth/logout")
        self.assertEqual(logout.status_code, 200)
        self.assertEqual(self.client.get("/api/auth/me").status_code, 401)

        salah = self.client.post(
            "/api/auth/login",
            json={"email": "a@uir.ac.id", "password": "salahsandi"},
        )
        self.assertEqual(salah.status_code, 401)

        benar = self.client.post(
            "/api/auth/login",
            json={"email": "a@uir.ac.id", "password": "rahasia123"},
        )
        self.assertEqual(benar.status_code, 200)

    def test_riwayat_terpisah_per_akun(self):
        self.daftar("a@uir.ac.id")
        chat = self.client.post(
            "/api/chat", json={"question": "Apa itu UIR?"}
        )
        self.assertEqual(chat.status_code, 200)
        percakapan_id = chat.json()["conversation_id"]

        daftar_a = self.client.get("/api/conversations").json()["conversations"]
        self.assertEqual(len(daftar_a), 1)
        self.assertEqual(daftar_a[0]["id"], percakapan_id)
        self.assertEqual(daftar_a[0]["jumlah_pesan"], 2)

        detail = self.client.get(f"/api/conversations/{percakapan_id}")
        self.assertEqual(detail.status_code, 200)
        pesan = detail.json()["conversation"]["pesan"]
        self.assertEqual([item["peran"] for item in pesan], ["user", "assistant"])
        self.assertEqual(pesan[0]["konten"], "Apa itu UIR?")
        self.assertEqual(pesan[1]["konten"], "ork0:Apa itu UIR?")

        self.client.post("/api/auth/logout")
        self.daftar("b@uir.ac.id")
        self.assertEqual(
            self.client.get("/api/conversations").json()["conversations"], []
        )
        self.assertEqual(
            self.client.get(f"/api/conversations/{percakapan_id}").status_code,
            404,
        )
        self.assertEqual(
            self.client.delete(f"/api/conversations/{percakapan_id}").status_code,
            404,
        )

    def test_lanjutan_percakapan_memakai_sesi_agen_sama(self):
        self.daftar("a@uir.ac.id")
        pertama = self.client.post(
            "/api/chat", json={"question": "Pertanyaan satu"}
        ).json()
        self.assertIn("conversation_id", pertama)

        kedua = self.client.post(
            "/api/chat",
            json={
                "question": "Pertanyaan dua",
                "conversation_id": pertama["conversation_id"],
            },
        ).json()
        self.assertEqual(kedua["conversation_id"], pertama["conversation_id"])
        self.assertEqual(kedua["session_id"], pertama["session_id"])
        self.assertEqual(len(self.pembuat.daftar), 1)
        self.assertEqual(
            self.pembuat.daftar[0].riwayat,
            ["Pertanyaan satu", "Pertanyaan dua"],
        )

        daftar = self.client.get("/api/conversations").json()["conversations"]
        self.assertEqual(len(daftar), 1)
        self.assertEqual(daftar[0]["jumlah_pesan"], 4)
        self.assertEqual(daftar[0]["judul"], "Pertanyaan satu")

    def test_riwayat_wajib_login_dan_guest_tetap_bisa_chat(self):
        self.assertEqual(self.client.get("/api/conversations").status_code, 401)
        chat = self.client.post(
            "/api/chat",
            json={"question": "Tanpa akun", "conversation_id": "palsu"},
        )
        self.assertEqual(chat.status_code, 401)

        guest = self.client.post("/api/chat", json={"question": "Tanpa akun"})
        self.assertEqual(guest.status_code, 200)
        self.assertNotIn("conversation_id", guest.json())

    def test_hapus_percakapan_milik_sendiri(self):
        self.daftar("a@uir.ac.id")
        percakapan = self.client.post(
            "/api/chat", json={"question": "Hapus saya"}
        ).json()["conversation_id"]

        respons = self.client.delete(f"/api/conversations/{percakapan}")
        self.assertEqual(respons.status_code, 200)
        self.assertEqual(self.client.get("/api/conversations").json()["conversations"], [])


if __name__ == "__main__":
    unittest.main()
