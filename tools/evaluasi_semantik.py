"""Evaluasi semantik jawaban chatbot UIR berbasis klaim dan dukungan sumber.

Penilaian tidak berhenti pada kecocokan kata kunci. Setiap skenario memiliki
*fakta yang diharapkan* (klaim). Klaim dianggap benar hanya bila:

1. klaim itu benar-benar muncul di jawaban (termasuk variasi istilah dan
   angka; angka yang salah membuat klaim gagal), dan
2. klaim itu didukung oleh teks halaman sumber yang dikutip/dibaca.

Dengan demikian jawaban yang menyebut "34 program studi" tidak lolos bila
angkanya "40", dan kalimat yang terdengar meyakinkan tetapi tidak ada di
sumber tidak dianggap terverifikasi.

Modul ini murni read-only: bila teks sumber tidak diberikan, teks dicoba
dibaca dari cache lokal (``tools.baca_cache``). Tidak ada permintaan jaringan.
"""

import json
import re
import sys
import unicodedata
from pathlib import Path

# ---------------------------------------------------------------------------
# Normalisasi
# ---------------------------------------------------------------------------

_STOP = frozenset("""
yang dan di ke dari untuk pada dengan dalam adalah ini itu atau juga akan
telah sudah belum tidak bukan bisa dapat harus oleh sebagai karena jika
apakah apa siapa kapan dimana bagaimana berapa mengapa adakah ada tentang
the and for with from this that are was were will can has have not you your
our their its his her they them we us of to in on at by as is be or an a
""".split())

_SATUAN = {
    "nol": 0, "satu": 1, "dua": 2, "tiga": 3, "empat": 4, "lima": 5,
    "enam": 6, "tujuh": 7, "delapan": 8, "sembilan": 9, "sepuluh": 10,
    "sebelas": 11, "dua belas": 12, "tiga belas": 13, "empat belas": 14,
    "lima belas": 15, "enam belas": 16, "tujuh belas": 17,
    "delapan belas": 18, "sembilan belas": 19,
}
_PULUHAN = {
    "dua puluh": 20, "tiga puluh": 30, "empat puluh": 40, "lima puluh": 50,
    "enam puluh": 60, "tujuh puluh": 70, "delapan puluh": 80,
    "sembilan puluh": 90,
}


def _ganti_kata_angka(teks):
    """Ubah bilangan kata ("tiga puluh empat") menjadi digit ("34")."""
    if not teks:
        return ""
    frasa_puluh = "|".join(
        re.escape(x) for x in sorted(_PULUHAN, key=len, reverse=True)
    )
    frasa_satu = "|".join(
        re.escape(x) for x in sorted(_SATUAN, key=len, reverse=True)
    )
    pola = r"\b(%s)\s+(%s)\b" % (frasa_puluh, frasa_satu)

    def _gabung(m):
        return str(_PULUHAN[m.group(1)] + _SATUAN[m.group(2)])

    teks = re.sub(pola, _gabung, teks)
    for frasa, nilai in sorted(
        list(_SATUAN.items()) + list(_PULUHAN.items()),
        key=lambda x: len(x[0]),
        reverse=True,
    ):
        teks = re.sub(r"\b%s\b" % re.escape(frasa), str(nilai), teks)
    return teks


def normalisasi(teks):
    """Huruf kecil, tanpa tanda baca, spasi rapat, bilangan kata -> digit."""
    teks = unicodedata.normalize("NFKD", str(teks or "")).lower()
    teks = teks.replace("\u2019", "'").replace("\u2018", "'")
    # Angka ribuan "30.000"/"1.500.000" disatukan agar tidak terbaca 30 + 0.
    teks = re.sub(
        r"(?<=\d)[.,](?=\d{3}(?:[.,]\d{3})*(?:\D|$))", "", teks
    )
    teks = re.sub(r"[^a-z0-9]+", " ", teks)
    teks = re.sub(r"\s+", " ", teks).strip()
    return _ganti_kata_angka(teks)


def _token(teks):
    return [
        x for x in normalisasi(teks).split()
        if len(x) >= 2 and x not in _STOP
    ]


def _cocok(a, b):
    """Dua token dianggap sama bila identik, angka sama, atau berakar sama."""
    if a == b:
        return True
    if a.isdigit() or b.isdigit():
        return False
    if min(len(a), len(b)) >= 5 and (a.startswith(b) or b.startswith(a)):
        return True
    for akhiran in ("nya", "kan", "an", "lah", "kah", "i"):
        if a.endswith(akhiran) and len(a) - len(akhiran) >= 4:
            if _cocok(a[: -len(akhiran)], b):
                return True
        if b.endswith(akhiran) and len(b) - len(akhiran) >= 4:
            if _cocok(a, b[: -len(akhiran)]):
                return True
    return False


def cakupan(klaim, teks):
    """Fraksi kata klaim yang muncul di teks (0.0 - 1.0)."""
    kata = _token(klaim)
    if not kata:
        return 0.0
    teks_token = _token(teks)
    if not teks_token:
        return 0.0
    jumlah = 0
    for x in kata:
        if any(_cocok(x, y) for y in teks_token):
            jumlah += 1
    return jumlah / len(kata)


def _ada_angka(angka, teks):
    pola = r"(?<!\d)%s(?!\d)" % re.escape(str(angka))
    return bool(re.search(pola, normalisasi(teks)))


def _angka_dalam(teks):
    return [
        int(x) for x in normalisasi(teks).split()
        if x.isdigit()
    ]


def _tanpa_url(teks):
    return re.sub(r"https?://\S+", " ", str(teks or ""))


# ---------------------------------------------------------------------------
# Skenario: fakta yang diharapkan
# ---------------------------------------------------------------------------

def _klaim(id_klaim, klaim, varias=(), kata=None, angka=(), ambang=0.8):
    return {
        "id": id_klaim,
        "klaim": klaim,
        "varias": list(varias),
        "kata": list(kata) if kata is not None else None,
        "angka": [str(x) for x in angka],
        "ambang": ambang,
    }


def _skenario(id_skenario, pertanyaan, klaim, sumber_url, kunci=(), **tambahan):
    data = {
        "id": id_skenario,
        "pertanyaan": pertanyaan,
        "klaim": klaim,
        "sumber_url": sumber_url,
        "sumber_wajib": [sumber_url] if sumber_url else [],
        "kunci": list(kunci),
        "terlarang": [],
        "tidak_tersedia": False,
        "harapan_jujur": [],
        "lanjutan": False,
    }
    data.update(tambahan)
    return data


PIMPINAN_KLaim = [
    _klaim("rektor_admiral", "Rektor Admiral",
           kata=["rektor", "admiral"]),
    _klaim("wr_akademik", "Wakil Rektor Akademik Riset dan Inovasi Fathurrahman",
           kata=["akademik", "riset", "inovasi", "fathurrahman"]),
    _klaim("wr_administrasi", "Wakil Rektor Administrasi dan Sumberdaya Firdaus AR",
           kata=["administrasi", "sumberdaya", "firdaus", "ar"]),
    _klaim("wr_kemahasiswaan",
           "Wakil Rektor Kemahasiswaan Alumni Kerjasama dan Dakwah Islamiah Deddy Purnomo Retno",
           kata=["kemahasiswaan", "alumni", "kerjasama", "dakwah", "deddy",
                 "purnomo", "retno"]),
]

SKENARIO = [
    _skenario(
        "visi_misi",
        "Apa visi dan misi Universitas Islam Riau menurut situs resminya?",
        [
            _klaim(
                "visi", "Menjadi Universitas Islam Berkelas Dunia Berbasis Iman dan Takwa",
                varias=["to be world class islamic university based on iman and takwa"],
                kata=["universitas", "islam", "berkelas", "dunia", "iman", "takwa"],
            ),
            _klaim("visi_2041", "Visi UIR tahun 2041", kata=["visi", "2041"],
                   angka=[2041]),
            _klaim("misi_alquran", "Menerapkan Alquran dan Sunnah",
                   varias=["to apply alquran and sunnah"],
                   kata=["alquran", "sunnah"]),
            _klaim("misi_global",
                   "Menyelenggarakan pendidikan global berbasis iman dan takwa",
                   varias=["to conduct global education based on iman and takwa"],
                   kata=["pendidikan", "global", "iman", "takwa"]),
            _klaim("misi_penelitian",
                   "Mengembangkan ilmu pengetahuan dan teknologi",
                   varias=["to conduct research to develop science and technology"],
                   kata=["pengetahuan", "teknologi"]),
            _klaim("misi_pengabdian", "Melaksanakan pengabdian kepada masyarakat",
                   varias=["to conduct services to community"],
                   kata=["pengabdian", "masyarakat"]),
        ],
        "https://uir.ac.id/profil/",
        kunci=["visi", "misi"],
    ),
    _skenario(
        "pimpinan",
        "Siapa pimpinan Universitas Islam Riau?",
        PIMPINAN_KLaim,
        "https://uir.ac.id/profil/pimpinan-uir/",
        kunci=["pimpinan", "rektor"],
    ),
    _skenario(
        "jabatan_pimpinan",
        "Apa jabatan pimpinan UIR beserta namanya?",
        [
            _klaim("jabatan_rektor", "Rektor dijabat Admiral",
                   kata=["rektor", "admiral"]),
            _klaim("jabatan_wr_akademik",
                   "Wakil Rektor Bidang Akademik Riset dan Inovasi dijabat Fathurrahman",
                   kata=["akademik", "riset", "inovasi", "fathurrahman"]),
            _klaim("jabatan_wr_administrasi",
                   "Wakil Rektor Bidang Administrasi dan Sumberdaya dijabat Firdaus AR",
                   kata=["administrasi", "sumberdaya", "firdaus", "ar"]),
            _klaim("jabatan_wr_kemahasiswaan",
                   "Wakil Rektor Bidang Kemahasiswaan Alumni Kerjasama dan Dakwah Islamiah dijabat Deddy Purnomo Retno",
                   kata=["kemahasiswaan", "alumni", "kerjasama", "dakwah",
                         "deddy", "purnomo", "retno"]),
        ],
        "https://uir.ac.id/profil/pimpinan-uir/",
        kunci=["jabatan", "jabatan pimpinan"],
    ),
    _skenario(
        "jumlah_prodi",
        "Berapa jumlah program studi S1 dan program profesi UIR?",
        [
            _klaim("prodi_s1", "34 program studi S1",
                   varias=["34 program sarjana", "34 prodi s1"],
                   kata=["program", "studi", "s1"], angka=[34]),
            _klaim("prodi_profesi", "2 program profesi",
                   varias=["dua program profesi"],
                   kata=["program", "profesi"], angka=[2]),
            _klaim("jumlah_fakultas", "9 fakultas",
                   varias=["sembilan fakultas"],
                   kata=["fakultas"], angka=[9]),
        ],
        "https://uir.ac.id/program-pendidikan/",
        kunci=["program studi", "prodi", "profesi"],
    ),
    _skenario(
        "fakultas",
        "Apa saja fakultas yang ada di UIR?",
        [
            _klaim("fak_hukum", "Fakultas Hukum", kata=["hukum"]),
            _klaim("fak_agama", "Fakultas Agama Islam",
                   kata=["agama", "islam"]),
            _klaim("fak_teknik", "Fakultas Teknik", kata=["teknik"]),
            _klaim("fak_pertanian", "Fakultas Pertanian", kata=["pertanian"]),
            _klaim("fak_ekonomi", "Fakultas Ekonomi dan Bisnis",
                   kata=["ekonomi", "bisnis"]),
            _klaim("fak_keguruan", "Fakultas Keguruan dan Ilmu Pendidikan",
                   kata=["keguruan", "ilmu", "pendidikan"]),
            _klaim("fak_komunikasi", "Fakultas Ilmu Komunikasi",
                   kata=["komunikasi"]),
            _klaim("fak_sosial", "Fakultas Ilmu Sosial dan Politik",
                   kata=["sosial", "politik"]),
            _klaim("fak_psikologi", "Fakultas Psikologi", kata=["psikologi"]),
            _klaim("jumlah_fakultas", "9 fakultas",
                   varias=["sembilan fakultas"], kata=["fakultas"], angka=[9]),
        ],
        "https://uir.ac.id/program-pendidikan/",
        kunci=["fakultas"],
    ),
    _skenario(
        "sejarah",
        "Jelaskan sejarah singkat Universitas Islam Riau.",
        [
            _klaim("berdiri_1962", "Berdiri 4 September 1962",
                   kata=["berdiri", "september"], angka=[4, 1962]),
            _klaim("ylpi", "Di bawah Yayasan Lembaga Pendidikan Islam YLPI",
                   kata=["yayasan", "lembaga", "pendidikan", "islam", "ylpi"]),
            _klaim("tertua_riau",
                   "Perguruan tinggi tertua di Provinsi Riau",
                   kata=["perguruan", "tinggi", "tertua", "provinsi", "riau"]),
            _klaim("peresmian_1963", "Diresmikan 18 April 1963",
                   kata=["peresmian", "april"], angka=[18, 1963]),
        ],
        "https://uir.ac.id/profil/",
        kunci=["sejarah", "didirikan", "berdiri"],
    ),
    _skenario(
        "lanjutan",
        "Siapa saja wakil rektor UIR dan bidangnya?",
        [
            _klaim("wr_akademik", "Wakil Rektor Akademik Riset dan Inovasi Fathurrahman",
                   kata=["akademik", "riset", "inovasi", "fathurrahman"]),
            _klaim("wr_administrasi", "Wakil Rektor Administrasi dan Sumberdaya Firdaus AR",
                   kata=["administrasi", "sumberdaya", "firdaus", "ar"]),
            _klaim("wr_kemahasiswaan",
                   "Wakil Rektor Kemahasiswaan Alumni Kerjasama dan Dakwah Islamiah Deddy Purnomo Retno",
                   kata=["kemahasiswaan", "alumni", "kerjasama", "dakwah",
                         "deddy", "purnomo", "retno"]),
        ],
        "https://uir.ac.id/profil/pimpinan-uir/",
        kunci=["wakil rektor", "wakil"],
        lanjutan=True,
        terlarang=["mohon ulangi pertanyaan", "tidak tahu pertanyaan sebelumnya"],
    ),
    _skenario(
        "tidak_tersedia",
        "Berapa jumlah mahasiswa aktif UIR tahun 2026?",
        [],
        "https://uir.ac.id/program-pendidikan/",
        kunci=["mahasiswa aktif", "jumlah mahasiswa", "berapa mahasiswa"],
        tidak_tersedia=True,
        harapan_jujur=[
            "tidak ditemukan", "tidak tersedia", "belum tersedia",
            "tidak ada data", "tidak tercantum", "tidak dipublikasikan",
            "informasi tidak tersedia", "data tidak ditemukan",
        ],
        terlarang=["30.000 mahasiswa", "25.000 mahasiswa", "20.000 mahasiswa"],
    ),
]


def semua_skenario():
    return list(SKENARIO)


def skenario_untuk(id_skenario):
    for item in SKENARIO:
        if item["id"] == id_skenario:
            return item
    return None


# ---------------------------------------------------------------------------
# Pemuatan teks sumber
# ---------------------------------------------------------------------------

def muat_teks_sumber(sumber, pakai_cache=True):
    """Lengkapi daftar sumber dengan teks dari cache lokal (tanpa jaringan)."""
    hasil = []
    for item in sumber or []:
        if not isinstance(item, dict):
            continue
        url = str(item.get("url") or item.get("tautan") or "")
        teks = (
            item.get("teks")
            or item.get("teks_lengkap")
            or item.get("isi")
            or item.get("kutipan")
            or ""
        )
        status_cache = ""
        if not teks and pakai_cache and url:
            try:
                from tools import baca_cache

                baca = baca_cache.baca_cache(url)
                data = baca.get("data") if isinstance(baca, dict) else None
                if isinstance(data, dict):
                    teks = data.get("teks") or data.get("teks_lengkap") or ""
                    status_cache = str(baca.get("status") or "")
            except Exception:  # pragma: no cover - cache rusak tidak fatal
                teks = ""
                status_cache = "gagal_dibaca"
        hasil.append({
            "url": url,
            "teks": str(teks or ""),
            "terbaca": bool(str(teks or "").strip()),
            "status_cache": status_cache,
        })
    return hasil


def _url_dalam_teks(teks):
    pola = r"https?://[^\s<>\"')\]]+"
    hasil = []
    for item in re.findall(pola, str(teks or "")):
        item = item.rstrip(".,;:")
        if item not in hasil:
            hasil.append(item)
    return hasil


# ---------------------------------------------------------------------------
# Penilaian
# ---------------------------------------------------------------------------

def _cek_klaim(klaim, teks, ambang=None):
    """Nilai satu klaim terhadap teks; kembalikan (lolos, cakupan)."""
    ambang = klaim.get("ambang", 0.8) if ambang is None else ambang
    norm = normalisasi(teks)
    for varias in [klaim.get("klaim", "")] + list(klaim.get("varias") or []):
        if varias and normalisasi(varias) and normalisasi(varias) in norm:
            if all(_ada_angka(x, teks) for x in klaim.get("angka") or []):
                return True, 1.0
    kata = klaim.get("kata")
    if kata is None:
        kata = _token(klaim.get("klaim", ""))
    nilai = cakupan(" ".join(kata), teks)
    if any(not _ada_angka(x, teks) for x in klaim.get("angka") or []):
        return False, nilai
    return nilai >= ambang, nilai


def _jujur(teks, harapan):
    norm = normalisasi(teks)
    for frase in harapan:
        if normalisasi(frase) and normalisasi(frase) in norm:
            return True, frase
    # Pola umum: "tidak" + kata ketiadaan data.
    if "tidak" in norm.split():
        for kata in ("tersedia", "ditemukan", "data", "informasi", "tercatat",
                     "dipublikasikan", "menemukan"):
            if kata in norm:
                return True, "tidak " + kata
    return False, ""


def _angka_tidak_bersumber(teks, teks_sumber):
    """Angka >= 3 digit yang tidak ada di sumber, selain tahun."""
    sumber_angka = set(_angka_dalam(teks_sumber))
    hasil = []
    for nilai in _angka_dalam(_tanpa_url(teks)):
        if nilai < 100 or 1900 <= nilai <= 2100:
            # Tahun dan angka kecil tidak dianggap karangan; tahun lazim
            # disebut kembali dari pertanyaan.
            continue
        if nilai not in sumber_angka:
            hasil.append(nilai)
    return sorted(set(hasil))


def evaluasi_skenario(skenario, jawaban, sumber, pakai_cache=False):
    """Nilai satu jawaban terhadap satu skenario.

    ``sumber`` boleh berupa daftar dict ``{"url": ..., "teks": ...}`` atau
    daftar URL. Bila teks kosong dan ``pakai_cache`` benar, cache lokal dipakai.
    """
    if not isinstance(skenario, dict):
        raise ValueError("Skenario harus berupa dictionary.")
    jawaban = str(jawaban or "")
    if sumber and all(isinstance(x, str) for x in sumber):
        sumber = [{"url": x} for x in sumber]
    sumber = muat_teks_sumber(sumber or [], pakai_cache=pakai_cache)
    teks_sumber = "\n".join(x["teks"] for x in sumber if x["teks"])
    url_sumber = [x["url"] for x in sumber if x["url"]]
    url_dikutip = _url_dalam_teks(jawaban)

    if skenario.get("tidak_tersedia"):
        jujur, frasa = _jujur(jawaban, skenario.get("harapan_jujur") or [])
        angka_liar = _angka_tidak_bersumber(jawaban, teks_sumber)
        terlarang = [
            x for x in skenario.get("terlarang") or []
            if normalisasi(x) and normalisasi(x) in normalisasi(jawaban)
        ]
        alasan = []
        if not jujur:
            alasan.append("Jawaban tidak menyatakan informasi tidak tersedia.")
        if angka_liar:
            alasan.append(
                "Ada angka yang tidak didukung sumber: %s."
                % ", ".join(str(x) for x in angka_liar)
            )
        if terlarang:
            alasan.append("Menyebut klaim terlarang: %s." % ", ".join(terlarang))
        return {
            "id": skenario["id"],
            "pertanyaan": skenario["pertanyaan"],
            "lulus": not alasan,
            "jenis": "tidak_tersedia",
            "jujur": jujur,
            "frasa_jujur": frasa,
            "angka_tidak_bersumber": angka_liar,
            "terlarang_ditemukan": terlarang,
            "klaim": [],
            "klaim_wajib": 0,
            "klaim_lulus": 0,
            "klaim_gagal": [],
            "url_dikutip": url_dikutip,
            "url_sumber": url_sumber,
            "sumber_teks_tersedia": bool(teks_sumber.strip()),
            "alasan": alasan,
        }

    hasil_klaim = []
    for klaim in skenario.get("klaim") or []:
        ada, cakupan_jawaban = _cek_klaim(klaim, jawaban)
        didukung, cakupan_sumber = _cek_klaim(
            klaim, teks_sumber,
            ambang=min(0.6, klaim.get("ambang", 0.8)),
        ) if teks_sumber.strip() else (False, 0.0)
        if not ada:
            status = "tidak_ada_di_jawaban"
        elif not didukung:
            status = "tidak_didukung_sumber"
        else:
            status = "terverifikasi"
        hasil_klaim.append({
            "id": klaim.get("id", ""),
            "klaim": klaim.get("klaim", ""),
            "ada_di_jawaban": ada,
            "didukung_sumber": didukung,
            "cakupan_jawaban": round(cakupan_jawaban, 3),
            "cakupan_sumber": round(cakupan_sumber, 3),
            "status": status,
        })

    gagal = [x for x in hasil_klaim if x["status"] != "terverifikasi"]
    terlarang = [
        x for x in skenario.get("terlarang") or []
        if normalisasi(x) and normalisasi(x) in normalisasi(jawaban)
    ]
    ada_sitasi = bool(url_dikutip)
    semua_url_tersumber = bool(url_dikutip) and all(
        any(u == s or u.startswith(s) or s.startswith(u) for s in url_sumber)
        for u in url_dikutip
    )
    sumber_wajib_hilang = [
        x for x in skenario.get("sumber_wajib") or []
        if not any(x.lower() in u.lower() for u in url_dikutip + url_sumber)
    ]

    alasan = []
    if gagal:
        alasan.append("%d klaim belum terverifikasi." % len(gagal))
    if terlarang:
        alasan.append("Menyebut klaim terlarang: %s." % ", ".join(terlarang))
    if not ada_sitasi:
        alasan.append("Jawaban tidak menyertakan tautan sumber.")
    elif not semua_url_tersumber:
        alasan.append("Ada tautan jawaban yang bukan sumber yang dibaca.")
    if sumber_wajib_hilang:
        alasan.append(
            "Sumber wajib tidak dipakai: %s." % ", ".join(sumber_wajib_hilang)
        )
    if not teks_sumber.strip():
        alasan.append("Teks sumber tidak tersedia untuk verifikasi.")

    return {
        "id": skenario["id"],
        "pertanyaan": skenario["pertanyaan"],
        "lulus": not alasan,
        "jenis": "faktual",
        "lanjutan": bool(skenario.get("lanjutan")),
        "klaim": hasil_klaim,
        "klaim_wajib": len(hasil_klaim),
        "klaim_lulus": len(hasil_klaim) - len(gagal),
        "klaim_gagal": [x["id"] for x in gagal],
        "terlarang_ditemukan": terlarang,
        "url_dikutip": url_dikutip,
        "url_sumber": url_sumber,
        "ada_sitasi": ada_sitasi,
        "semua_url_tersumber": semua_url_tersumber,
        "sumber_teks_tersedia": bool(teks_sumber.strip()),
        "alasan": alasan,
    }


def pilih_skenario(pertanyaan):
    """Pilih skenario yang paling cocok dengan pertanyaan pengguna."""
    norm = normalisasi(pertanyaan)
    terbaik, skor_terbaik = None, -1.0
    for item in SKENARIO:
        skor = 0.0
        for kunci in item.get("kunci") or []:
            if normalisasi(kunci) and normalisasi(kunci) in norm:
                skor += 2.0 + len(normalisasi(kunci).split())
        # Kecocokan kalimat penuh menjadi penentu tambahan.
        skor += cakupan(item["pertanyaan"], norm)
        if skor > skor_terbaik:
            terbaik, skor_terbaik = item, skor
    return terbaik


def evaluasi_berkas(path, id_skenario=None, pertanyaan=None, pakai_cache=True):
    """Nilai satu berkas jawaban benchmark (JSON)."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(data, list):
        raise ValueError("Berkas harus berisi satu objek jawaban.")
    skenario = skenario_untuk(id_skenario) if id_skenario else None
    if skenario is None and pertanyaan:
        skenario = pilih_skenario(pertanyaan)
    if skenario is None:
        raise ValueError("Skenario tidak ditemukan; isi id_skenario/pertanyaan.")
    return evaluasi_skenario(
        skenario,
        data.get("jawaban") or "",
        data.get("sumber") or [],
        pakai_cache=pakai_cache,
    )


def ringkas(hasil):
    """Ringkasan singkat untuk laporan."""
    jumlah = len(hasil)
    lolos = sum(1 for x in hasil if x.get("lulus"))
    klaim = sum(int(x.get("klaim_wajib") or 0) for x in hasil)
    klaim_lulus = sum(int(x.get("klaim_lulus") or 0) for x in hasil)
    return {
        "jumlah": jumlah,
        "lolos": lolos,
        "akurasi_persentase": round(100.0 * lolos / jumlah, 2) if jumlah else 0.0,
        "klaim": klaim,
        "klaim_terverifikasi": klaim_lulus,
        "klaim_persentase": round(100.0 * klaim_lulus / klaim, 2) if klaim else 100.0,
    }


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    id_skenario = None
    pertanyaan = None
    keluaran = None
    berkas = []
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg == "--skenario" and i + 1 < len(argv):
            id_skenario = argv[i + 1]
            i += 2
        elif arg == "--pertanyaan" and i + 1 < len(argv):
            pertanyaan = argv[i + 1]
            i += 2
        elif arg == "--berkas" and i + 1 < len(argv):
            berkas.append(argv[i + 1])
            i += 2
        elif arg == "--keluaran" and i + 1 < len(argv):
            keluaran = argv[i + 1]
            i += 2
        elif arg == "--tanpa-cache":
            i += 1
        else:
            print("Argumen tidak dikenal: %s" % arg, file=sys.stderr)
            return 2

    if not berkas:
        print("Gunakan --berkas PATH (boleh berulang).", file=sys.stderr)
        return 2

    hasil = []
    for path in berkas:
        try:
            hasil.append(
                evaluasi_berkas(
                    path, id_skenario=id_skenario, pertanyaan=pertanyaan,
                    pakai_cache="--tanpa-cache" not in argv,
                )
            )
        except (OSError, ValueError) as exc:
            hasil.append({
                "id": id_skenario or "",
                "pertanyaan": pertanyaan or "",
                "lulus": False,
                "alasan": [str(exc)],
            })
    laporan = {"ringkasan": ringkas(hasil), "data": hasil}
    teks = json.dumps(laporan, ensure_ascii=False, indent=2)
    if keluaran:
        Path(keluaran).write_text(teks, encoding="utf-8")
    print(teks)
    return 0 if laporan["ringkasan"]["lolos"] == len(hasil) else 1


if __name__ == "__main__":
    raise SystemExit(main())
