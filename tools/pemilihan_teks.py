"""Pemilihan teks halaman berdasarkan bagian dan kata kunci.

Modul ini dipakai oleh server MCP agar teks halaman yang dikirim ke model
tidak dipotong secara sembarangan. Halaman tetap diekstrak utuh oleh
:mod:`tools.ambil_halaman`; bagian yang relevan dipilih, lalu sisanya
diringkas menjadi *outline* yang dapat diminta kembali oleh agen.

Prinsip:

* tidak mengarang teks; semua keluaran berasal dari ``teks``/``bagian``,
* urutan judul dan isi tetap dipertahankan,
* bila anggaran karakter tidak cukup, teks dipotong pada batas paragraf,
* bagian yang tidak terkirim tetap terlihat pada outline beserta panjangnya.
"""

import re

BATAS_DEFAULT = 7000
# Tabel tidak boleh dipotong buta pada batas halaman. Satu tabel boleh
# memakai anggaran sendiri yang lebih besar, tetapi tetap per bagian/chunk.
BATAS_TABEL = 12000
BATAS_JUDUL = 160

_STOP = frozenset("""
yang dan di ke dari untuk pada dengan dalam adalah ini itu atau juga akan
telah sudah belum tidak bukan bisa dapat harus oleh sebagai karena jika
apakah apa siapa kapan dimana bagaimana berapa mengapa adakah ada tentang
the and for with from this that are was were will can has have not you your
our their its his her they them we us of to in on at by as is be or an a
""".split())

_TOKEN = re.compile(r"[a-z0-9]{3,}")

# Sinonim hanya dipakai untuk memilih bagian, bukan untuk mengubah fakta.
_SINONIM = {
    "visi": ("visi", "vision", "pandangan"),
    "misi": ("misi", "mission"),
    "pimpinan": (
        "pimpinan", "rektor", "wakil", "dekan", "direktur", "leadership",
        "board", "struktur",
    ),
    "rektor": ("rektor", "wakil", "rector", "leadership"),
    "prodi": (
        "prodi", "program", "studi", "study", "studi", "jurusan",
        "department",
    ),
    "fakultas": ("fakultas", "faculty", "faculties"),
    "sejarah": (
        "sejarah", "berdiri", "didirikan", "history", "founded",
        "established", "profil",
    ),
    "profil": ("profil", "profile", "tentang", "about"),
    "akreditasi": ("akreditasi", "accreditation", "akredit"),
    "beasiswa": ("beasiswa", "scholarship", "scholarships"),
    "fasilitas": ("fasilitas", "sarana", "prasarana", "facility", "facilities"),
    "kontak": ("kontak", "contact", "alamat", "telepon", "email", "maps"),
    "dosen": ("dosen", "lecturer", "profesor", "professor", "guru", "besar"),
}

# Judul navigasi/dekoratif yang tidak boleh menang hanya karena kata umum.
_JUDUL_NOISE = frozenset({
    "menu", "gallery", "galeri", "contact", "kontak", "maps", "map",
    "gen unggul", "admission", "pmb uir", "report", "laporan", "guide",
    "panduan", "layanan dan informasi", "pranala penting", "important link",
    "services and information", "skip to content", "search", "cari",
})


def _token(teks):
    """Token huruf/angka bermakna dari teks."""
    if not isinstance(teks, str):
        return set()
    return {
        kata for kata in _TOKEN.findall(teks.lower())
        if kata not in _STOP
    }


def _perluas(kata_kunci):
    """Token kueri + sinonim yang relevan."""
    dasar = _token(kata_kunci)
    hasil = set(dasar)
    for kunci, varian in _SINONIM.items():
        if kunci in dasar or any(v in dasar for v in varian):
            hasil.update(varian)
    return hasil


def _frasa(kata_kunci):
    """Frasa pendek dari kueri untuk bonus kecocokan judul."""
    bersih = re.sub(r"[^a-z0-9 ]+", " ", str(kata_kunci or "").lower())
    bersih = re.sub(r"\s+", " ", bersih).strip()
    if not bersih:
        return []
    kata = [x for x in bersih.split() if x not in _STOP and len(x) >= 3]
    frasa = []
    for panjang in (4, 3, 2):
        for i in range(0, max(0, len(kata) - panjang + 1)):
            potong = " ".join(kata[i:i + panjang])
            if potong not in frasa:
                frasa.append(potong)
    return frasa[:8]


def _judul_rapi(judul):
    teks = re.sub(r"\s+", " ", str(judul or "")).strip()
    if len(teks) <= BATAS_JUDUL:
        return teks
    return teks[:BATAS_JUDUL].rsplit(" ", 1)[0] + "…"


def _normalisasi_bagian(bagian):
    """Ubah bagian menjadi list ``{"judul": str, "teks": str}`` yang aman.

    Bagian identik (judul dan isi sama) dibuang agar halaman dengan blok
    responsif ganda tidak mengirim teks yang sama dua kali. Urutan asli
    tetap dipertahankan.
    """
    hasil = []
    if not isinstance(bagian, (list, tuple)):
        return hasil
    terlihat = set()
    for item in bagian:
        if isinstance(item, dict):
            judul = _judul_rapi(item.get("judul") or "")
            teks = item.get("teks")
        elif isinstance(item, str):
            judul, teks = "", item
        else:
            continue
        if not isinstance(teks, str):
            continue
        teks = teks.strip()
        if not teks and not judul:
            continue
        kunci = (judul.lower(), re.sub(r"\s+", " ", teks).lower())
        if kunci in terlihat:
            continue
        terlihat.add(kunci)
        baru = {"judul": judul, "teks": teks}
        for nama in ("jenis", "header", "jumlah_baris", "jumlah_kolom", "header_dari_th"):
            if isinstance(item, dict) and nama in item:
                baru[nama] = item[nama]
        hasil.append(baru)
    return hasil


def _teks_tabel(teks):
    """Apakah teks memuat tabel Markdown (baris berawalan ``|``)?"""
    if not isinstance(teks, str):
        return False
    baris = [x.strip() for x in teks.splitlines() if x.strip()]
    return sum(1 for x in baris if x.startswith("|")) >= 2


def _potong_tabel(teks, batas):
    """Potong tabel per baris utuh; header dan urutan baris dipertahankan."""
    batas = max(80, int(batas))
    baris = teks.split("\n")
    awal = next(
        (i for i, x in enumerate(baris) if x.lstrip().startswith("|")), 0
    )
    pembuka = baris[:awal]
    tabel = baris[awal:]
    if not tabel:
        return teks, False

    if len(tabel) >= 2 and "---" in tabel[1]:
        kepala, isi = tabel[:2], tabel[2:]
    else:
        kepala, isi = tabel[:1], tabel[1:]

    dipilih = list(kepala)
    terpakai = sum(len(x) + 1 for x in pembuka + dipilih)
    terkirim = 0
    for line in isi:
        tambahan = len(line) + 1
        # Baris pertama selalu dikirim utuh (walau melebihi anggaran) agar
        # pasangan nama/jabatan tidak hilang; baris berikutnya mengikuti batas.
        if terkirim and terpakai + tambahan > batas:
            break
        dipilih.append(line)
        terpakai += tambahan
        terkirim += 1

    if terkirim < len(isi):
        dipilih.append(
            "… (tabel dipotong: %d dari %d baris)" % (terkirim, len(isi))
        )
        return "\n".join(pembuka + dipilih), True
    return "\n".join(pembuka + dipilih), False


def _jumlah_baris_tabel(teks):
    """Hitung baris data tabel (tanpa header dan pemisah)."""
    baris = [
        x.strip() for x in str(teks or "").splitlines()
        if x.strip().startswith("|")
    ]
    if not baris:
        return 0
    data = baris[2:] if len(baris) >= 2 and "---" in baris[1] else baris[1:]
    return sum(1 for x in data if not x.startswith("| …"))


def _pecah_paragraf(teks):
    """Pecah teks menjadi paragraf tanpa menghilangkan isi."""
    if not isinstance(teks, str):
        return []
    potong = re.split(r"\n\s*\n+", teks)
    return [x.strip() for x in potong if x.strip()]


def _potong_paragraf(teks, batas):
    """Ambil paragraf utuh sampai batas; tandai bila masih tersisa."""
    batas = max(80, int(batas))
    if _teks_tabel(teks):
        return _potong_tabel(teks, batas)
    if len(teks) <= batas:
        return teks, False
    dipilih, panjang = [], 0
    for paragraf in _pecah_paragraf(teks):
        tambahan = len(paragraf) + (2 if dipilih else 0)
        if dipilih and panjang + tambahan > batas:
            break
        if not dipilih and tambahan > batas:
            potong = paragraf[:batas]
            pos = max(potong.rfind(" "), potong.rfind("\n"))
            if pos > batas // 2:
                potong = potong[:pos]
            dipilih.append(potong.rstrip() + "…")
            panjang = len(dipilih[0])
            break
        dipilih.append(paragraf)
        panjang += tambahan
    if not dipilih:
        return teks[:batas].rstrip() + "…", True
    return "\n\n".join(dipilih), True


def _skor_bagian(judul, teks, kueri, frasa_sumber=""):
    """Skor kecocokan satu bagian; 0 berarti tidak relevan."""
    if not kueri:
        return 0
    judul_rendah = str(judul or "").lower().strip()
    isi = str(teks or "")
    token_judul = _token(judul)
    token_isi = _token(isi[:8000])

    skor = 6 * len(token_judul & kueri)
    skor += min(14, len(token_isi & kueri))

    # Frasa diambil dari kata kunci asli agar urutan seperti "visi misi"
    # tetap utuh; menyusun ulang dari himpunan token akan merusaknya.
    gabungan = (judul_rendah + " " + isi[:4000].lower())
    for frasa in _frasa(frasa_sumber):
        if frasa and frasa in gabungan:
            skor += 4

    # Judul yang persis menyebut topik harus menang atas paragraf panjang.
    if judul_rendah and any(
        kata in judul_rendah for kata in kueri if len(kata) >= 4
    ):
        skor += 5

    if judul_rendah in _JUDUL_NOISE:
        skor -= 12

    # Bagian yang isinya hanya menu/footer tidak boleh menang.
    if len(isi.strip()) < 60 and skor < 10:
        skor -= 4

    return max(0, skor)


def _outline(bagian):
    """Ringkasan bagian untuk memberi tahu agen apa yang belum terkirim.

    Judul navigasi/dekoratif tidak dicantumkan agar outline tidak memakan
    token. Indeks tetap indeks asli agar ``bagian=<indeks>`` tetap valid.
    """
    hasil = []
    for indeks, item in enumerate(bagian):
        judul = item["judul"] or "(tanpa judul)"
        if (item["judul"] or "").lower().strip() in _JUDUL_NOISE:
            continue
        hasil.append({
            "indeks": indeks,
            "judul": judul,
            "panjang": len(item["teks"]),
        })
    return hasil


def _cari_bagian_eksplisit(bagian, pilihan):
    """Cari bagian berdasarkan indeks atau potongan judul."""
    if pilihan is None or pilihan == "":
        return []
    teks = str(pilihan).strip()
    if teks.isdigit():
        indeks = int(teks)
        if 0 <= indeks < len(bagian):
            return [(indeks, bagian[indeks])]
        return []
    rendah = teks.lower()
    return [
        (indeks, item)
        for indeks, item in enumerate(bagian)
        if rendah in (item["judul"] or "").lower()
    ]


def pilih_teks(teks, bagian=None, kata_kunci="", batas=BATAS_DEFAULT,
               pilih_bagian=None, batas_tabel=BATAS_TABEL):
    """Pilih teks yang relevan tanpa memotong bagian secara sembarangan.

    ``bagian`` adalah daftar bagian hasil ekstraksi. Bila kosong, fungsi
    memakai ``teks`` datar dan memilih paragraf yang cocok. ``pilih_bagian``
    dapat berisi indeks atau potongan judul untuk mengambil satu bagian
    tertentu. Tabel memakai ``batas_tabel`` per chunk agar header dan baris
    tetap utuh. Kembalian selalu berupa dictionary yang aman diserialisasi.
    """
    if not isinstance(batas, int) or isinstance(batas, bool) or batas < 200:
        batas = BATAS_DEFAULT
    if (
        not isinstance(batas_tabel, int)
        or isinstance(batas_tabel, bool)
        or batas_tabel < batas
    ):
        batas_tabel = max(batas, BATAS_TABEL)

    daftar = _normalisasi_bagian(bagian)
    kueri = _perluas(kata_kunci)
    dipilih = []
    mode = "tanpa_kata_kunci"

    if pilih_bagian not in (None, ""):
        dipilih = _cari_bagian_eksplisit(daftar, pilih_bagian)
        mode = "bagian"
        if not dipilih:
            # Jangan diam-diam mengirim seluruh halaman ketika agen meminta
            # bagian tertentu yang tidak ada; beri status yang jelas.
            return {
                "teks": "",
                "cakupan": "bagian_tidak_ditemukan",
                "mode": mode,
                "bagian_dipilih": [],
                "jumlah_bagian": len(daftar),
                "outline": _outline(daftar),
                "panjang_terpilih": 0,
                "batas": batas,
                "pesan": "Bagian '%s' tidak ditemukan." % str(pilih_bagian),
            }
    elif kueri and daftar:
        skor = [
            (_skor_bagian(item["judul"], item["teks"], kueri, kata_kunci), indeks)
            for indeks, item in enumerate(daftar)
        ]
        # Abaikan kecocokan sangat lemah (mis. satu kata umum di paragraf
        # panjang) agar teks tidak membengkak tanpa alasan.
        ambang = 3
        dipilih = [
            (indeks, daftar[indeks])
            for nilai, indeks in sorted(skor, key=lambda x: (-x[0], x[1]))
            if nilai >= ambang
        ]
        if not dipilih:
            terbaik = max((nilai for nilai, _ in skor), default=0)
            if terbaik > 0:
                dipilih = [
                    (indeks, daftar[indeks])
                    for nilai, indeks in sorted(skor, key=lambda x: (-x[0], x[1]))
                    if nilai == terbaik
                ]
        if dipilih:
            mode = "kata_kunci"

    if not daftar:
        # Fallback untuk cache lama yang belum menyimpan bagian: pilih
        # paragraf yang memuat kata kunci, lalu kembalikan urutan aslinya.
        if kueri and teks:
            paragraf = _pecah_paragraf(teks)
            cocok = []
            for nomor, isi in enumerate(paragraf):
                nilai = _skor_bagian("", isi, kueri, kata_kunci)
                if nilai > 0:
                    cocok.append((nilai, nomor, isi))
            if cocok:
                cocok.sort(key=lambda x: (-x[0], x[1]))
                isi = "\n\n".join(x[2] for x in sorted(cocok, key=lambda x: x[1]))
                potong, terpotong = _potong_paragraf(isi, batas)
                return {
                    "teks": potong,
                    "cakupan": "sebagian" if terpotong else "terpilih",
                    "mode": "paragraf",
                    "bagian_dipilih": [],
                    "jumlah_bagian": 0,
                    "outline": [],
                    "panjang_terpilih": len(potong),
                    "batas": batas,
                }
        potong, terpotong = _potong_paragraf(teks or "", batas)
        return {
            "teks": potong,
            "cakupan": "sebagian" if terpotong else "lengkap",
            "mode": "datar",
            "bagian_dipilih": [],
            "jumlah_bagian": 0,
            "outline": [],
            "panjang_terpilih": len(potong),
            "batas": batas,
        }

    if not dipilih:
        dipilih = list(enumerate(daftar))
        mode = "semua"

    # Pilih blok dengan skor tertinggi lebih dulu, lalu tampilkan menurut
    # urutan asli agar judul dan isi tidak tertukar.
    skor_indeks = {
        indeks: _skor_bagian(item["judul"], item["teks"], kueri, kata_kunci)
        for indeks, item in dipilih
    }
    urut_prioritas = sorted(
        dipilih, key=lambda x: (-skor_indeks.get(x[0], 0), x[0])
    )

    blok, terpakai, terpotong, dilewati = [], 0, False, False
    tabel_status, tabel_dipakai = [], 0
    for indeks, item in urut_prioritas:
        judul = item["judul"]
        isi = item["teks"]
        blok_teks = (("## " + judul + "\n") if judul else "") + isi
        adalah_tabel = item.get("jenis") == "tabel" or _teks_tabel(isi)
        sisa = batas - terpakai
        # Satu tabel prioritas tertinggi boleh memakai anggaran per-chunk
        # yang lebih besar agar tidak kehilangan pasangan nama/jabatan.
        batas_item = sisa
        if adalah_tabel and tabel_dipakai == 0:
            batas_item = max(sisa, batas_tabel)
        if sisa <= 0 and not (adalah_tabel and tabel_dipakai == 0):
            dilewati = True
            break
        if len(blok_teks) > batas_item:
            potong, dipotong = _potong_paragraf(blok_teks, batas_item)
            if potong.strip():
                blok.append((indeks, potong))
                terpakai += len(potong) + 2
            terpotong = terpotong or dipotong
            if adalah_tabel:
                total = int(
                    item.get("jumlah_baris")
                    or _jumlah_baris_tabel(isi)
                )
                tabel_status.append({
                    "judul": judul,
                    "jumlah_kolom": int(item.get("jumlah_kolom") or 0),
                    "jumlah_baris": total,
                    "baris_terkirim": _jumlah_baris_tabel(potong),
                    "lengkap": not dipotong,
                })
                tabel_dipakai += 1
            if dipotong:
                break
            continue
        blok.append((indeks, blok_teks))
        terpakai += len(blok_teks) + 2
        if adalah_tabel:
            total = int(item.get("jumlah_baris") or _jumlah_baris_tabel(isi))
            tabel_status.append({
                "judul": judul,
                "jumlah_kolom": int(item.get("jumlah_kolom") or 0),
                "jumlah_baris": total,
                "baris_terkirim": _jumlah_baris_tabel(blok_teks),
                "lengkap": True,
            })
            tabel_dipakai += 1

    blok.sort(key=lambda x: x[0])
    keluaran = "\n\n".join(x[1] for x in blok)

    if mode == "semua":
        cakupan = "sebagian" if (terpotong or dilewati) else "lengkap"
    else:
        cakupan = "sebagian" if terpotong else "terpilih"

    return {
        "teks": keluaran,
        "cakupan": cakupan,
        "mode": mode,
        "bagian_dipilih": [
            {"indeks": indeks, "judul": daftar[indeks]["judul"]}
            for indeks, _ in blok
        ],
        "jumlah_bagian": len(daftar),
        "outline": _outline(daftar),
        "panjang_terpilih": len(keluaran),
        "batas": batas,
        "tabel": tabel_status,
    }
