"""Mengambil teks halaman publik yang aman; tidak merangkum atau memanggil AI.

Sejak fitur Open Web Research, tool ini menerima:

* ``uir.ac.id`` dan seluruh ``*.uir.ac.id`` (prioritas utama), serta
* URL HTTPS publik lain yang lolos pemeriksaan :mod:`tools.web_access`
  (DNS publik, tanpa IP privat, robots.txt dihormati, ukuran/tipe dibatasi).

Isi halaman selalu diperlakukan sebagai DATA TIDAK TEPERCAYA. Metadata tanggal
hanya diisi bila benar-benar ditemukan di halaman/header; tidak pernah dikarang.
"""

import logging
import threading
from datetime import datetime, timezone
from html.parser import HTMLParser

from tools import web_access
from tools.cari_uir import _DiblokirRobots, _SitusTidakTersedia

LOGGER = logging.getLogger(__name__)
REQUEST_TIMEOUT = web_access.REQUEST_TIMEOUT
USER_AGENT = web_access.USER_AGENT
BATAS_TEKS = 20000
BATAS_JUDUL = 300
MAX_URL = web_access.MAX_URL

STATUS_BERHASIL = "berhasil"
STATUS_VALIDASI_GAGAL = "validasi_gagal"
STATUS_DIBLOKIR_ROBOTS = "diblokir_robots"
STATUS_SITUS_TIDAK_TERSEDIA = "situs_tidak_tersedia"
STATUS_KONTEN_KOSONG = "konten_kosong"
STATUS_TERLALU_BESAR = "terlalu_besar"
STATUS_TIPE_TIDAK_DIDUKUNG = "tipe_tidak_didukung"

_SKIP = frozenset({
    "script", "style", "noscript", "svg", "form", "nav", "footer",
    "header", "iframe", "video", "audio", "picture", "canvas",
    "template", "button", "select", "textarea",
})
_VOID = frozenset({
    "img", "input", "br", "hr", "meta", "link", "source", "track",
    "embed", "area", "base", "col", "param", "wbr",
})
_HIDDEN_CLASSES = frozenset({
    "screen-reader-text", "skip-link", "sr-only", "visually-hidden",
})
_BLOCK = frozenset({
    "p", "div", "br", "hr", "li", "ul", "ol", "dl", "dt", "dd",
    "tr", "td", "th", "table", "section", "article", "main",
    "blockquote", "pre", "figure", "figcaption",
    "h1", "h2", "h3", "h4", "h5", "h6",
})
_HEADING = frozenset({"h1", "h2", "h3", "h4", "h5", "h6"})

# Elementor kerap memakai <h2> untuk paragraf. Judul yang lebih panjang dari
# ini diperlakukan sebagai isi bagian agar kalimat penting tidak terpotong
# saat judul diringkas.
BATAS_JUDUL_BAGIAN = 140

# UIR memakai Elementor/ElementsKit. Menu, footer, sidebar, dan popup sering
# berupa <div>/<ul> biasa, bukan <nav>/<footer>. Fragmen ini membuang wadah
# dekoratif tersebut tanpa membuang isi utama (yang umumnya memakai kelas
# elementor-widget-text-editor / elementor-widget-image).
_NOISE_FRAGMEN = (
    "elementskit-menu", "ekit-nav", "ekit-menu", "ekit_modal",
    "ekit-modal", "nav-menu", "navbar", "menu-item", "menu-menu",
    "submenu", "offcanvas", "breadcrumb", "site-footer", "footer-widget",
    "elementor-location-footer", "elementor-location-header",
    "sidebar", "widget-area", "cookie", "consent", "share-", "related-",
    "comments-area", "comment-respond", "magnific-popup", "mfp-hide",
    "search-panel", "language-switcher", "skip-link", "screen-reader-text",
    "sr-only", "visually-hidden",
)

# Metadata hasil pengambilan terakhir per thread. Dipakai agar hasil kaya
# (URL akhir, tanggal, hash) tetap tersedia tanpa mengubah tanda tangan
# ``_http_get`` yang sudah dipakai pengujian lama.
_TERAKHIR = threading.local()


def _tersembunyi(attrs):
    d = {str(k).lower(): (v or "") for k, v in attrs}
    if "hidden" in d or d.get("aria-hidden", "").lower() == "true":
        return True
    style = d.get("style", "").lower().replace(" ", "")
    if "display:none" in style or "visibility:hidden" in style:
        return True
    kelas = d.get("class", "").lower()
    if any(x in kelas.split() for x in _HIDDEN_CLASSES):
        return True
    penanda = (kelas + " " + d.get("id", "").lower())
    return any(fragmen in penanda for fragmen in _NOISE_FRAGMEN)


class _EkstraktorHTML(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title_parts, self.main_parts, self.all_parts = [], [], []
        self.main_bagian, self.all_bagian = [], []
        self.tabel_info = []
        self.in_title = False
        self.stack = []
        self._bagian_main = {"judul": "", "teks": []}
        self._bagian_all = {"judul": "", "teks": []}
        self._judul_parts = []
        self._judul_level = None
        self._judul_di_main = False
        # Status tabel yang sedang dibaca. ``None`` berarti di luar tabel.
        self._tabel = None

    def _skipped(self):
        return any(hidden for _, hidden in self.stack)

    def _in_main(self):
        return any(tag in ("main", "article") for tag, _ in self.stack)

    def _newline(self):
        self.all_parts.append("\n")
        if self._in_main():
            self.main_parts.append("\n")
        if self._judul_level is None:
            self._bagian_all["teks"].append("\n")
            if self._in_main():
                self._bagian_main["teks"].append("\n")

    def _simpan_bagian(self):
        """Pindahkan buffer bagian saat ini ke daftar bagian final."""
        self._simpan_satu_bagian(self.all_bagian, self._bagian_all)
        self._simpan_satu_bagian(self.main_bagian, self._bagian_main)

    @staticmethod
    def _simpan_satu_bagian(target, data):
        teks = _rapikan(data["teks"])
        judul = _rapikan(data["judul"]) if data["judul"] else ""
        if teks or judul:
            target.append({"judul": judul, "teks": teks})
        data["judul"] = ""
        data["teks"] = []

    # ------------------------------------------------------------------
    # Tabel: simpan header dan setiap baris utuh, jangan ratakan jadi teks
    # ------------------------------------------------------------------
    def _mulai_tabel(self):
        """Mulai menangkap satu tabel dan pisahkan dari paragraf di sekitarnya."""
        di_main = self._in_main()
        judul = self._bagian_main["judul"] if di_main else self._bagian_all["judul"]
        # Paragraf sebelum tabel tetap menjadi bagian sendiri; tabel tidak
        # boleh menempel pada teks sehingga pemilihan bagian tidak memotong
        # pasangan nama/jabatan.
        self._simpan_bagian()
        self._tabel = {
            "di_main": di_main,
            "judul": judul or "",
            "caption": [],
            "baris": [],
            "sel": [],
            "sel_parts": [],
            "sel_aktif": False,
            "di_caption": False,
            "sel_header": 0,
            "baris_header": 0,
            "kedalaman": 1,
        }

    def _selesai_sel(self):
        if self._tabel is None:
            return
        if self._tabel.get("sel_aktif"):
            teks = _satu_baris("".join(self._tabel["sel_parts"]))
            self._tabel["sel"].append(teks)
        self._tabel["sel_parts"] = []
        self._tabel["sel_aktif"] = False

    def _selesai_baris(self):
        if self._tabel is None:
            return
        self._selesai_sel()
        sel = self._tabel["sel"]
        if any(x.strip() for x in sel):
            if not self._tabel["baris"] and self._tabel["sel_header"]:
                self._tabel["baris_header"] = 1
            self._tabel["baris"].append(sel)
        self._tabel["sel"] = []
        self._tabel["sel_header"] = 0

    def _selesai_tabel(self):
        if self._tabel is None:
            return
        self._selesai_baris()
        data = self._tabel
        self._tabel = None

        baris = [
            [_potong_sel(x) for x in row[:12]]
            for row in data["baris"]
            if any(str(x).strip() for x in row)
        ]
        if not baris:
            return

        judul = _satu_baris(" ".join(data["caption"])) or data["judul"] or "Tabel"
        header = baris[0]
        isi = baris[1:]
        render = _render_tabel(header, isi)
        info = {
            "judul": judul,
            "teks": render,
            "jenis": "tabel",
            "header": header,
            "jumlah_baris": len(isi),
            "jumlah_kolom": max(len(x) for x in baris),
            "header_dari_th": bool(data["baris_header"]),
        }
        self.all_bagian.append(dict(info))
        if data["di_main"]:
            self.main_bagian.append(dict(info))
        self.all_parts.append("\n" + render + "\n")
        if data["di_main"]:
            self.main_parts.append("\n" + render + "\n")
        self.tabel_info.append({
            "judul": judul,
            "header": header,
            "jumlah_baris": len(isi),
            "jumlah_kolom": info["jumlah_kolom"],
            "header_dari_th": info["header_dari_th"],
        })

    def _mulai_judul(self, tag):
        self._simpan_bagian()
        self._judul_level = int(tag[1])
        self._judul_parts = []
        self._judul_di_main = self._in_main()

    def _tetapkan_judul(self, judul):
        """Simpan judul pendek, atau jadikan isi bila sebenarnya paragraf."""
        if len(judul) > BATAS_JUDUL_BAGIAN:
            self._bagian_all["judul"] = ""
            self._bagian_all["teks"].append(judul)
            if self._judul_di_main:
                self._bagian_main["judul"] = ""
                self._bagian_main["teks"].append(judul)
            return
        self._bagian_all["judul"] = judul
        if self._judul_di_main:
            self._bagian_main["judul"] = judul

    def _selesai_judul(self, tag):
        if self._judul_level is None:
            return
        if tag != "h%d" % self._judul_level:
            return
        self._tetapkan_judul(_rapikan(self._judul_parts))
        self._judul_level = None
        self._judul_parts = []
        self._judul_di_main = False

    def close(self):
        super().close()
        if self._judul_level is not None:
            self._tetapkan_judul(_rapikan(self._judul_parts))
            self._judul_level = None
        self._simpan_bagian()

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if self.in_title:
            return
        if tag == "title" and not self._skipped():
            self.in_title = True
            return
        if tag in _VOID:
            if self._tabel is not None and tag == "br":
                self._tabel["sel_parts"].append(" ")
            elif tag in _BLOCK:
                self._newline()
            return

        hidden = tag in _SKIP or _tersembunyi(attrs)

        # Tabel ditangkap sebagai struktur (header + baris utuh), bukan
        # diratakan menjadi satu teks panjang tanpa pasangan kolom.
        if self._tabel is None and tag == "table" and not hidden and not self._skipped():
            self.stack.append((tag, hidden))
            self._mulai_tabel()
            return
        if self._tabel is not None:
            self._tangani_tabel_mulai(tag, hidden)
            self.stack.append((tag, hidden))
            return

        if tag in _HEADING and not hidden and not self._skipped():
            self._mulai_judul(tag)
        self.stack.append((tag, hidden))
        if tag in _BLOCK and not hidden:
            self._newline()

    def _tangani_tabel_mulai(self, tag, hidden):
        """Perbarui status sel/baris saat berada di dalam tabel."""
        tabel = self._tabel
        if tabel is None:
            return
        if tag == "table":
            tabel["kedalaman"] += 1
        elif tag == "tr":
            self._selesai_baris()
        elif tag in ("td", "th"):
            self._selesai_sel()
            tabel["sel_aktif"] = True
            if tag == "th":
                tabel["sel_header"] += 1
        elif tag == "caption":
            tabel["di_caption"] = True
        elif tag == "br":
            if tabel["sel_aktif"]:
                tabel["sel_parts"].append(" ")
        elif tag in ("p", "div", "li", "ul", "ol"):
            if tabel["sel_aktif"]:
                tabel["sel_parts"].append(" ")

    def handle_startendtag(self, tag, attrs):
        if tag.lower() in _BLOCK and not self._skipped():
            self._newline()

    def handle_endtag(self, tag):
        tag = tag.lower()
        if self.in_title:
            if tag == "title":
                self.in_title = False
            return
        names = [x[0] for x in self.stack]
        if tag not in names:
            return

        if self._tabel is not None:
            self._tangani_tabel_selesai(tag)
            index = len(names) - 1 - names[::-1].index(tag)
            self.stack = self.stack[:index]
            return

        index = len(names) - 1 - names[::-1].index(tag)
        self.stack = self.stack[:index]
        if tag in _BLOCK:
            self._newline()
        if tag in _HEADING:
            self._selesai_judul(tag)

    def _tangani_tabel_selesai(self, tag):
        tabel = self._tabel
        if tabel is None:
            return
        if tag in ("td", "th"):
            self._selesai_sel()
        elif tag == "tr":
            self._selesai_baris()
        elif tag == "caption":
            tabel["di_caption"] = False
        elif tag == "table":
            tabel["kedalaman"] -= 1
            if tabel["kedalaman"] <= 0:
                self._selesai_tabel()

    def handle_data(self, data):
        if self.in_title:
            self.title_parts.append(data)
        elif not self._skipped():
            if self._tabel is not None:
                if self._tabel.get("di_caption"):
                    self._tabel["caption"].append(data)
                elif self._tabel.get("sel_aktif"):
                    self._tabel["sel_parts"].append(data)
                return
            self.all_parts.append(data)
            if self._in_main():
                self.main_parts.append(data)
            if self._judul_level is not None:
                self._judul_parts.append(data)
            else:
                self._bagian_all["teks"].append(data)
                if self._in_main():
                    self._bagian_main["teks"].append(data)


def _rapikan(parts):
    import re
    text = "".join(parts).replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace("\xa0", " ").replace("\u200b", "").replace("\ufeff", "")
    text = "".join(
        c for c in text
        if c in "\n\t" or ord(c) >= 32 and ord(c) != 127
    )
    lines = [
        re.sub(r"[ \t\f\v]+", " ", line).strip()
        for line in text.split("\n")
    ]
    out, previous_blank = [], True
    for line in lines:
        if line:
            out.append(line)
            previous_blank = False
        elif out and not previous_blank:
            out.append("")
            previous_blank = True
    return "\n".join(out).strip()


def _batasi(text, limit):
    if len(text) <= limit:
        return text
    part = text[:limit]
    pos = max(part.rfind(" "), part.rfind("\n"))
    if pos > limit // 2:
        part = part[:pos]
    return part.rstrip() + "…"


def _satu_baris(teks):
    """Rapatkan isi sel tabel menjadi satu baris tanpa kehilangan kata."""
    import re
    return re.sub(r"\s+", " ", str(teks or "")).strip()


def _potong_sel(teks):
    """Batasi satu sel sangat panjang agar satu baris tidak mendominasi."""
    nilai = _satu_baris(teks).replace("|", "\\|")
    if len(nilai) <= 500:
        return nilai
    return nilai[:500].rsplit(" ", 1)[0] + "…"


def _render_tabel(header, isi):
    """Render tabel sebagai Markdown; header dan urutan baris dipertahankan."""
    kolom = max([len(header)] + [len(x) for x in isi]) if header else 0
    kolom = max(1, min(kolom, 12))

    def baris_md(nilai):
        sel = list(nilai[:kolom]) + [""] * max(0, kolom - len(nilai))
        return "| " + " | ".join(x or "" for x in sel) + " |"

    keluaran = [baris_md(header), "| " + " | ".join(["---"] * kolom) + " |"]
    keluaran.extend(baris_md(x) for x in isi)
    return "\n".join(keluaran)


def _http_get(url):
    """Ambil isi URL lewat pengambil web aman (kompatibel dengan pengujian lama)."""
    try:
        hasil = web_access.ambil_url(url)
    except web_access.AksesWebDitolak as exc:
        _TERAKHIR.hasil = None
        if exc.status == web_access.STATUS_DIBLOKIR_ROBOTS:
            raise _DiblokirRobots(str(exc)) from exc
        raise _SitusTidakTersedia(str(exc)) from exc
    _TERAKHIR.hasil = hasil
    if not hasil.ok:
        raise _SitusTidakTersedia(hasil.alasan or "Pengambilan halaman gagal.")
    return hasil.isi


def _cek_robots(url):
    """Periksa robots.txt sebelum pengambilan (dipisah agar mudah diuji)."""
    try:
        web_access.cek_robots(url)
    except web_access.AksesWebDitolak as exc:
        if exc.status == web_access.STATUS_DIBLOKIR_ROBOTS:
            raise _DiblokirRobots(str(exc)) from exc
        raise _SitusTidakTersedia(str(exc)) from exc


def _hasil(status, ok, url, judul="", teks="", pesan=""):
    return {
        "ok": ok,
        "status": status,
        "url": url,
        "judul": judul,
        "teks": teks,
        "teks_lengkap": teks,
        "panjang": len(teks),
        "panjang_mentah": 0,
        "bagian": [],
        "jumlah_bagian": 0,
        "tabel": [],
        "pesan": pesan,
        "waktu": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "domain": web_access.domain_dari_url(url),
        "jenis": web_access.jenis_sumber(url),
        "prioritas": web_access.prioritas_sumber(url),
        "tanggal": "",
        "tanggal_sumber": "",
        "hash_konten": web_access.hash_konten(teks),
        "content_type": "text/html",
        "url_akhir": url,
        "tidak_tepercaya": True,
        "instruksi_mencurigakan": [],
    }


def ambil_halaman(url):
    tampil = url if isinstance(url, str) else str(url)
    if not isinstance(url, str) or not url.strip() or len(url.strip()) > MAX_URL:
        return _hasil(
            STATUS_VALIDASI_GAGAL, False, tampil,
            pesan="URL kosong atau terlalu panjang."
        )

    alamat = web_access.validasi_url_publik(url)
    if not alamat:
        return _hasil(
            STATUS_VALIDASI_GAGAL, False, tampil,
            pesan=(
                "Hanya URL HTTPS publik yang aman (tanpa userinfo/port khusus, "
                "bukan alamat IP privat) yang diizinkan."
            ),
        )

    try:
        _cek_robots(alamat)
        raw = _http_get(alamat)
        informasi = getattr(_TERAKHIR, "hasil", None)
        _TERAKHIR.hasil = None

        parser = _EkstraktorHTML()
        parser.feed(raw.decode("utf-8", "replace"))
        parser.close()

        title = _batasi(_rapikan(parser.title_parts), BATAS_JUDUL)
        main = _rapikan(parser.main_parts)
        fallback = _rapikan(parser.all_parts)

        pakai_main = bool(
            main and (not fallback or len(main) * 2 >= len(fallback))
        )
        chosen = main if pakai_main else fallback
        bagian = parser.main_bagian if pakai_main else parser.all_bagian
        if not bagian and chosen:
            # Cadangan untuk HTML lama/tidak lazim: satu bagian utuh agar
            # pemilihan teks tetap dapat memakai teks yang sudah diekstrak.
            bagian = [{"judul": "", "teks": chosen}]
        text = _batasi(chosen, BATAS_TEKS)

        # Metadata berasal dari halaman/header; tidak pernah dikarang.
        meta = web_access.metadata_html(raw) if raw else {}
        tanggal = (meta.get("tanggal") if isinstance(meta, dict) else "") or ""
        tanggal_sumber = "halaman"
        if not tanggal and informasi is not None:
            tanggal = getattr(informasi, "tanggal", "") or ""
            tanggal_sumber = "header" if tanggal else ""
        judul_meta = meta.get("judul") if isinstance(meta, dict) else ""
        if not title and isinstance(judul_meta, str):
            title = _batasi(judul_meta, BATAS_JUDUL)

        host = web_access.domain_dari_url(alamat)

        if not text:
            hasil = _hasil(
                STATUS_KONTEN_KOSONG, False,
                getattr(informasi, "url_akhir", alamat) or alamat, title,
                pesan="Halaman diambil tetapi teks tidak berhasil diekstrak."
            )
            hasil["tanggal"] = tanggal
            hasil["tanggal_sumber"] = tanggal_sumber
            hasil["panjang_mentah"] = len(raw) if raw else 0
            return hasil

        hasil = _hasil(
            STATUS_BERHASIL, True,
            getattr(informasi, "url_akhir", alamat) or alamat, title, text,
            "Berhasil mengambil halaman publik %s." % host
        )
        hasil["teks_lengkap"] = chosen
        hasil["bagian"] = bagian
        hasil["jumlah_bagian"] = len(bagian)
        hasil["tabel"] = [
            dict(item, url=hasil["url"], judul_halaman=title)
            for item in parser.tabel_info
        ]
        hasil["panjang_mentah"] = len(raw) if raw else 0
        hasil["url_diminta"] = alamat
        hasil["tanggal"] = tanggal
        hasil["tanggal_sumber"] = tanggal_sumber
        hasil["tanggal_pembaruan"] = (
            meta.get("diperbarui", "") if isinstance(meta, dict) else ""
        )
        hasil["deskripsi"] = meta.get("deskripsi", "") if isinstance(meta, dict) else ""
        hasil["situs"] = meta.get("situs", "") if isinstance(meta, dict) else ""
        if informasi is not None:
            hasil["content_type"] = getattr(informasi, "content_type", "") or "text/html"
            hasil["hash_konten"] = getattr(informasi, "hash_konten", "") or hasil["hash_konten"]
            hasil["http"] = getattr(informasi, "http", 0)
            hasil["redirect"] = getattr(informasi, "redirect", 0)
        hasil["instruksi_mencurigakan"] = web_access.deteksi_instruksi(text)
        return hasil

    except _DiblokirRobots as e:
        return _hasil(STATUS_DIBLOKIR_ROBOTS, False, alamat, pesan=str(e))
    except _SitusTidakTersedia as e:
        return _hasil(STATUS_SITUS_TIDAK_TERSEDIA, False, alamat, pesan=str(e))
    except Exception:
        LOGGER.exception("Kesalahan tak terduga di ambil_halaman")
        return _hasil(
            STATUS_SITUS_TIDAK_TERSEDIA, False, alamat,
            pesan="Terjadi kesalahan saat mengambil halaman."
        )
