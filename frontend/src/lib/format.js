export const STATUS_LABEL = {
  berhasil: 'Jawaban terverifikasi',
  bukti_tidak_cukup: 'Bukti tidak cukup',
  sumber_tidak_tersedia: 'Sumber tidak tersedia',
  batas_langkah: 'Batas pencarian tercapai',
  batas_langkah_tercapai: 'Batas langkah agen tercapai',
  ollama_tidak_tersedia: 'Ollama rollback tidak terhubung',
  penyedia_tidak_tersedia: 'Penyedia model tidak terhubung',
  rate_limit: 'Permintaan terlalu banyak, coba lagi sebentar',
  hermes_5xx: 'Server Hermes sedang gangguan',
  kunci_tidak_tersedia: 'Kredensial penyedia belum dikonfigurasi',
  model_tidak_tersedia: 'Model belum tersedia',
  timeout: 'Permintaan melewati batas waktu',
  respons_tidak_valid: 'Respons tidak dapat dibaca',
  konfigurasi_tidak_valid: 'Konfigurasi penyedia tidak valid',
  validasi_gagal: 'Pertanyaan tidak valid',
  kesalahan_internal: 'Terjadi kesalahan internal',
  belum_masuk: 'Sesi berakhir, silakan masuk kembali',
  tidak_ditemukan: 'Percakapan tidak ditemukan',
};

const TOPIK_JUDUL = [
  [/beasiswa|bantuan pendidikan/i, 'Informasi Beasiswa di Universitas Islam Riau'],
  [/fakultas/i, 'Fakultas di Universitas Islam Riau'],
  [/program studi|prodi|katalog/i, 'Program Studi di Universitas Islam Riau'],
  [/penerimaan|pmb|mahasiswa baru|pendaftaran/i, 'Penerimaan Mahasiswa Baru UIR'],
  [/rektor|wakil rektor|pimpinan|jabatan/i, 'Pimpinan Universitas Islam Riau'],
  [/biaya|jumlah|berapa/i, 'Ringkasan Angka di UIR'],
  [/pengumuman|berita/i, 'Berita dan Pengumuman UIR'],
  [/profil|sejarah|tentang uir|apa itu uir/i, 'Profil Universitas Islam Riau'],
];

const SUFFIKS_JUDUL = {
  prosedur: 'Langkah-langkah',
  identitas: 'Identitas dan Jabatan',
  jumlah: 'Angka Kunci',
  bandingkan: 'Perbandingan',
  definisi: 'Definisi',
  daftar: 'Daftar Informasi',
  umum: '',
};

export function jenisPertanyaan(pertanyaan) {
  const q = String(pertanyaan || '').toLowerCase();
  if (/bandingkan|perbedaan|\bvs\b|mana lebih/i.test(q)) return 'bandingkan';
  if (/siapa|jabatan|pimpinan/i.test(q)) return 'identitas';
  if (/bagaimana|cara|langkah|proses|prosedur|urutan/i.test(q)) return 'prosedur';
  if (/berapa|jumlah|total/i.test(q)) return 'jumlah';
  if (/apa saja|sebutkan|daftar|kategori|jenis/i.test(q)) return 'daftar';
  if (/apa itu|pengertian|definisi|artinya/i.test(q)) return 'definisi';
  return 'umum';
}

export function infoTampilan(pertanyaan, lanjutan) {
  const q = typeof pertanyaan === 'string' ? pertanyaan : '';
  const jenis = jenisPertanyaan(q);
  if (lanjutan || !q.trim()) return { judul: null, jenis };
  const cocok = TOPIK_JUDUL.find(([pola]) => pola.test(q));
  const topik = cocok ? cocok[1] : 'Informasi Universitas Islam Riau';
  const sufiks = SUFFIKS_JUDUL[jenis] || '';
  return { judul: sufiks ? `${topik} · ${sufiks}` : topik, jenis };
}

export function waktuTampil(iso) {
  if (typeof iso !== 'string' || !iso) return null;
  const tanggal = new Date(iso);
  return Number.isNaN(tanggal.getTime()) ? null : tanggal;
}

export function formatJam(iso) {
  const tanggal = waktuTampil(iso);
  return tanggal
    ? tanggal.toLocaleTimeString('id-ID', { hour: '2-digit', minute: '2-digit' })
    : '';
}

export function formatTanggal(iso) {
  const tanggal = waktuTampil(iso);
  return tanggal
    ? tanggal.toLocaleDateString('id-ID', { day: 'numeric', month: 'short' })
    : '';
}

export function formatDetik(nilai) {
  return Number.isFinite(Number(nilai)) ? Number(nilai).toFixed(1) : '0,0';
}

export function statusKind(status, ok) {
  const ditolak = status === 'bukti_tidak_cukup' || status === 'sumber_tidak_tersedia';
  if (ditolak) return 'rejected';
  return ok === false ? 'error' : 'success';
}

function bersihkanEscapa(teks) {
  return String(teks || '').replace(/\\([\\`*_{}\[\]()#+\-.!>~])/g, '$1');
}

function normalisasiTeks(teks) {
  return String(teks || '')
    .replace(/\r\n?/g, '\n')
    .replace(/^(\s*\d+)\\\.\s+/gm, '$1. ')
    .trim();
}

function pisahkanSumber(teks) {
  const pat = /\n[ \t]*\n[ \t]*(Sumber(?:\s+resmi)?)[ \t]*:[ \t]*\n/i;
  const cocok = teks.match(pat);
  if (!cocok) return { isi: teks, sumber: [], label: 'Sumber' };
  const ekor = teks.slice(cocok.index + cocok[0].length);
  const sumber = ekor.split('\n')
    .map((baris) => baris.replace(/^\s*(?:[-*•]|\d+[.)])\s+/, '').trim())
    .filter(Boolean);
  return {
    isi: teks.slice(0, cocok.index).trim(),
    sumber,
    label: /resmi/i.test(cocok[1]) ? 'Sumber resmi' : 'Sumber',
  };
}

function hostPublikValid(host) {
  if (typeof host !== 'string' || !host || host.length > 253) return false;
  if (host === 'localhost' || host.startsWith('[') || host.includes(':')) return false;
  // Alamat IP literal tidak ditampilkan sebagai sumber; hanya nama domain.
  if (/^\d{1,3}(?:\.\d{1,3}){3}$/.test(host)) return false;
  const label = '[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?';
  if (!new RegExp(`^${label}(?:\\.${label})+$`).test(host)) return false;
  const tld = host.split('.').pop();
  if (['local', 'localhost', 'internal', 'lan', 'home', 'test', 'invalid'].includes(tld)) return false;
  // Tolak lookalike domain UIR, mis. uir.ac.id.evil.example atau eviluir.ac.id.
  const domainUir = host === 'uir.ac.id' || host.endsWith('.uir.ac.id');
  if (host.includes('uir.ac.id') && !domainUir) return false;
  return true;
}

export function urlSumberValid(nilai) {
  if (typeof nilai !== 'string' || !nilai.trim()) return null;
  try {
    const url = new URL(nilai.trim());
    if (url.protocol !== 'https:') return null;
    if (url.username || url.password || (url.port && url.port !== '443')) return null;
    if (!hostPublikValid(url.hostname)) return null;
    return url;
  } catch {
    return null;
  }
}

function buatTautan(teks, nilai, kelas) {
  const url = urlSumberValid(nilai);
  const label = typeof teks === 'string' && teks ? teks : String(nilai);
  if (!url) {
    const aman = document.createElement('span');
    aman.textContent = label;
    return aman;
  }
  const tautan = document.createElement('a');
  tautan.className = kelas || 'md-link';
  tautan.href = url.href;
  tautan.target = '_blank';
  tautan.rel = 'noopener noreferrer';
  tautan.textContent = label;
  return tautan;
}

function tambahInline(induk, teks, opsi) {
  const sumber = String(teks || '');
  const aturan = [
    { re: /`([^`\n]+)`/g, jenis: 'code' },
    { re: /\*\*([^*\n]+)\*\*/g, jenis: 'bold' },
    { re: /\*([^*\n]+)\*/g, jenis: 'italic' },
    { re: /_([^_\n]+)_/g, jenis: 'italic' },
    { re: /\[([^\]\n]+)\]\(([^)\s]+)\)/g, jenis: 'link' },
    { re: /\(?\bSumber:\s*(https?:\/\/[^\s)]+)\)?/gi, jenis: 'sumber' },
    { re: /https?:\/\/[^\s)]+/g, jenis: 'url' },
  ];
  if (opsi && opsi.tonjolkanAngka) {
    aturan.push({ re: /\b\d+(?:[.,]\d+)?\b/g, jenis: 'angka' });
  }

  let posisi = 0;
  while (posisi < sumber.length) {
    let terbaik = null;
    aturan.forEach((item, indeks) => {
      item.re.lastIndex = posisi;
      const cocok = item.re.exec(sumber);
      if (!cocok) return;
      if (!terbaik || cocok.index < terbaik.cocok.index
          || (cocok.index === terbaik.cocok.index && indeks < terbaik.indeks)) {
        terbaik = { cocok, item, indeks };
      }
    });

    if (!terbaik) {
      induk.appendChild(document.createTextNode(bersihkanEscapa(sumber.slice(posisi))));
      break;
    }

    const { cocok, item } = terbaik;
    const adaEscapa = cocok.index > 0 && sumber[cocok.index - 1] === '\\';
    const batas = adaEscapa ? cocok.index - 1 : cocok.index;
    if (batas > posisi) {
      induk.appendChild(document.createTextNode(bersihkanEscapa(sumber.slice(posisi, batas))));
    }
    if (adaEscapa) {
      induk.appendChild(document.createTextNode(cocok[0]));
      posisi = cocok.index + cocok[0].length;
      continue;
    }
    posisi = cocok.index + cocok[0].length;

    if (item.jenis === 'code') {
      const kode = document.createElement('code');
      kode.className = 'md-code-inline';
      kode.textContent = cocok[1];
      induk.appendChild(kode);
    } else if (item.jenis === 'bold' || item.jenis === 'italic') {
      const penanda = document.createElement(item.jenis === 'bold' ? 'strong' : 'em');
      tambahInline(penanda, cocok[1], {});
      induk.appendChild(penanda);
    } else if (item.jenis === 'link') {
      const url = urlSumberValid(cocok[2]);
      if (!url) {
        const teksPolos = document.createElement('span');
        teksPolos.textContent = `[${cocok[1]}](${cocok[2]})`;
        induk.appendChild(teksPolos);
      } else {
        const tautan = document.createElement('a');
        tautan.className = 'md-link';
        tautan.href = url.href;
        tautan.target = '_blank';
        tautan.rel = 'noopener noreferrer';
        tambahInline(tautan, cocok[1], {});
        induk.appendChild(tautan);
      }
    } else if (item.jenis === 'sumber') {
      induk.appendChild(document.createTextNode('Sumber: '));
      induk.appendChild(buatTautan(
        urlSumberValid(cocok[1])
          ? `${urlSumberValid(cocok[1]).hostname}${urlSumberValid(cocok[1]).pathname}`
          : 'sumber',
        cocok[1],
        'md-link',
      ));
    } else if (item.jenis === 'url') {
      const url = urlSumberValid(cocok[0]);
      induk.appendChild(buatTautan(
        url ? `${url.hostname}${url.pathname}${url.search}` : cocok[0],
        cocok[0],
        'md-link',
      ));
    } else if (item.jenis === 'angka') {
      const angka = document.createElement('strong');
      angka.className = 'md-figure';
      angka.textContent = cocok[0];
      induk.appendChild(angka);
    }
  }
}

function adalahPembukaBlok(baris) {
  const teks = String(baris || '');
  const potong = teks.trim();
  return !potong
    || /^```/.test(potong)
    || /^#{1,6}\s/.test(potong)
    || /^>/.test(potong)
    || /^\s*(?:[-*•]|\d+[.)])\s+/.test(teks)
    || /^\s*(?:-{3,}|\*{3,}|_{3,})\s*$/.test(potong);
}

function adaTabel(baris, berikutnya) {
  if (typeof baris !== 'string' || !baris.includes('|') || typeof berikutnya !== 'string') {
    return false;
  }
  return /^\s*\|?\s*:?-+:?\s*(?:\|\s*:?-+:?\s*)+\|?\s*$/.test(berikutnya);
}

function selTable(baris) {
  return String(baris || '').trim().replace(/^\||\|$/g, '').split('|').map((item) => item.trim());
}

function buatLista(induk, tipe, indent, tumpukan) {
  const daftar = document.createElement(tipe);
  daftar.className = 'md-list';
  induk.appendChild(daftar);
  const entri = { indent, el: daftar, tipe, li: null };
  tumpukan.push(entri);
  return entri;
}

function renderDaftar(wadah, baris, mulai, opsi) {
  const tumpukan = [];
  let i = mulai;
  while (i < baris.length) {
    const bar = baris[i];
    if (!bar || !bar.trim()) {
      const berikut = baris[i + 1];
      if (!berikut || !/^\s*(?:[-*•]|\d+[.)])\s+/.test(berikut)) break;
      i += 1;
      continue;
    }
    const cocok = bar.match(/^(\s*)(?:(\d+)[.)]|([-*•]))\s+(.+)$/);
    if (!cocok) break;
    const indent = cocok[1].replace(/\t/g, '  ').length;
    const tipe = cocok[2] ? 'ol' : 'ul';
    while (tumpukan.length && tumpukan[tumpukan.length - 1].indent >= indent) tumpukan.pop();
    let entri = tumpukan[tumpukan.length - 1];
    if (!entri || entri.tipe !== tipe) {
      entri = buatLista(entri && entri.li ? entri.li : wadah, tipe, indent, tumpukan);
    }
    const butir = document.createElement('li');
    if (cocok[2]) butir.value = Number(cocok[2]);
    tambahInline(butir, cocok[4], opsi);
    entri.el.appendChild(butir);
    entri.li = butir;
    i += 1;
  }
  return i;
}

function renderDaftarSumber(wadah, sumber, label) {
  if (!Array.isArray(sumber) || !sumber.length) return;
  const bagian = document.createElement('section');
  bagian.className = 'md-sources';
  const judul = document.createElement('h4');
  judul.textContent = label || 'Sumber';
  bagian.appendChild(judul);
  const daftar = document.createElement('ul');
  daftar.className = 'md-source-list';
  sumber.forEach((nilai) => {
    const url = urlSumberValid(nilai);
    if (!url) return;
    const butir = document.createElement('li');
    butir.appendChild(buatTautan(
      `${url.hostname}${url.pathname}${url.search}`,
      url.href,
      'md-source-link',
    ));
    daftar.appendChild(butir);
  });
  if (daftar.children.length) {
    bagian.appendChild(daftar);
    wadah.appendChild(bagian);
  }
}

function renderBlok(wadah, teks, opsi) {
  const baris = String(teks || '').split('\n');
  let i = 0;
  while (i < baris.length) {
    const bar = baris[i];
    if (!bar || !bar.trim()) {
      i += 1;
      continue;
    }
    const potong = bar.trim();

    if (/^```/.test(potong)) {
      const bahasa = potong.slice(3).trim();
      const isi = [];
      i += 1;
      while (i < baris.length && !/^```/.test(baris[i].trim())) {
        isi.push(baris[i]);
        i += 1;
      }
      if (i < baris.length) i += 1;
      const wadahKode = document.createElement('pre');
      wadahKode.className = 'md-code';
      const kode = document.createElement('code');
      kode.textContent = isi.join('\n');
      if (bahasa) kode.dataset.bahasa = bahasa;
      wadahKode.appendChild(kode);
      wadah.appendChild(wadahKode);
      continue;
    }

    const heading = potong.match(/^(#{1,6})\s+(.+)$/);
    if (heading) {
      const tingkat = Math.min(heading[1].length + 2, 5);
      const judul = document.createElement(`h${tingkat}`);
      judul.className = 'md-h';
      tambahInline(judul, heading[2], {});
      wadah.appendChild(judul);
      i += 1;
      continue;
    }

    if (adaTabel(bar, baris[i + 1])) {
      const kepala = selTable(bar);
      i += 2;
      const badan = [];
      while (i < baris.length && baris[i].trim() && baris[i].includes('|')) {
        badan.push(selTable(baris[i]));
        i += 1;
      }
      const wadahTabel = document.createElement('div');
      wadahTabel.className = 'md-table-scroll';
      const tabel = document.createElement('table');
      tabel.className = 'md-table';
      const thead = document.createElement('thead');
      const barisKepala = document.createElement('tr');
      kepala.forEach((item) => {
        const sel = document.createElement('th');
        tambahInline(sel, item, {});
        barisKepala.appendChild(sel);
      });
      thead.appendChild(barisKepala);
      tabel.appendChild(thead);
      const tbody = document.createElement('tbody');
      badan.forEach((barisBadan) => {
        const tr = document.createElement('tr');
        barisBadan.forEach((item) => {
          const sel = document.createElement('td');
          tambahInline(sel, item, {});
          tr.appendChild(sel);
        });
        tbody.appendChild(tr);
      });
      tabel.appendChild(tbody);
      wadahTabel.appendChild(tabel);
      wadah.appendChild(wadahTabel);
      continue;
    }

    if (/^\s*>/.test(bar)) {
      const kutipan = [];
      while (i < baris.length && /^\s*>/.test(baris[i])) {
        kutipan.push(baris[i].replace(/^\s*>\s?/, ''));
        i += 1;
      }
      const petikan = document.createElement('blockquote');
      petikan.className = 'md-quote';
      kutipan.forEach((item) => {
        const paragraf = document.createElement('p');
        tambahInline(paragraf, item, opsi);
        petikan.appendChild(paragraf);
      });
      wadah.appendChild(petikan);
      continue;
    }

    if (/^\s*(?:-{3,}|\*{3,}|_{3,})\s*$/.test(potong)) {
      const garis = document.createElement('hr');
      garis.className = 'md-hr';
      wadah.appendChild(garis);
      i += 1;
      continue;
    }

    if (/^\s*(?:[-*•]|\d+[.)])\s+/.test(bar)) {
      i = renderDaftar(wadah, baris, i, opsi);
      continue;
    }

    const bagian = [];
    while (i < baris.length && baris[i].trim() && !adalahPembukaBlok(baris[i])
           && !adaTabel(baris[i], baris[i + 1])) {
      bagian.push(baris[i].trim());
      i += 1;
    }
    if (!bagian.length) {
      i += 1;
      continue;
    }
    const paragraf = document.createElement('p');
    if (bagian.length === 1 && /^(Berdasarkan|Catatan:)/i.test(bagian[0])) {
      paragraf.className = 'md-lead';
    }
    tambahInline(paragraf, bagian.join(' '), opsi);
    wadah.appendChild(paragraf);
  }
}

export function renderRich(wadah, teks, opsi = {}) {
  if (!wadah) return;
  wadah.replaceChildren();
  const normal = normalisasiTeks(teks);
  if (!normal) {
    const paragraf = document.createElement('p');
    paragraf.textContent = 'Jawaban tidak tersedia.';
    wadah.appendChild(paragraf);
    return;
  }
  if (opsi.judul) {
    const judul = document.createElement('h3');
    judul.className = 'md-title';
    judul.textContent = opsi.judul;
    wadah.appendChild(judul);
  }
  const { isi, sumber, label } = pisahkanSumber(normal);
  renderBlok(wadah, isi || normal, { tonjolkanAngka: opsi.tonjolkanAngka });
  renderDaftarSumber(wadah, sumber, label);
}
