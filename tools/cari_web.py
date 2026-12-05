"""Pencarian web multi-sumber untuk Open Web Research UIR.

Desain penting
--------------
* Hasil pencarian hanyalah KANDIDAT. Judul/cuplikan belum merupakan bukti isi.
  Fakta baru boleh dikutip setelah halaman benar-benar dibaca lewat
  ``ambil_halaman`` atau ``baca_cache``.
* Topik UIR selalu diprioritaskan: bila pertanyaan menyebut UIR, ``cari_uir``
  dijalankan lebih dahulu dan hasilnya ditempatkan paling atas.
* Penyedia bersifat pluggable. Yang aktif tanpa kredensial adalah penyedia
  akademik/repositori/lembaga resmi yang sudah diperiksa ``robots.txt``-nya.
* Pencarian web umum memerlukan kredensial (Brave Search API) atau instance
  SearXNG yang dikonfigurasi lewat environment. Bila tidak tersedia, tool
  melaporkan keterbatasan dan TIDAK berpura-pura mencari seluruh internet.

Tidak ada scraping mesin pencari yang dilarang robots.txt, tidak ada login,
tidak ada CAPTCHA, dan tidak ada URL yang dibentuk dari masukan pengguna selain
query yang di-encode.
"""

import html
import logging
import os
import urllib.parse
from datetime import datetime, timezone

from tools import web_access
from tools.cari_uir import cari_uir

LOGGER = logging.getLogger(__name__)

MAX_HASIL = 15
MAX_HASIL_PER_PROVIDER = 5
MAX_CUPLIKAN = 300
PROVIDER_TIMEOUT = 15.0

BRAVE_API_KEY = os.environ.get("BRAVE_SEARCH_API_KEY", "").strip()
SEARXNG_URL = os.environ.get("SEARXNG_URL", "").strip().rstrip("/")
SEARXNG_TOKEN = os.environ.get("SEARXNG_TOKEN", "").strip()

_KATA_UIR = (
    "uir", "universitas islam riau", "uir.ac.id", "purse.uir.ac.id",
    "kampus uir", "mahasiswa uir", "fakultas uir",
)

_KATA_AKADEMIK = (
    "jurnal", "penelitian", "paper", "publikasi", "skripsi", "tesis",
    "disertasi", "ilmiah", "doi", "sitasi", "riset", "akademik",
)
_KATA_TEKNOLOGI = (
    "kode", "github", "repository", "repositori", "pemrograman", "python",
    "javascript", "framework", "library", "aplikasi", "software", "llm",
    "artificial intelligence", "kecerdasan buatan",
)
_KATA_RESMI = (
    "akreditasi", "ban-pt", "banpt", "pemerintah", "kementerian", "pddikti",
    "regulasi", "undang-undang", "peraturan", "resmi", "dikti",
)


class ProviderTidakTersedia(Exception):
    """Penyedia tidak tersedia, gagal, atau tidak diaktifkan."""


def _waktu():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _teks(nilai):
    if not isinstance(nilai, str):
        return ""
    return html.unescape(nilai).strip()


def _daftar(nilai):
    if isinstance(nilai, list):
        return [_teks(x) for x in nilai if _teks(x)]
    if isinstance(nilai, str) and nilai.strip():
        return [_teks(nilai)]
    return []


def _kandidat(judul, url, cuplikan="", sumber="", jenis="", tanggal="", prioritas=None):
    alamat = web_access.validasi_url_publik(url)
    if not alamat:
        return None
    if prioritas is None:
        prioritas = web_access.prioritas_sumber(alamat)
    return {
        "judul": _teks(judul)[:300] or alamat,
        "url": alamat,
        "cuplikan": web_access.rapikan_cuplikan(_teks(cuplikan), MAX_CUPLIKAN),
        "sumber": _teks(sumber),
        "jenis": _teks(jenis) or web_access.jenis_sumber(alamat),
        "prioritas": int(prioritas),
        "label": web_access.label_sumber(alamat),
        "tanggal": _teks(tanggal),
        "status": "kandidat",
    }


def _unik(kandidat):
    hasil = []
    dilihat = set()
    for item in kandidat:
        if not item or item["url"] in dilihat:
            continue
        dilihat.add(item["url"])
        hasil.append(item)
    return hasil


# ---------------------------------------------------------------------------
# Penyedia tanpa kredensial (sudah diperiksa robots.txt)
# ---------------------------------------------------------------------------

def _cari_crossref(kueri, batas):
    alamat = "https://api.crossref.org/works?" + urllib.parse.urlencode({
        "query": kueri,
        "rows": max(1, min(batas, MAX_HASIL_PER_PROVIDER)),
        "select": "DOI,title,URL,issued,container-title,author,abstract",
        "mailto": "chatbot-uir@example.invalid",
    })
    data, hasil = web_access.ambil_json(alamat, timeout=PROVIDER_TIMEOUT)
    if not hasil.ok or not isinstance(data, dict):
        raise ProviderTidakTersedia("Crossref tidak dapat dibaca.")
    keluaran = []
    for item in (data.get("message") or {}).get("items") or []:
        if not isinstance(item, dict):
            continue
        doi = _teks(item.get("DOI"))
        url = "https://doi.org/" + doi if doi else _teks(item.get("URL"))
        judul = (_daftar(item.get("title")) or [doi or "Publikasi Crossref"])[0]
        wadah = (_daftar(item.get("container-title")) or [""])[0]
        tanggal = ""
        terbit = item.get("issued") or {}
        bagian = terbit.get("date-parts") if isinstance(terbit, dict) else None
        if isinstance(bagian, list) and bagian and isinstance(bagian[0], list) and bagian[0]:
            tanggal = "-".join(str(x) for x in bagian[0] if x)
        kandidat = _kandidat(
            judul, url,
            cuplikan=item.get("abstract") or wadah,
            sumber="Crossref", jenis="jurnal", tanggal=tanggal,
        )
        if kandidat:
            keluaran.append(kandidat)
    return keluaran


def _cari_openalex(kueri, batas):
    alamat = "https://api.openalex.org/works?" + urllib.parse.urlencode({
        "search": kueri,
        "per-page": max(1, min(batas, MAX_HASIL_PER_PROVIDER)),
        "select": "display_name,doi,publication_year,primary_location,abstract_inverted_index",
    })
    data, hasil = web_access.ambil_json(alamat, timeout=PROVIDER_TIMEOUT)
    if not hasil.ok or not isinstance(data, dict):
        raise ProviderTidakTersedia("OpenAlex tidak dapat dibaca.")
    keluaran = []
    for item in data.get("results") or []:
        if not isinstance(item, dict):
            continue
        lokasi = item.get("primary_location") if isinstance(item.get("primary_location"), dict) else {}
        url = _teks(item.get("doi")) or _teks(lokasi.get("landing_page_url"))
        if not url:
            continue
        abstrak = ""
        invers = item.get("abstract_inverted_index")
        if isinstance(invers, dict):
            kata = []
            for teks, posisi in invers.items():
                if isinstance(posisi, list):
                    for p in posisi[:2]:
                        if isinstance(p, int):
                            kata.append((p, teks))
            abstrak = " ".join(t for _, t in sorted(kata)[:60])
        kandidat = _kandidat(
            item.get("display_name") or "Publikasi OpenAlex",
            url, cuplikan=abstrak, sumber="OpenAlex", jenis="jurnal",
            tanggal=str(item.get("publication_year") or ""),
        )
        if kandidat:
            keluaran.append(kandidat)
    return keluaran


def _cari_semanticscholar(kueri, batas):
    alamat = "https://api.semanticscholar.org/graph/v1/paper/search?" + urllib.parse.urlencode({
        "query": kueri,
        "limit": max(1, min(batas, MAX_HASIL_PER_PROVIDER)),
        "fields": "title,url,abstract,year,venue,externalIds",
    })
    data, hasil = web_access.ambil_json(alamat, timeout=PROVIDER_TIMEOUT)
    if not hasil.ok or not isinstance(data, dict):
        raise ProviderTidakTersedia("Semantic Scholar tidak dapat dibaca.")
    keluaran = []
    for item in data.get("data") or []:
        if not isinstance(item, dict):
            continue
        url = _teks(item.get("url"))
        if not url:
            doi = (item.get("externalIds") or {}).get("DOI") if isinstance(item.get("externalIds"), dict) else ""
            if doi:
                url = "https://doi.org/" + _teks(doi)
        if not url:
            continue
        kandidat = _kandidat(
            item.get("title") or "Publikasi Semantic Scholar",
            url, cuplikan=item.get("abstract") or item.get("venue") or "",
            sumber="Semantic Scholar", jenis="jurnal",
            tanggal=str(item.get("year") or ""),
        )
        if kandidat:
            keluaran.append(kandidat)
    return keluaran


def _cari_datacite(kueri, batas):
    alamat = "https://api.datacite.org/dois?" + urllib.parse.urlencode({
        "query": kueri,
        "page[size]": max(1, min(batas, MAX_HASIL_PER_PROVIDER)),
    })
    data, hasil = web_access.ambil_json(alamat, timeout=PROVIDER_TIMEOUT)
    if not hasil.ok or not isinstance(data, dict):
        raise ProviderTidakTersedia("DataCite tidak dapat dibaca.")
    keluaran = []
    for item in data.get("data") or []:
        if not isinstance(item, dict):
            continue
        atribut = item.get("attributes") if isinstance(item.get("attributes"), dict) else {}
        judul = ""
        for t in atribut.get("titles") or []:
            if isinstance(t, dict) and _teks(t.get("title")):
                judul = _teks(t.get("title"))
                break
        url = _teks(atribut.get("url"))
        if not url:
            doi = _teks(atribut.get("doi"))
            if doi:
                url = "https://doi.org/" + doi
        if not url:
            continue
        kandidat = _kandidat(
            judul or atribut.get("publisher") or "Data DataCite",
            url, cuplikan=atribut.get("publisher") or "",
            sumber="DataCite", jenis="jurnal",
            tanggal=str(atribut.get("published") or atribut.get("publicationYear") or ""),
        )
        if kandidat:
            keluaran.append(kandidat)
    return keluaran


def _cari_github(kueri, batas):
    alamat = "https://api.github.com/search/repositories?" + urllib.parse.urlencode({
        "q": kueri,
        "per_page": max(1, min(batas, MAX_HASIL_PER_PROVIDER)),
        "sort": "relevance",
    })
    data, hasil = web_access.ambil_json(alamat, timeout=PROVIDER_TIMEOUT)
    if not hasil.ok or not isinstance(data, dict):
        raise ProviderTidakTersedia("GitHub tidak dapat dibaca.")
    keluaran = []
    for item in data.get("items") or []:
        if not isinstance(item, dict):
            continue
        kandidat = _kandidat(
            item.get("full_name") or "Repositori GitHub",
            item.get("html_url") or "",
            cuplikan=item.get("description") or "",
            sumber="GitHub", jenis="repositori",
            tanggal=str(item.get("updated_at") or ""),
        )
        if kandidat:
            kandidat["bintang"] = int(item.get("stargazers_count") or 0)
            keluaran.append(kandidat)
    return keluaran


def _cari_banpt(kueri, batas):
    alamat = "https://banpt.or.id/wp-json/wp/v2/search?" + urllib.parse.urlencode({
        "search": kueri,
        "per_page": max(1, min(batas, MAX_HASIL_PER_PROVIDER)),
    })
    data, hasil = web_access.ambil_json(alamat, timeout=PROVIDER_TIMEOUT)
    if not hasil.ok or not isinstance(data, list):
        raise ProviderTidakTersedia("BAN-PT tidak dapat dibaca.")
    keluaran = []
    for item in data:
        if not isinstance(item, dict):
            continue
        kandidat = _kandidat(
            item.get("title") or "Dokumen BAN-PT",
            item.get("url") or "",
            cuplikan=item.get("subtype") or "",
            sumber="BAN-PT", jenis="pemerintah",
        )
        if kandidat:
            keluaran.append(kandidat)
    return keluaran


# ---------------------------------------------------------------------------
# Penyedia opsional (memerlukan konfigurasi)
# ---------------------------------------------------------------------------

def _cari_brave(kueri, batas):
    if not BRAVE_API_KEY:
        raise ProviderTidakTersedia("BRAVE_SEARCH_API_KEY belum diatur.")
    alamat = "https://api.search.brave.com/res/v1/web/search?" + urllib.parse.urlencode({
        "q": kueri,
        "count": max(1, min(batas, MAX_HASIL_PER_PROVIDER)),
        "safesearch": "moderate",
    })
    # Header kredensial dikirim lewat pengambil aman dan tidak pernah dicatat.
    data, hasil = web_access.ambil_json(
        alamat,
        timeout=PROVIDER_TIMEOUT,
        header_tambahan={"X-Subscription-Token": BRAVE_API_KEY},
    )
    if not hasil.ok or not isinstance(data, dict):
        raise ProviderTidakTersedia("Brave Search tidak dapat dibaca.")
    keluaran = []
    for item in ((data.get("web") or {}).get("results") or []) if isinstance(data, dict) else []:
        if not isinstance(item, dict):
            continue
        kandidat = _kandidat(
            item.get("title") or "Hasil pencarian",
            item.get("url") or "",
            cuplikan=item.get("description") or "",
            sumber="Brave Search", jenis="umum",
            tanggal=str(item.get("age") or item.get("page_age") or ""),
        )
        if kandidat:
            keluaran.append(kandidat)
    return keluaran


def _cari_searxng(kueri, batas):
    if not SEARXNG_URL:
        raise ProviderTidakTersedia("SEARXNG_URL belum diatur.")
    alamat = SEARXNG_URL + "/search?" + urllib.parse.urlencode({
        "q": kueri,
        "format": "json",
        "language": "id-ID",
    })
    if not web_access.validasi_url_publik(alamat):
        raise ProviderTidakTersedia("SEARXNG_URL bukan URL HTTPS publik yang aman.")
    data, hasil = web_access.ambil_json(
        alamat,
        timeout=PROVIDER_TIMEOUT,
        header_tambahan=(
            {"Authorization": "Bearer " + SEARXNG_TOKEN} if SEARXNG_TOKEN else None
        ),
    )
    if not hasil.ok or not isinstance(data, dict):
        raise ProviderTidakTersedia("SearXNG tidak dapat dibaca.")
    keluaran = []
    for item in data.get("results") or []:
        if not isinstance(item, dict):
            continue
        kandidat = _kandidat(
            item.get("title") or "Hasil pencarian",
            item.get("url") or "",
            cuplikan=item.get("content") or "",
            sumber="SearXNG", jenis="umum",
            tanggal=str(item.get("publishedDate") or ""),
        )
        if kandidat:
            keluaran.append(kandidat)
    return keluaran


# ---------------------------------------------------------------------------
# Pemilihan penyedia
# ---------------------------------------------------------------------------

def _topik_uir(kueri):
    teks = " " + kueri.lower() + " "
    return any(kata in teks for kata in _KATA_UIR)


def _kategori_otomatis(kueri):
    teks = kueri.lower()
    if any(kata in teks for kata in _KATA_AKADEMIK):
        return "akademik"
    if any(kata in teks for kata in _KATA_TEKNOLOGI):
        return "teknologi"
    if any(kata in teks for kata in _KATA_RESMI):
        return "resmi"
    return "umum"


def _penyedia_untuk(kategori):
    if kategori == "akademik":
        return ["crossref", "openalex", "semanticscholar", "datacite"]
    if kategori == "teknologi":
        return ["github", "openalex"]
    if kategori == "resmi":
        return ["banpt", "openalex"]
    # Umum: hanya penyedia umum bila dikonfigurasi; tanpa itu jangan mengklaim
    # pencarian internet umum.
    return ["brave", "searxng"]


_PENYEDIA = {
    "crossref": _cari_crossref,
    "openalex": _cari_openalex,
    "semanticscholar": _cari_semanticscholar,
    "datacite": _cari_datacite,
    "github": _cari_github,
    "banpt": _cari_banpt,
    "brave": _cari_brave,
    "searxng": _cari_searxng,
}


def provider_tersedia():
    """Daftar penyedia yang aktif pada konfigurasi saat ini (tanpa jaringan)."""
    aktif = ["crossref", "openalex", "semanticscholar", "datacite", "github", "banpt"]
    if BRAVE_API_KEY:
        aktif.append("brave")
    if SEARXNG_URL:
        aktif.append("searxng")
    return aktif


def cari_web(kueri, kategori="otomatis", batas=8):
    """Cari kandidat sumber publik lintas penyedia.

    Returns
    -------
    dict
        ``ok``, ``status``, ``query``, ``kategori``, ``count``, ``results``,
        ``provider_dipakai``, ``provider_gagal``, ``catatan``, ``waktu``.
        Semua ``results`` berstatus kandidat dan belum menjadi bukti.
    """
    if not isinstance(kueri, str):
        return {
            "ok": False, "status": web_access.STATUS_VALIDASI_GAGAL,
            "query": "", "count": 0, "results": [], "catatan": "Query harus teks.",
            "waktu": _waktu(),
        }
    kueri = kueri.strip()
    if not kueri or len(kueri) > web_access.MAX_QUERY:
        return {
            "ok": False, "status": web_access.STATUS_VALIDASI_GAGAL,
            "query": kueri[:web_access.MAX_QUERY], "count": 0, "results": [],
            "catatan": "Query kosong atau melebihi %d karakter." % web_access.MAX_QUERY,
            "waktu": _waktu(),
        }

    try:
        batas = max(1, min(int(batas), MAX_HASIL))
    except (TypeError, ValueError):
        batas = 8

    kategori = str(kategori or "otomatis").lower()
    if kategori not in ("otomatis", "umum", "akademik", "teknologi", "resmi"):
        kategori = "otomatis"
    if kategori == "otomatis":
        kategori = _kategori_otomatis(kueri)

    hasil_semua = []
    dipakai = []
    gagal = []
    catatan = []

    # 1. Prioritas tertinggi: UIR dan seluruh subdomainnya.
    topik_uir = _topik_uir(kueri)
    if topik_uir:
        try:
            uir = cari_uir(kueri)
            for item in (uir.get("results") if isinstance(uir, dict) else []) or []:
                if not isinstance(item, dict):
                    continue
                kandidat = _kandidat(
                    item.get("judul") or "Halaman UIR",
                    item.get("url") or "",
                    cuplikan=item.get("cuplikan") or "",
                    sumber="cari_uir", jenis=item.get("jenis") or "uir",
                    tanggal=item.get("tanggal") or "", prioritas=0,
                )
                if kandidat:
                    hasil_semua.append(kandidat)
            if hasil_semua:
                dipakai.append("cari_uir")
            else:
                gagal.append("cari_uir")
        except Exception:
            LOGGER.warning("Pencarian prioritas UIR gagal", exc_info=True)
            gagal.append("cari_uir")

    # 2. Penyedia umum/akademik sesuai kategori.
    for nama in _penyedia_untuk(kategori):
        fungsi = _PENYEDIA.get(nama)
        if fungsi is None:
            continue
        try:
            hasil = fungsi(kueri, batas)
            if hasil:
                hasil_semua.extend(hasil)
                dipakai.append(nama)
            else:
                gagal.append(nama)
        except ProviderTidakTersedia as exc:
            LOGGER.info("Penyedia %s tidak tersedia: %s", nama, exc)
            gagal.append(nama)
        except Exception:
            LOGGER.warning("Penyedia %s gagal", nama, exc_info=True)
            gagal.append(nama)

    unik = _unik(hasil_semua)
    unik.sort(key=lambda x: (x.get("prioritas", 9), x.get("judul", "").lower()))
    unik = unik[:batas]

    if not dipakai and not topik_uir:
        status = "provider_tidak_tersedia"
        ok = False
        catatan.append(
            "Tidak ada penyedia pencarian web umum tanpa kredensial yang aktif. "
            "Atur BRAVE_SEARCH_API_KEY atau SEARXNG_URL untuk pencarian umum; "
            "tanpa itu hanya pencarian UIR dan sumber akademik/lembaga yang tersedia."
        )
    elif not unik:
        status = "tidak_ada_hasil"
        ok = False
        catatan.append("Penyedia aktif tidak mengembalikan kandidat yang valid.")
    else:
        status = "sukses"
        ok = True

    if topik_uir and any(x["prioritas"] == 0 for x in unik):
        catatan.append("Hasil domain UIR ditempatkan paling atas.")
    catatan.append(
        "Hasil pencarian adalah kandidat, bukan bukti. Baca halaman sebelum mengutip fakta."
    )
    if not any(x for x in _penyedia_untuk(kategori) if x in ("brave", "searxng")) \
            and kategori == "umum" and not topik_uir:
        catatan.append(
            "Pencarian umum lintas internet tidak aktif; gunakan kategori akademik, "
            "teknologi, atau resmi bila sesuai."
        )

    return {
        "ok": ok,
        "status": status,
        "query": kueri,
        "kategori": kategori,
        "count": len(unik),
        "results": unik,
        "provider_dipakai": dipakai,
        "provider_gagal": gagal,
        "provider_tersedia": provider_tersedia(),
        "catatan": " ".join(catatan),
        "waktu": _waktu(),
    }
