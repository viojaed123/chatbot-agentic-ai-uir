/* Uji frontend Vue lewat Chrome DevTools Protocol, tanpa dependency npm. */
'use strict';

const { spawn, spawnSync } = require('child_process');
const fs = require('fs');
const os = require('os');
const path = require('path');

const CHROME = process.env.CHROME_PATH || 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe';
const APP_URL = process.env.APP_URL || 'http://127.0.0.1:8000/';
const PORT = Number(process.env.CDP_PORT || 9333);
const PROFIL = path.join(os.tmpdir(), 'capstone-chrome-' + Date.now());

const hasil = [];
function catat(nama, lulus, detail) {
  hasil.push({ nama, lulus: Boolean(lulus), detail: detail || '' });
  console.log((lulus ? 'LULUS ' : 'GAGAL ') + nama + (detail ? ' | ' + detail : ''));
}

const tidur = (ms) => new Promise((r) => setTimeout(r, ms));

const AKUN = {
  id: 1,
  nama: 'Budi Santoso',
  email: 'budi@uir.ac.id',
};
const PASSWORD = 'rahasia123';

const sesi = {
  user: null,
  conversations: [{
    id: 'c1',
    judul: 'Pertanyaan lama',
    diperbarui: new Date().toISOString(),
    jumlah_pesan: 2,
  }],
  pesan: {
    c1: [
      { id: 11, peran: 'user', konten: 'Apa itu UIR?', waktu: new Date().toISOString() },
      {
        id: 12,
        peran: 'assistant',
        konten: 'UIR adalah universitas Islam di Pekanbaru.',
        status: 'berhasil',
        ok: true,
        sumber: [{ judul: 'Tentang UIR', url: 'https://uir.ac.id/tentang/' }],
        langkah: 2,
        waktu: new Date().toISOString(),
      },
    ],
  },
  chatBodies: [],
};

function jawabanChat(body, nomor) {
  const jawaban = nomor === 1
    ? 'Jawaban aman <img src=x onerror="window.__xss=1"> <script>window.__xss=1<\/script>'
    : 'Jawaban tersimpan nomor ' + nomor + '.';
  const hasil = {
    ok: true,
    status: 'berhasil',
    jawaban,
    pesan: '',
    sumber: [
      { url: 'javascript:alert(1)', judul: 'Sumber jahat' },
      { url: 'http://tidak-aman.example/', judul: 'HTTP ditolak' },
      { url: 'https://127.0.0.1/privat', judul: 'IP privat ditolak' },
      { url: 'https://uir.ac.id.evil.example/palsu', judul: 'Lookalike ditolak' },
      { url: 'https://evil.example/', judul: 'Domain lain' },
      { url: 'https://uir.ac.id/profil/', judul: 'Profil UIR' },
    ],
    langkah: 2,
    session_id: 'session-' + nomor,
    waktu: new Date().toISOString(),
    performansi: {
      total_detik: 1.234,
      tahapan: { model: { jumlah: 1, total_detik: 1.1, maks_detik: 1.1, rata_detik: 1.1 } },
      paling_lambat: [{ nama: 'model', jumlah: 1, total_detik: 1.1, maks_detik: 1.1, rata_detik: 1.1 }],
      panggilan_model: 1,
      langkah: 2,
      tool: { baca_cache: { jumlah: 1, status: 'ditemukan' } },
      cache: { hit: 1, miss: 0 },
      token: { prompt: 100, completion: 20, total: 120 },
    },
  };
  if (sesi.user) {
    hasil.conversation_id = body.conversation_id || 'c2';
    hasil.judul = 'Jadwal KRS';
    if (!body.conversation_id) {
      sesi.conversations = sesi.conversations.filter((item) => item.id !== 'c2');
      sesi.conversations.unshift({
        id: 'c2',
        judul: hasil.judul,
        diperbarui: hasil.waktu,
        jumlah_pesan: 2,
      });
    }
  }
  return hasil;
}

async function tungguEndpoint() {
  for (let i = 0; i < 60; i++) {
    try {
      const r = await fetch(`http://127.0.0.1:${PORT}/json/version`);
      if (r.ok) return;
    } catch (_) {}
    await tidur(100);
  }
  throw new Error('Chrome remote debugging tidak siap.');
}

async function hubungkan(wsUrl, nama, opsi = {}) {
  const healthGagal = Boolean(opsi.healthGagal);
  const ws = new WebSocket(wsUrl);
  await new Promise((resolve, reject) => {
    ws.onopen = resolve;
    ws.onerror = reject;
  });

  const belumSelesai = new Map();
  const kesalahan = [];
  let nomor = 1;
  let nomorChat = 0;

  async function balas(requestId, status, data, headers = []) {
    await kirim('Fetch.fulfillRequest', {
      requestId,
      responseCode: status,
      responseHeaders: [
        { name: 'Content-Type', value: 'application/json' },
        ...headers,
      ],
      body: Buffer.from(JSON.stringify(data)).toString('base64'),
    });
  }

  ws.onmessage = async (event) => {
    const pesan = JSON.parse(event.data);

    if (pesan.id && belumSelesai.has(pesan.id)) {
      const { resolve, reject } = belumSelesai.get(pesan.id);
      belumSelesai.delete(pesan.id);
      if (pesan.error) reject(new Error(JSON.stringify(pesan.error)));
      else resolve(pesan.result);
      return;
    }

    if (pesan.method === 'Runtime.exceptionThrown') {
      kesalahan.push(nama + ': exception ' + JSON.stringify(pesan.params.exceptionDetails.text));
    } else if (pesan.method === 'Runtime.consoleAPICalled' && pesan.params.type === 'error') {
      kesalahan.push(nama + ': console ' + JSON.stringify(pesan.params.args.map((a) => a.value || a.description)));
    } else if (pesan.method === 'Log.entryAdded' && pesan.params.entry.level === 'error') {
      const teks = pesan.params.entry.text || '';
      const url = pesan.params.entry.url || '';
      // Pemeriksaan sesi tamu memang mengembalikan 401; itu bukan kegagalan UI.
      if (!(url.includes('/api/auth/me') && teks.includes('401'))) {
        kesalahan.push(nama + ': log ' + teks + ' @ ' + url);
      }
    } else if (pesan.method === 'Network.loadingFailed') {
      kesalahan.push(nama + ': network ' + pesan.params.errorText);
    } else if (pesan.method === 'Fetch.requestPaused') {
      const { requestId, request } = pesan.params;
      const url = request.url || '';
      let jalur = '';
      try {
        jalur = new URL(url).pathname;
      } catch (_) {}

      try {
        if (jalur === '/api/health') {
          await balas(requestId, 200, healthGagal ? {
            ok: false,
            model: 'deepseek-v4.1-flash:free',
            model_api: '',
            model_tersedia: false,
            penyedia: 'tokenharbor',
            lokal: false,
            pesan: 'Kredensial penyedia belum dikonfigurasi di environment.',
            waktu: new Date().toISOString(),
          } : {
            ok: true,
            model: 'deepseek-v4.1-flash:free',
            model_api: 'deepseek-v4.1-flash:free',
            model_tersedia: true,
            penyedia: 'tokenharbor',
            lokal: false,
            pesan: 'Penyedia terhubung.',
            waktu: new Date().toISOString(),
          });
          return;
        }

        if (jalur === '/api/auth/me') {
          if (sesi.user) await balas(requestId, 200, { ok: true, pengguna: sesi.user });
          else await balas(requestId, 401, { ok: false, pesan: 'Belum masuk.' });
          return;
        }

        if (jalur === '/api/auth/login' && request.method === 'POST') {
          const body = request.postData ? JSON.parse(request.postData) : {};
          if (body.email === AKUN.email && body.password === PASSWORD) {
            sesi.user = AKUN;
            await balas(requestId, 200, { ok: true, pengguna: AKUN });
          } else {
            await balas(requestId, 401, { ok: false, pesan: 'Email atau kata sandi salah.' });
          }
          return;
        }

        if (jalur === '/api/auth/register' && request.method === 'POST') {
          const body = request.postData ? JSON.parse(request.postData) : {};
          sesi.user = {
            id: 2,
            nama: body.nama || 'Mahasiswa Baru',
            email: body.email || 'baru@uir.ac.id',
          };
          await balas(requestId, 200, { ok: true, pengguna: sesi.user });
          return;
        }

        if (jalur === '/api/auth/logout') {
          sesi.user = null;
          await balas(requestId, 200, { ok: true });
          return;
        }

        if (jalur === '/api/conversations') {
          if (!sesi.user) {
            await balas(requestId, 401, { ok: false, pesan: 'Belum masuk.' });
          } else {
            await balas(requestId, 200, { ok: true, conversations: sesi.conversations });
          }
          return;
        }

        if (/^\/api\/conversations\/[^/]+$/.test(jalur)) {
          if (!sesi.user) {
            await balas(requestId, 401, { ok: false, pesan: 'Belum masuk.' });
            return;
          }
          const id = decodeURIComponent(jalur.split('/').pop());
          if (request.method === 'DELETE') {
            sesi.conversations = sesi.conversations.filter((item) => item.id !== id);
            await balas(requestId, 200, { ok: true });
            return;
          }
          const daftar = sesi.conversations.find((item) => item.id === id);
          if (!daftar) {
            await balas(requestId, 404, { ok: false, pesan: 'Percakapan tidak ditemukan.' });
            return;
          }
          await balas(requestId, 200, {
            ok: true,
            conversation: {
              id,
              judul: daftar.judul,
              diperbarui: daftar.diperbarui,
              pesan: sesi.pesan[id] || [],
            },
          });
          return;
        }

        if (jalur === '/api/chat' && request.method === 'POST') {
          const body = request.postData ? JSON.parse(request.postData) : {};
          sesi.chatBodies.push(body);
          nomorChat += 1;
          await tidur(300);
          await balas(requestId, 200, jawabanChat(body, nomorChat));
          return;
        }

        if (jalur === '/api/session/reset') {
          await balas(requestId, 200, { ok: true, session_id: 'session-reset' });
          return;
        }

        await kirim('Fetch.continueRequest', { requestId });
      } catch (e) {
        kesalahan.push(nama + ': fetch ' + e.message);
        try { await kirim('Fetch.failRequest', { requestId, errorReason: 'Failed' }); } catch (_) {}
      }
    }
  };

  function kirim(method, params = {}) {
    return new Promise((resolve, reject) => {
      const id = nomor++;
      belumSelesai.set(id, { resolve, reject });
      ws.send(JSON.stringify({ id, method, params }));
    });
  }

  async function evaluasi(expression) {
    const r = await kirim('Runtime.evaluate', {
      expression,
      awaitPromise: true,
      returnByValue: true,
    });
    if (r.exceptionDetails) {
      throw new Error(expression + ' -> ' + JSON.stringify(r.exceptionDetails));
    }
    return r.result.value;
  }

  async function tunggu(expression, batas = 8000) {
    const awal = Date.now();
    while (Date.now() - awal < batas) {
      if (await evaluasi(expression)) return true;
      await tidur(100);
    }
    throw new Error('Timeout menunggu: ' + expression);
  }

  await kirim('Runtime.enable');
  await kirim('Page.enable');
  await kirim('Network.enable');
  await kirim('Log.enable');
  await kirim('Fetch.enable', {
    patterns: [{ urlPattern: '*', requestStage: 'Request' }],
  });
  await tidur(150);

  return { kirim, evaluasi, tunggu, kesalahan, ws };
}

function skripKlik(teks) {
  return `
    (() => {
      const tombol = [...document.querySelectorAll('button')]
        .find((el) => el.textContent.trim().includes(${JSON.stringify(teks)}));
      if (!tombol) return false;
      tombol.click();
      return true;
    })()
  `;
}

function skripIsi(selector, nilai) {
  return `
    (() => {
      const el = document.querySelector(${JSON.stringify(selector)});
      if (!el) return false;
      const proto = el instanceof HTMLTextAreaElement
        ? HTMLTextAreaElement.prototype
        : HTMLInputElement.prototype;
      Object.getOwnPropertyDescriptor(proto, 'value').set.call(el, ${JSON.stringify(nilai)});
      el.dispatchEvent(new Event('input', { bubbles: true }));
      return true;
    })()
  `;
}

async function kirimEnter(halaman, teks) {
  if (!await halaman.evaluasi(skripIsi('#chat-input', teks))) {
    throw new Error('Input chat tidak ditemukan.');
  }
  await halaman.evaluasi(`
    (() => {
      const el = document.getElementById('chat-input');
      el.dispatchEvent(new KeyboardEvent('keydown', {
        key: 'Enter', bubbles: true, cancelable: true,
      }));
      el.dispatchEvent(new KeyboardEvent('keydown', {
        key: 'Enter', bubbles: true, cancelable: true,
      }));
      return true;
    })()
  `);
}

async function bukaHalaman(browserPort, url, nama, opsi = {}) {
  const daftar = await (await fetch(`http://127.0.0.1:${browserPort}/json/list`)).json();
  const target = daftar.find((t) => t.type === 'page' && t.url === 'about:blank') || daftar.find((t) => t.type === 'page');
  const halaman = await hubungkan(target.webSocketDebuggerUrl, nama, opsi);
  await halaman.kirim('Emulation.setDeviceMetricsOverride', {
    width: 1440, height: 1000, deviceScaleFactor: 1, mobile: false,
  });
  await halaman.kirim('Page.navigate', { url });
  return halaman;
}

(async () => {
  const chrome = spawn(CHROME, [
    '--headless=new',
    '--disable-gpu',
    '--no-first-run',
    '--no-default-browser-check',
    '--disable-extensions',
    `--remote-debugging-port=${PORT}`,
    `--user-data-dir=${PROFIL}`,
    'about:blank',
  ], { stdio: 'ignore' });

  const semuaHalaman = [];
  try {
    await tungguEndpoint();

    const halaman = await bukaHalaman(PORT, APP_URL + '#/welcome', 'tab-utama');
    semuaHalaman.push(halaman);
    await halaman.tunggu("document.body.innerText.includes('Asisten cerdas untuk')");
    await halaman.tunggu("document.body.innerText.includes('Aktif & siap melayani')");

    const awal = await halaman.evaluasi(`({
      judul: document.title,
      masuk: document.body.innerText.includes('Masuk Akun'),
      tamu: false,
    })`);
    catat('Muat awal dan health', awal.judul.includes('AURA') && awal.masuk, JSON.stringify(awal));

    await halaman.evaluasi("location.hash = '#/chat'");
    await halaman.tunggu("Boolean(document.getElementById('chat-input'))");
    await halaman.tunggu("document.body.innerText.includes('Mode Tamu')");

    await kirimEnter(halaman, 'Apa itu UIR?');
    await halaman.tunggu("document.body.innerText.includes('Jawaban aman')");
    catat('Enter mengirim satu permintaan', sesi.chatBodies.length === 1, 'jumlah=' + sesi.chatBodies.length);
    catat('Permintaan tamu tanpa conversation_id', !('conversation_id' in sesi.chatBodies[0]), JSON.stringify(sesi.chatBodies[0]));

    const aman = await halaman.evaluasi(`
      (() => {
        const answer = document.querySelector('.answer-prose');
        const teks = answer ? answer.textContent : '';
        const gambar = answer ? answer.querySelectorAll('img, script').length : -1;
        const tautan = [...document.querySelectorAll('.answer-prose ~ * a, article a[target="_blank"]')]
          .map((a) => a.getAttribute('href'));
        return {
          memuatLit: teks.includes('<img'),
          gambar,
          xss: window.__xss || 0,
          tautan,
          perf: Boolean([...document.querySelectorAll('summary')].find((el) => el.textContent.includes('Detail proses'))),
        };
      })()
    `);
    catat('XSS tidak dieksekusi', aman.memuatLit && aman.gambar === 0 && aman.xss === 0, JSON.stringify({ gambar: aman.gambar, xss: aman.xss }));
    // Open Web Research: sumber publik HTTPS aman boleh tampil (bukan hanya
    // uir.ac.id). Yang wajib ditolak: skema berbahaya, HTTP, IP privat, dan
    // lookalike domain UIR.
    const tautanAman = aman.tautan.filter((url) => url && /^https:\/\/(?:[a-z0-9-]+\.)+[a-z]{2,}\//i.test(url));
    const adaLookalike = aman.tautan.some((url) => String(url).includes('uir.ac.id.'));
    const adaIpPrivat = aman.tautan.some((url) => /^https:\/\/\d{1,3}(?:\.\d{1,3}){3}/.test(String(url)));
    const adaHttp = aman.tautan.some((url) => String(url).startsWith('http://'));
    catat(
      'Sumber publik aman dirender, skema/domain berbahaya ditolak',
      tautanAman.length === 2
        && aman.tautan.includes('https://uir.ac.id/profil/')
        && aman.tautan.includes('https://evil.example/')
        && !adaLookalike && !adaIpPrivat && !adaHttp,
      JSON.stringify(aman.tautan)
    );
    catat('Detail performansi tampil', aman.perf, String(aman.perf));

    await halaman.evaluasi(`
      (() => {
        window.__disalin = null;
        navigator.clipboard.writeText = async (teks) => { window.__disalin = teks; return true; };
        const tombol = [...document.querySelectorAll('button')]
          .find((el) => el.textContent.trim().includes('Salin'));
        if (tombol) tombol.click();
        return true;
      })()
    `);
    await halaman.tunggu('typeof window.__disalin === "string"', 3000);
    catat('Tombol salin bekerja', await halaman.evaluasi('window.__disalin.includes("Jawaban aman")'));

    await halaman.evaluasi("location.hash = '#/login'");
    await halaman.tunggu("document.body.innerText.includes('Masuk ke akun AURA')");
    await halaman.evaluasi(skripIsi('input[type="email"]', AKUN.email));
    await halaman.evaluasi(skripIsi('input[type="password"]', PASSWORD));
    await halaman.evaluasi("document.querySelector('input[type=email]').form.requestSubmit()");
    await halaman.tunggu("location.hash === '#/chat'");
    await halaman.tunggu("document.body.innerText.includes('Pertanyaan lama')");
    catat('Login memuat riwayat akun', await halaman.evaluasi("document.body.innerText.includes('Budi Santoso')"));

    await halaman.evaluasi(skripKlik('Pertanyaan lama'));
    await halaman.tunggu("document.body.innerText.includes('UIR adalah universitas Islam')");
    catat('Percakapan lama dapat dibuka', await halaman.evaluasi("document.body.innerText.includes('Tentang UIR') && document.body.innerText.includes('Jawaban tersimpan') === false"));

    await halaman.evaluasi(`
      (() => {
        const b = document.querySelector('button[aria-label="Hapus Pertanyaan lama"]');
        if (b) b.click();
        return true;
      })()
    `);
    await halaman.tunggu("Boolean(document.querySelector('button[aria-label=\"Konfirmasi hapus Pertanyaan lama\"]'))");
    await halaman.evaluasi(`
      (() => {
        const b = document.querySelector('button[aria-label="Konfirmasi hapus Pertanyaan lama"]');
        if (b) b.click();
        return true;
      })()
    `);
    await halaman.tunggu("!document.body.innerText.includes('Pertanyaan lama')");
    catat('Hapus percakapan butuh konfirmasi', !sesi.conversations.some((item) => item.id === 'c1'));

    await halaman.evaluasi(skripKlik('Percakapan Baru'));
    await kirimEnter(halaman, 'Apa jadwal KRS?');
    await halaman.tunggu("document.body.innerText.includes('Jawaban tersimpan nomor 2.')");
    await halaman.tunggu("document.body.innerText.includes('Jadwal KRS')");
    catat('Percakapan akun baru tampil di riwayat', await halaman.evaluasi("document.querySelector('aside').innerText.includes('Jadwal KRS')"));

    await kirimEnter(halaman, 'Siapa rektor UIR?');
    await halaman.tunggu("document.body.innerText.includes('Jawaban tersimpan nomor 3.')");
    const lanjutan = sesi.chatBodies[sesi.chatBodies.length - 1];
    catat(
      'Pertanyaan lanjutan memakai conversation_id',
      lanjutan.conversation_id === 'c2' && !('session_id' in lanjutan),
      JSON.stringify(lanjutan),
    );

    await halaman.evaluasi(skripKlik('Keluar akun'));
    await halaman.tunggu("location.hash === '' || location.hash === '#/welcome'");
    await halaman.tunggu("document.body.innerText.includes('Asisten cerdas untuk')");
    catat('Keluar kembali ke mode tamu', await halaman.evaluasi("document.body.innerText.includes('Masuk Akun')"));

    await halaman.evaluasi("location.hash = '#/login'");
    await halaman.tunggu("document.body.innerText.includes('Satu akun')");
    await halaman.evaluasi(`
      (() => {
        const tab = [...document.querySelectorAll('[role="tab"]')]
          .find((el) => el.textContent.trim() === 'Daftar');
        if (tab) tab.click();
        return Boolean(tab);
      })()
    `);
    await halaman.tunggu("document.body.innerText.includes('Nama lengkap')");
    await halaman.evaluasi(skripIsi('input[autocomplete="name"]', 'Siti Aminah'));
    await halaman.evaluasi(skripIsi('input[type="email"]', 'siti@uir.ac.id'));
    await halaman.evaluasi(skripIsi('input[type="password"]', PASSWORD));
    await halaman.evaluasi("document.querySelector('input[type=email]').form.requestSubmit()");
    await halaman.tunggu("location.hash === '#/chat'");
    await halaman.tunggu("document.body.innerText.includes('Siti Aminah')");
    catat('Daftar akun langsung masuk', await halaman.evaluasi("document.querySelector('aside').innerText.includes('siti@uir.ac.id')"));

    await halaman.kirim('Emulation.setDeviceMetricsOverride', {
      width: 375, height: 812, deviceScaleFactor: 1, mobile: true,
    });
    await tidur(400);
    const responsif = await halaman.evaluasi(`
      (() => ({
        inner: window.innerWidth,
        scroll: document.documentElement.scrollWidth,
        form: Boolean(document.getElementById('chat-input') && document.getElementById('chat-input').offsetParent),
        menu: Boolean(document.querySelector('button[aria-label="Buka riwayat percakapan"]')),
      }))()
    `);
    catat('Tampilan responsif 375px', responsif.scroll <= responsif.inner + 1 && responsif.form && responsif.menu, JSON.stringify(responsif));

    await halaman.evaluasi(`
      (() => {
        const b = document.querySelector('button[aria-label="Buka riwayat percakapan"]');
        if (b) b.click();
        return true;
      })()
    `);
    await tidur(300);
    const drawer = await halaman.evaluasi(`
      (() => {
        const aside = document.querySelector('aside');
        const r = aside ? aside.getBoundingClientRect() : null;
        return { kiri: r ? Math.round(r.left) : null, buka: document.querySelector('button[aria-label="Buka riwayat percakapan"]')?.getAttribute('aria-expanded') };
      })()
    `);
    catat('Drawer riwayat mobile terbuka', drawer.kiri === 0 && drawer.buka === 'true', JSON.stringify(drawer));

    const tabGagal = await (await fetch(`http://127.0.0.1:${PORT}/json/new?about:blank`, { method: 'PUT' })).json();
    const halamanGagal = await hubungkan(tabGagal.webSocketDebuggerUrl, 'tab-gagal', { healthGagal: true });
    semuaHalaman.push(halamanGagal);
    await halamanGagal.kirim('Emulation.setDeviceMetricsOverride', {
      width: 1440, height: 1000, deviceScaleFactor: 1, mobile: false,
    });
    await halamanGagal.kirim('Page.navigate', { url: APP_URL + '#/welcome' });
    await halamanGagal.tunggu("document.body.innerText.includes('Sebagian layanan belum siap')");
    catat('Status tidak siap saat health gagal', true, 'Sebagian layanan belum siap');

    const semuaKesalahan = semuaHalaman.flatMap((h) => h.kesalahan);
    catat('Tidak ada error konsol/jaringan', semuaKesalahan.length === 0, semuaKesalahan.slice(0, 5).join(' || '));

    semuaHalaman.forEach((h) => h.ws.close());
  } finally {
    if (process.platform === 'win32') {
      spawnSync('taskkill', ['/PID', String(chrome.pid), '/T', '/F'], { stdio: 'ignore' });
    } else {
      chrome.kill('SIGTERM');
    }
    try { fs.rmSync(PROFIL, { recursive: true, force: true }); } catch (_) {}
  }

  const gagal = hasil.filter((h) => !h.lulus);
  console.log(`RINGKASAN ${hasil.length - gagal.length}/${hasil.length} lulus`);
  process.exit(gagal.length ? 1 : 0);
})().catch((e) => {
  console.error('FATAL', e.stack || e);
  process.exit(1);
});
