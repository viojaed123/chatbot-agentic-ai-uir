"""Akses web publik yang aman untuk seluruh tool riset UIR.

Modul ini adalah satu-satunya tempat yang boleh melakukan permintaan HTTP ke
internet untuk fitur Open Web Research. Semua tool lain (``ambil_halaman``,
``baca_cache``, ``cari_web``, ``verifikasi_sumber``) memakai validator dan
pengambil di sini agar aturan keamanannya konsisten.

Prinsip keamanan
----------------
1. Hanya HTTPS, tanpa username/password, tanpa port selain 443.
2. Hostname harus berupa nama domain biasa; alamat IP literal ditolak kecuali
   lolos pemeriksaan IP publik.
3. Domain ``uir.ac.id`` dan seluruh ``*.uir.ac.id`` selalu diizinkan dan
   diberi prioritas. Domain lain diizinkan hanya bila lolos pemeriksaan DNS.
4. Semua alamat IP hasil DNS harus publik. Koneksi dilakukan ke IP yang sudah
   diverifikasi (DNS pinning), sehingga DNS rebinding tidak dapat mengalihkan
   permintaan ke jaringan privat setelah validasi.
5. Setiap redirect divalidasi ulang, termasuk skema, host, port, dan IP.
6. ``robots.txt`` dihormati per host. Bila tidak dapat dipastikan, akses
   ditolak (fail closed), bukan dibiarkan.
7. Ukuran respons, tipe konten, dan waktu tunggu dibatasi.

Modul ini tidak mengeksekusi JavaScript, tidak mengirim cookie, tidak memakai
autentikasi, dan tidak menyimpan kredensial apa pun.
"""

import hashlib
import http.client
import ipaddress
import logging
import re
import socket
import ssl
import threading
import time
import urllib.parse
import urllib.request
import urllib.robotparser
from dataclasses import dataclass, field
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser

LOGGER = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Konstanta
# ---------------------------------------------------------------------------

HOST_UIR = "uir.ac.id"
USER_AGENT = "CAPSTONE-UIR-Chatbot/0.1 (+https://uir.ac.id/)"
REQUEST_TIMEOUT = 10.0
MAX_REDIRECT = 5
MAX_BYTES = 2_000_000
MAX_URL = 2000
MAX_QUERY = 200

TTL_ROBOTS_DETIK = 3600

TIPE_DIIZINKAN = frozenset({
    "text/html",
    "application/xhtml+xml",
    "text/plain",
    "application/json",
    "application/ld+json",
    "application/xml",
    "text/xml",
    "application/rss+xml",
    "application/atom+xml",
    "application/rdf+xml",
})

STATUS_BERHASIL = "berhasil"
STATUS_VALIDASI_GAGAL = "validasi_gagal"
STATUS_DNS_TIDAK_AMAN = "dns_tidak_aman"
STATUS_DIBLOKIR_ROBOTS = "diblokir_robots"
STATUS_ROBOTS_TIDAK_TERSEDIA = "robots_tidak_tersedia"
STATUS_HTTP_GAGAL = "http_gagal"
STATUS_TERLALU_BESAR = "terlalu_besar"
STATUS_TIPE_TIDAK_DIDUKUNG = "tipe_tidak_didukung"
STATUS_REDIRECT_BERLEBIHAN = "redirect_berlebihan"
STATUS_JARINGAN_GAGAL = "jaringan_gagal"

# Pola instruksi mencurigakan di dalam halaman. Ini hanya untuk PENANDA, bukan
# untuk menjalankan atau mempercayai isi halaman. Teks asli tidak diubah.
_POLA_INJEKSI = (
    ("abaikan_instruksi", re.compile(
        r"(abaikan|ignore|lupakan|forget)\s+(semua\s+)?(instruksi|instruction|perintah)",
        re.I,
    )),
    ("bocorkan_prompt", re.compile(
        r"(system\s*prompt|prompt\s*sistem|instruksi\s*sistem|developer\s*message)", re.I
    )),
    ("minta_kredensial", re.compile(
        r"(api[\s_-]*key|kunci\s*api|secret|password|kata\s*sandi|\.env|token)", re.I
    )),
    ("jailbreak", re.compile(r"(jailbreak|developer\s*mode|mode\s*pengembang|DAN\s*mode)", re.I)),
    ("sembunyikan_instruksi", re.compile(
        r"(jangan\s+(beri\s*tahu|katakan|ungkapkan)|do\s+not\s+(tell|reveal))", re.I
    )),
)

_KUNCI_ROBOTS = threading.Lock()
_ROBOTS_CACHE = {}


# ---------------------------------------------------------------------------
# Hasil dan galat
# ---------------------------------------------------------------------------

@dataclass
class HasilAmbil:
    """Hasil satu permintaan web yang sudah divalidasi."""

    ok: bool
    status: str
    url: str = ""
    url_akhir: str = ""
    http: int = 0
    isi: bytes = b""
    content_type: str = ""
    tanggal: str = ""
    hash_konten: str = ""
    alasan: str = ""
    header: dict = field(default_factory=dict)
    redirect: int = 0

    def ringkas(self):
        return {
            "ok": self.ok,
            "status": self.status,
            "url": self.url,
            "url_akhir": self.url_akhir,
            "http": self.http,
            "content_type": self.content_type,
            "tanggal": self.tanggal,
            "hash_konten": self.hash_konten,
            "panjang_byte": len(self.isi),
            "alasan": self.alasan,
        }


class AksesWebDitolak(Exception):
    """Permintaan web ditolak sebelum atau selama pengambilan."""

    def __init__(self, pesan, status=STATUS_VALIDASI_GAGAL):
        super().__init__(pesan)
        self.status = status


# ---------------------------------------------------------------------------
# Validasi URL dan domain
# ---------------------------------------------------------------------------

def host_uir(hostname):
    """True untuk ``uir.ac.id`` dan seluruh subdomain resminya.

    Pemeriksaan memakai batas label domain, sehingga
    ``uir.ac.id.example.com`` dan ``eviluir.ac.id`` BUKAN domain UIR.
    """
    if not isinstance(hostname, str):
        return False
    host = hostname.strip().lower().rstrip(".")
    return host == HOST_UIR or host.endswith("." + HOST_UIR)


def _host_sintaks_valid(host):
    if not host or len(host) > 253 or "." not in host:
        return False
    if host.startswith("-") or host.endswith("-"):
        return False
    for label in host.split("."):
        if not label or len(label) > 63:
            return False
        if label.startswith("-") or label.endswith("-"):
            return False
        if not re.fullmatch(r"[a-z0-9-]+", label):
            return False
    return True


def validasi_url_publik(url, hanya_uir=False):
    """Kembalikan URL kanonis yang aman, atau ``None``.

    Fungsi ini hanya memeriksa bentuk URL; pemeriksaan DNS dilakukan saat
    pengambilan. ``hanya_uir=True`` dipakai bila pemanggil memang membatasi
    diri pada domain UIR.
    """
    if not isinstance(url, str):
        return None
    teks = url.strip()
    if not teks or len(teks) > MAX_URL:
        return None
    if any(c in teks for c in ("\x00", "\r", "\n", "\\")):
        return None

    try:
        parts = urllib.parse.urlsplit(teks)
    except ValueError:
        return None

    if parts.scheme.lower() != "https":
        return None
    if parts.username is not None or parts.password is not None:
        return None
    try:
        port = parts.port
    except ValueError:
        # Port tidak valid (mis. ":abc" atau di luar 0..65535).
        return None
    if port not in (None, 443):
        return None

    host = parts.hostname
    if not isinstance(host, str):
        return None
    host = host.lower()

    # IP literal hanya boleh bila IP publik yang valid.
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        ip = None
    if ip is not None:
        if not ip_aman(ip):
            return None
        if hanya_uir:
            return None
    else:
        if not _host_sintaks_valid(host):
            return None
        if host.endswith(".") or ".." in host:
            return None
        # TLD khusus yang tidak pernah menjadi tujuan publik: metadata cloud
        # (``.internal``), mDNS (``.local``), dan nama host lokal. Ditolak lebih
        # awal agar keamanan tidak bergantung pada satu lapisan resolusi DNS.
        tld = host.rsplit(".", 1)[-1]
        if tld in {"internal", "local", "localhost", "lan", "home", "test", "invalid"}:
            return None
        # Tolak host lookalike yang menyamarkan domain UIR, mis.
        # ``uir.ac.id.evil.example`` atau ``eviluir.ac.id``. Domain UIR yang
        # sah tetap lolos lewat batas label pada ``host_uir``.
        if "uir.ac.id" in host and not host_uir(host):
            return None
        if hanya_uir and not host_uir(host):
            return None

    jalur = parts.path or "/"
    if not jalur.startswith("/"):
        return None

    return urllib.parse.urlunsplit((
        "https",
        host,
        jalur,
        parts.query,
        "",
    ))


def ip_aman(ip):
    """True hanya untuk alamat IP publik yang tidak dapat menjangkau jaringan lokal."""
    if isinstance(ip, str):
        try:
            ip = ipaddress.ip_address(ip)
        except ValueError:
            return False
    if not isinstance(ip, (ipaddress.IPv4Address, ipaddress.IPv6Address)):
        return False
    if (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    ):
        return False
    # Cakupan khusus: dokumentasi, benchmark, CGNAT, dan metadata cloud.
    if ip.version == 4:
        if ip in ipaddress.ip_network("100.64.0.0/10"):
            return False
        if ip in ipaddress.ip_network("192.0.2.0/24"):
            return False
        if ip in ipaddress.ip_network("198.51.100.0/24"):
            return False
        if ip in ipaddress.ip_network("203.0.113.0/24"):
            return False
        if ip in ipaddress.ip_network("169.254.169.254/32"):
            return False
    return bool(getattr(ip, "is_global", False))


def resolve_aman(hostname, port=443):
    """Resolve hostname dan pastikan SEMUA alamat IP publik.

    Mengembalikan daftar IP unik. Melempar :class:`AksesWebDitolak` bila DNS
    gagal atau ada satu saja alamat yang menunjuk ke jaringan privat.
    """
    if not isinstance(hostname, str) or not hostname:
        raise AksesWebDitolak("Hostname kosong.", STATUS_VALIDASI_GAGAL)
    try:
        info = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
    except (socket.gaierror, OSError) as exc:
        raise AksesWebDitolak(
            "DNS tidak dapat menyelesaikan %s." % hostname, STATUS_DNS_TIDAK_AMAN
        ) from exc

    ip_unik = []
    for keluarga, _, _, _, alamat in info:
        if keluarga not in (socket.AF_INET, socket.AF_INET6):
            continue
        ip = alamat[0]
        try:
            objek = ipaddress.ip_address(ip)
        except ValueError:
            raise AksesWebDitolak(
                "DNS mengembalikan alamat tidak valid.", STATUS_DNS_TIDAK_AMAN
            ) from None
        if not ip_aman(objek):
            raise AksesWebDitolak(
                "Domain menunjuk ke alamat privat/reserved (%s)." % ip,
                STATUS_DNS_TIDAK_AMAN,
            )
        if ip not in ip_unik:
            ip_unik.append(ip)

    if not ip_unik:
        raise AksesWebDitolak(
            "DNS tidak menghasilkan alamat IP publik.", STATUS_DNS_TIDAK_AMAN
        )
    return ip_unik


# ---------------------------------------------------------------------------
# Identitas sumber
# ---------------------------------------------------------------------------

_DOMAIN_RESMI = (
    "go.id", "kemdiktisaintek.go.id", "kemdikbud.go.id", "pddikti.kemdiktisaintek.go.id",
    "banpt.or.id", "bkn.go.id", "kemenag.go.id", "setneg.go.id", "indonesia.go.id",
)
_DOMAIN_AKADEMIK = ("ac.id", "edu", "ac.uk", "edu.au")
_DOMAIN_JURNAL = (
    "doi.org", "crossref.org", "openalex.org", "semanticscholar.org",
    "arxiv.org", "scopus.com", "sinta.kemdiktisaintek.go.id",
)
_DOMAIN_ENSIKLOPEDIA = ("wikipedia.org",)
_DOMAIN_REPOSITORI = ("github.com", "gitlab.com", "zenodo.org", "figshare.com")


def domain_dari_url(url):
    try:
        host = urllib.parse.urlsplit(url).hostname or ""
    except ValueError:
        return ""
    return host.lower()


def jenis_sumber(url):
    """Kategori kasar untuk penilaian kredibilitas, bukan jaminan kebenaran."""
    host = domain_dari_url(url)
    if not host:
        return "tidak_dikenal"
    if host_uir(host):
        return "uir"
    if any(host == d or host.endswith("." + d) for d in _DOMAIN_RESMI):
        return "pemerintah"
    if any(host == d or host.endswith("." + d) for d in _DOMAIN_JURNAL):
        return "jurnal"
    if any(host == d or host.endswith("." + d) for d in _DOMAIN_AKADEMIK):
        return "akademik"
    if any(host == d or host.endswith("." + d) for d in _DOMAIN_ENSIKLOPEDIA):
        return "ensiklopedia"
    if any(host == d or host.endswith("." + d) for d in _DOMAIN_REPOSITORI):
        return "repositori"
    return "umum"


def prioritas_sumber(url):
    """0 = UIR, 1 = resmi/lembaga, 2 = akademik/jurnal, 3 = umum."""
    jenis = jenis_sumber(url)
    return {
        "uir": 0,
        "pemerintah": 1,
        "jurnal": 2,
        "akademik": 2,
        "ensiklopedia": 3,
        "repositori": 3,
        "umum": 3,
        "tidak_dikenal": 4,
    }.get(jenis, 4)


def label_sumber(url):
    host = domain_dari_url(url)
    jenis = jenis_sumber(url)
    return {
        "uir": "Situs resmi UIR",
        "pemerintah": "Sumber resmi pemerintah/lembaga",
        "jurnal": "Sumber akademik/jurnal",
        "akademik": "Situs akademik",
        "ensiklopedia": "Ensiklopedia",
        "repositori": "Repositori kode/data",
        "umum": "Situs umum",
        "tidak_dikenal": "Sumber tidak dikenal",
    }.get(jenis, "Situs umum") + (" (%s)" % host if host else "")


# ---------------------------------------------------------------------------
# Metadata halaman
# ---------------------------------------------------------------------------

class _MetaHTML(HTMLParser):
    """Ambil metadata tanggal/judul tanpa mengeksekusi apa pun."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.meta = {}
        self.title = []
        self.canonical = ""
        self.waktu = []
        self.jsonld = []
        self._di_judul = False
        self._di_script = False
        self._buffer_script = []

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        data = {str(k).lower(): (v or "") for k, v in attrs}
        if tag == "title":
            self._di_judul = True
        elif tag == "meta":
            kunci = (data.get("property") or data.get("name") or "").lower()
            nilai = data.get("content") or ""
            if kunci and nilai and kunci not in self.meta:
                self.meta[kunci] = nilai.strip()
        elif tag == "link":
            if "canonical" in data.get("rel", "").lower() and data.get("href"):
                self.canonical = data["href"].strip()
        elif tag == "time":
            if data.get("datetime"):
                self.waktu.append(data["datetime"].strip())
        elif tag == "script":
            tipe = data.get("type", "").lower()
            self._di_script = "ld+json" in tipe
            self._buffer_script = []

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag == "title":
            self._di_judul = False
        elif tag == "script":
            if self._di_script and self._buffer_script:
                self.jsonld.append("".join(self._buffer_script))
            self._di_script = False
            self._buffer_script = []

    def handle_data(self, data):
        if self._di_judul:
            self.title.append(data)
        if self._di_script:
            self._buffer_script.append(data)


def metadata_html(isi):
    """Kembalikan metadata publik dari HTML: judul, tanggal, kanonis, deskripsi."""
    teks = isi.decode("utf-8", "replace") if isinstance(isi, (bytes, bytearray)) else str(isi or "")
    parser = _MetaHTML()
    try:
        parser.feed(teks)
        parser.close()
    except Exception:  # parser HTML tidak boleh menggagalkan pengambilan
        LOGGER.debug("Metadata HTML tidak dapat dibaca sepenuhnya")

    def pertama(*nilai):
        for item in nilai:
            if isinstance(item, str) and item.strip():
                return item.strip()
        return ""

    tanggal = pertama(
        parser.meta.get("article:published_time"),
        parser.meta.get("datepublished"),
        parser.meta.get("date"),
        parser.meta.get("pubdate"),
        parser.meta.get("dc.date"),
        parser.waktu[0] if parser.waktu else "",
    )
    if not tanggal:
        for blok in parser.jsonld:
            cocok = re.search(
                r'"datePublished"\s*:\s*"([^"]+)"', blok, re.I
            )
            if cocok:
                tanggal = cocok.group(1)
                break

    return {
        "judul": pertama(" ".join(parser.title), parser.meta.get("og:title")),
        "situs": pertama(parser.meta.get("og:site_name")),
        "deskripsi": pertama(
            parser.meta.get("description"), parser.meta.get("og:description")
        ),
        "tanggal": tanggal,
        "kanonis": parser.canonical,
        "diperbarui": pertama(
            parser.meta.get("article:modified_time"), parser.meta.get("last-modified")
        ),
    }


def tanggal_http(header):
    """Ambil tanggal pembaruan dari header HTTP bila ada.

    Hanya ``Last-Modified`` yang dipakai. Header ``Date`` adalah waktu respons
    server, bukan tanggal publikasi/pembaruan konten, sehingga tidak boleh
    dipakai untuk menyebut informasi sebagai "terbaru".
    """
    if not isinstance(header, dict):
        return ""
    nilai = header.get("last-modified") or header.get("Last-Modified")
    if not nilai:
        return ""
    try:
        waktu = parsedate_to_datetime(str(nilai))
        if waktu.tzinfo is None:
            waktu = waktu.replace(tzinfo=timezone.utc)
        return waktu.astimezone(timezone.utc).isoformat(timespec="seconds")
    except (TypeError, ValueError, OverflowError):
        return ""


def hash_konten(isi):
    if isinstance(isi, str):
        isi = isi.encode("utf-8", "replace")
    return hashlib.sha256(bytes(isi or b"")).hexdigest()


def deteksi_instruksi(teks):
    """Tandai pola prompt injection tanpa mengeksekusi atau menyalin teksnya."""
    if not isinstance(teks, str):
        return []
    return [nama for nama, pola in _POLA_INJEKSI if pola.search(teks)]


# ---------------------------------------------------------------------------
# robots.txt
# ---------------------------------------------------------------------------

def _url_robots(host):
    return "https://%s/robots.txt" % host


def _parse_robots(teks, url):
    parser = urllib.robotparser.RobotFileParser()
    parser.set_url(url)
    try:
        parser.parse(str(teks or "").splitlines())
    except Exception:
        return None
    return parser


def _ambil_robots(host):
    """Ambil robots.txt host; hasil di-cache. Melempar bila tidak pasti."""
    kunci = host.lower()
    sekarang = time.monotonic()
    with _KUNCI_ROBOTS:
        entri = _ROBOTS_CACHE.get(kunci)
        if entri and entri[0] > sekarang:
            return entri[1]

    url = _url_robots(host)
    try:
        hasil = _ambil_tanpa_robots(url)
    except AksesWebDitolak as exc:
        _simpan_robots(kunci, None)
        raise AksesWebDitolak(
            "robots.txt %s tidak dapat dipastikan: %s" % (host, exc),
            STATUS_ROBOTS_TIDAK_TERSEDIA,
        ) from exc

    if hasil.http in (401, 403):
        parser = urllib.robotparser.RobotFileParser()
        parser.set_url(url)
        parser.disallow_all = True
        _simpan_robots(kunci, parser)
        return parser
    if hasil.http == 404 or hasil.http == 410:
        parser = urllib.robotparser.RobotFileParser()
        parser.set_url(url)
        parser.allow_all = True
        _simpan_robots(kunci, parser)
        return parser
    if not hasil.ok:
        _simpan_robots(kunci, None)
        raise AksesWebDitolak(
            "robots.txt %s mengembalikan HTTP %s." % (host, hasil.http),
            STATUS_ROBOTS_TIDAK_TERSEDIA,
        )

    parser = _parse_robots(hasil.isi.decode("utf-8", "replace"), url)
    if parser is None:
        _simpan_robots(kunci, None)
        raise AksesWebDitolak(
            "robots.txt %s tidak dapat dibaca." % host, STATUS_ROBOTS_TIDAK_TERSEDIA
        )
    _simpan_robots(kunci, parser)
    return parser


def _simpan_robots(kunci, parser):
    with _KUNCI_ROBOTS:
        _ROBOTS_CACHE[kunci] = (time.monotonic() + TTL_ROBOTS_DETIK, parser)


def reset_robots_cache():
    """Kosongkan cache robots; dipakai pengujian dan refresh manual."""
    with _KUNCI_ROBOTS:
        _ROBOTS_CACHE.clear()


def cek_robots(url):
    """Pastikan robots.txt host mengizinkan URL. Fail closed."""
    alamat = validasi_url_publik(url)
    if not alamat:
        raise AksesWebDitolak("URL tidak valid untuk pemeriksaan robots.", STATUS_VALIDASI_GAGAL)
    host = domain_dari_url(alamat)
    parser = _ambil_robots(host)
    if parser is not None and not parser.can_fetch(USER_AGENT, alamat):
        raise AksesWebDitolak(
            "robots.txt %s melarang akses ke %s." % (host, alamat),
            STATUS_DIBLOKIR_ROBOTS,
        )
    if parser is None:
        raise AksesWebDitolak(
            "robots.txt %s tidak tersedia; akses ditolak demi keamanan." % host,
            STATUS_ROBOTS_TIDAK_TERSEDIA,
        )


# ---------------------------------------------------------------------------
# Koneksi HTTPS dengan DNS pinning
# ---------------------------------------------------------------------------

class _HTTPSPinned(http.client.HTTPSConnection):
    """HTTPS ke IP tervalidasi, tetapi SNI dan Host memakai nama domain asli."""

    def __init__(self, host, ip, port=443, timeout=REQUEST_TIMEOUT, context=None):
        super().__init__(host, port=port, timeout=timeout, context=context)
        self._ip = ip

    def connect(self):
        self.sock = socket.create_connection(
            (self._ip, self.port), self.timeout, self.source_address
        )
        if self._tunnel_host:
            self._tunnel()
        self.sock = self._context.wrap_socket(
            self.sock, server_hostname=self.host
        )


def _permintaan_http(url, ip, timeout=REQUEST_TIMEOUT, batas_byte=MAX_BYTES, header_tambahan=None):
    """Satu permintaan GET tanpa redirect. Mengembalikan (kode, header, isi)."""
    parts = urllib.parse.urlsplit(url)
    host = parts.hostname or ""
    port = parts.port or 443
    jalur = parts.path or "/"
    if parts.query:
        jalur += "?" + parts.query

    kepala = {
        "User-Agent": USER_AGENT,
        "Accept": "text/html, application/json, application/xml;q=0.9, */*;q=0.8",
        "Accept-Language": "id,en;q=0.7",
        "Connection": "close",
    }
    if isinstance(header_tambahan, dict):
        for kunci, nilai in header_tambahan.items():
            if isinstance(kunci, str) and isinstance(nilai, str):
                kepala[kunci] = nilai

    konteks = ssl.create_default_context()
    # ``http.client``/``urllib`` selalu mengiklankan HTTP/1.1 lewat ALPN pada
    # ClientHello. Bila kita membuat SSLContext sendiri tanpa ALPN, sebagian
    # WAF (mis. Cloudflare pada uir.ac.id) menganggapnya klien non-standar dan
    # mengirim "challenge". Tiru perilaku standar pustaka, tanpa menyamar
    # sebagai browser dan tanpa melewati mekanisme keamanan apa pun.
    konteks.set_alpn_protocols(["http/1.1"])
    if konteks.post_handshake_auth is not None:
        konteks.post_handshake_auth = True
    koneksi = _HTTPSPinned(host, ip, port=port, timeout=timeout, context=konteks)
    try:
        koneksi.request("GET", jalur, headers=kepala)
        respons = koneksi.getresponse()
        header = {k.lower(): v for k, v in respons.getheaders()}
        panjang = header.get("content-length")
        if panjang and str(panjang).isdigit() and int(panjang) > batas_byte:
            raise AksesWebDitolak(
                "Ukuran respons melebihi batas %d byte." % batas_byte,
                STATUS_TERLALU_BESAR,
            )
        potongan = []
        total = 0
        while True:
            bagian = respons.read(65536)
            if not bagian:
                break
            total += len(bagian)
            if total > batas_byte:
                raise AksesWebDitolak(
                    "Ukuran respons melebihi batas %d byte." % batas_byte,
                    STATUS_TERLALU_BESAR,
                )
            potongan.append(bagian)
        return respons.status, header, b"".join(potongan)
    finally:
        try:
            koneksi.close()
        except Exception:
            pass


def _tipe_konten(header):
    nilai = header.get("content-type", "") if isinstance(header, dict) else ""
    return str(nilai).split(";", 1)[0].strip().lower()


def _ambil_sekali(url, izin_robots=True, timeout=None, batas_byte=MAX_BYTES, header_tambahan=None):
    """Ambil satu URL, ikuti redirect aman, dan validasi setiap tujuan."""
    batas_waktu = REQUEST_TIMEOUT if timeout is None else max(1.0, float(timeout))
    alamat_awal = validasi_url_publik(url)
    if not alamat_awal:
        raise AksesWebDitolak("URL tidak valid atau tidak aman.", STATUS_VALIDASI_GAGAL)

    alamat = alamat_awal
    jumlah_redirect = 0

    while True:
        host = domain_dari_url(alamat)
        if izin_robots:
            cek_robots(alamat)
        ip_daftar = resolve_aman(host)

        terakhir = None
        for ip in ip_daftar:
            try:
                kode, header, isi = _permintaan_http(
                    alamat, ip, timeout=batas_waktu, batas_byte=batas_byte,
                    header_tambahan=header_tambahan,
                )
                terakhir = (ip, kode, header, isi)
                break
            except AksesWebDitolak:
                raise
            except (OSError, ssl.SSLError, http.client.HTTPException) as exc:
                LOGGER.debug("Koneksi ke %s (%s) gagal: %s", host, ip, exc)
                continue

        if terakhir is None:
            raise AksesWebDitolak(
                "Tidak dapat terhubung ke %s." % host, STATUS_JARINGAN_GAGAL
            )

        _, kode, header, isi = terakhir
        lokasi = header.get("location", "") if isinstance(header, dict) else ""

        if kode in (301, 302, 303, 307, 308) and lokasi:
            jumlah_redirect += 1
            if jumlah_redirect > MAX_REDIRECT:
                raise AksesWebDitolak(
                    "Terlalu banyak redirect (lebih dari %d)." % MAX_REDIRECT,
                    STATUS_REDIRECT_BERLEBIHAN,
                )
            tujuan = urllib.parse.urljoin(alamat, lokasi)
            tujuan = validasi_url_publik(tujuan)
            if not tujuan:
                raise AksesWebDitolak(
                    "Redirect ditolak karena tujuan bukan HTTPS publik yang aman.",
                    STATUS_VALIDASI_GAGAL,
                )
            alamat = tujuan
            continue

        if kode in (429, 503):
            raise AksesWebDitolak(
                "Server membatasi permintaan (HTTP %s)." % kode, STATUS_HTTP_GAGAL
            )
        if kode < 200 or kode >= 300:
            return HasilAmbil(
                ok=False,
                status=STATUS_HTTP_GAGAL,
                url=alamat_awal,
                url_akhir=alamat,
                http=kode,
                header=header,
                alasan="HTTP %s" % kode,
                redirect=jumlah_redirect,
            )

        jenis = _tipe_konten(header)
        if jenis and jenis not in TIPE_DIIZINKAN:
            raise AksesWebDitolak(
                "Tipe konten tidak didukung: %s." % jenis, STATUS_TIPE_TIDAK_DIDUKUNG
            )

        return HasilAmbil(
            ok=True,
            status=STATUS_BERHASIL,
            url=alamat_awal,
            url_akhir=alamat,
            http=kode,
            isi=isi,
            content_type=jenis,
            tanggal=tanggal_http(header),
            hash_konten=hash_konten(isi),
            header=header,
            redirect=jumlah_redirect,
        )


def _ambil_tanpa_robots(url):
    """Pengambilan internal untuk robots.txt (tidak memeriksa robots lagi)."""
    return _ambil_sekali(url, izin_robots=False)


def ambil_url(url, izin_robots=True, timeout=None, batas_byte=MAX_BYTES, header_tambahan=None):
    """Ambil URL publik dengan seluruh pemeriksaan keamanan.

    ``timeout`` disediakan untuk pemanggil yang ingin batas lebih ketat.
    ``header_tambahan`` dipakai hanya untuk kredensial penyedia opsional; nilai
    header tidak pernah dicatat ke log. Bila terjadi kegagalan, fungsi
    mengembalikan :class:`HasilAmbil` dengan ``ok=False``; galat validasi/DNS/
    robots tetap dilempar sebagai :class:`AksesWebDitolak`.
    """
    return _ambil_sekali(
        url,
        izin_robots=izin_robots,
        timeout=timeout,
        batas_byte=batas_byte,
        header_tambahan=header_tambahan,
    )


def ambil_json(url, timeout=15.0, header_tambahan=None):
    """Ambil dan decode JSON dari URL publik. Mengembalikan (data, hasil)."""
    hasil = ambil_url(url, timeout=timeout, header_tambahan=header_tambahan)
    if not hasil.ok:
        return None, hasil
    try:
        import json
        return json.loads(hasil.isi.decode("utf-8", "replace")), hasil
    except (ValueError, UnicodeDecodeError):
        return None, hasil


def rapikan_cuplikan(teks, batas=300):
    """Rapikan teks untuk cuplikan pencarian; tidak mengubah makna."""
    if not isinstance(teks, str):
        return ""
    teks = re.sub(r"<[^>]+>", " ", teks)
    teks = re.sub(r"\s+", " ", teks).strip()
    if len(teks) <= batas:
        return teks
    potong = teks[:batas]
    posisi = potong.rfind(" ")
    if posisi > batas // 2:
        potong = potong[:posisi]
    return potong.rstrip() + "…"


def url_dari_hasil_aman(nilai):
    """Validasi URL hasil pencarian sebelum dipublikasikan sebagai kandidat."""
    return validasi_url_publik(nilai)
