<script setup>
import {
  computed,
  nextTick,
  onBeforeUnmount,
  onMounted,
  ref,
  watch,
} from 'vue';
import { api } from '../lib/api';
import { formatJam, formatTanggal, waktuTampil } from '../lib/format';
import AppIcon from './AppIcon.vue';
import BrandMark from './BrandMark.vue';
import RichAnswer from './RichAnswer.vue';

const props = defineProps({
  user: { type: Object, default: null },
  authReady: { type: Boolean, default: false },
  health: { type: Object, default: null },
  visible: { type: Boolean, default: false },
});
const emit = defineEmits(['login', 'logout', 'welcome', 'about', 'toast', 'chat-status', 'auth-expired']);

const MAX_PERTANYAAN = 2000;
const BATAS_WAKTU_KLIEN_MS = 210000;
const SARAN = [
  'Apa saja fakultas dan program studi di UIR?',
  'Kapan jadwal pengisian KRS semester genap?',
  'Bagaimana alur pendaftaran mahasiswa baru UIR?',
  'Beasiswa apa saja yang tersedia untuk mahasiswa UIR?',
];

const conversations = ref([]);
const active = ref(null);
const draft = ref('');
const loading = ref(false);
const loadingElapsed = ref(0);
const historyLoading = ref(false);
const historyError = ref('');
const formError = ref('');
const sidebarOpen = ref(false);
const confirmDelete = ref('');
const thread = ref(null);
const composer = ref(null);
const textarea = ref(null);
let intervalDetik = null;
let timerKonfirmasi = null;
let pengendali = null;

const isUser = computed(() => Boolean(props.user && props.user.id));
const statusChat = computed(() => {
  if (!props.health) return 'Memeriksa layanan';
  if (!props.health.ok) return 'Layanan belum terhubung';
  return props.health.model_tersedia ? 'Aktif & siap melayani' : 'Model belum tersedia';
});
const statusBaik = computed(() => Boolean(props.health?.ok && props.health?.model_tersedia));
const model = computed(() => props.health?.model_api || props.health?.model || 'deepseek-v4.1-flash:free');
const judulAktif = computed(() => (
  active.value && active.value.messages.length
    ? active.value.title
    : 'Percakapan Baru — AURA UIR'
));
const bisaKirim = computed(() => draft.value.trim().length > 0 && !loading.value);
const biayaOver = computed(() => draft.value.length > MAX_PERTANYAAN);

const terlihat = computed(() => conversations.value
  .filter((item) => item.serverId || item.messages.length)
  .sort((a, b) => (waktuTampil(b.updated)?.getTime() || 0) - (waktuTampil(a.updated)?.getTime() || 0)));

const grupRiwayat = computed(() => {
  const hasil = [
    { label: 'Hari Ini', items: [] },
    { label: 'Minggu Ini', items: [] },
    { label: 'Sebelumnya', items: [] },
  ];
  const sekarang = new Date();
  const awalHari = new Date(sekarang.getFullYear(), sekarang.getMonth(), sekarang.getDate()).getTime();
  const seminggu = 7 * 24 * 60 * 60 * 1000;
  terlihat.value.forEach((item) => {
    const tanggal = waktuTampil(item.updated);
    const waktu = tanggal ? tanggal.getTime() : 0;
    if (waktu >= awalHari) hasil[0].items.push(item);
    else if (waktu >= awalHari - seminggu) hasil[1].items.push(item);
    else hasil[2].items.push(item);
  });
  return hasil.filter((grup) => grup.items.length);
});

function uid() {
  if (window.crypto && typeof window.crypto.randomUUID === 'function') {
    return window.crypto.randomUUID();
  }
  return `lokal-${Date.now()}-${Math.random().toString(36).slice(2)}`;
}

function percakapanKosong() {
  return {
    id: uid(),
    serverId: null,
    title: 'Percakapan baru',
    updated: new Date().toISOString(),
    sessionId: null,
    messages: [],
    messagesLoaded: true,
    guest: !isUser.value,
    count: 0,
  };
}

function resetChat() {
  conversations.value = [];
  const baru = percakapanKosong();
  conversations.value.push(baru);
  active.value = baru;
  draft.value = '';
  formError.value = '';
  historyError.value = '';
}

function pesanDariServer(daftar) {
  let lanjutan = false;
  let pertanyaan = '';
  return (Array.isArray(daftar) ? daftar : []).map((item) => {
    if (item.peran === 'user') {
      pertanyaan = item.konten || '';
      const pesan = {
        id: `server-${item.id}`,
        role: 'user',
        text: item.konten || '',
        time: item.waktu || '',
      };
      return pesan;
    }
    const pesan = {
      id: `server-${item.id}`,
      role: 'assistant',
      text: item.konten || '',
      status: item.status || '',
      ok: item.ok !== false,
      sources: Array.isArray(item.sumber) ? item.sumber : [],
      steps: item.langkah,
      time: item.waktu || '',
      performance: item.performansi && typeof item.performansi === 'object' ? item.performansi : null,
      question: pertanyaan,
      continued: lanjutan,
    };
    lanjutan = true;
    return pesan;
  });
}

async function muatRiwayat() {
  if (!isUser.value) return;
  historyLoading.value = true;
  historyError.value = '';
  try {
    const data = await api.conversations();
    const daftar = Array.isArray(data.conversations) ? data.conversations : [];
    const lama = new Map(conversations.value.filter((item) => item.serverId).map((item) => [item.serverId, item]));
    const hasil = daftar.map((item) => {
      const ada = lama.get(item.id);
      if (ada) {
        ada.title = item.judul || ada.title;
        ada.updated = item.diperbarui || ada.updated;
        ada.count = item.jumlah_pesan || ada.count;
        return ada;
      }
      return {
        id: item.id,
        serverId: item.id,
        title: item.judul || 'Percakapan baru',
        updated: item.diperbarui || item.dibuat || new Date().toISOString(),
        sessionId: null,
        messages: [],
        messagesLoaded: false,
        guest: false,
        count: Number(item.jumlah_pesan) || 0,
      };
    });
    const kosong = active.value && !active.value.serverId && !active.value.messages.length
      ? active.value
      : percakapanKosong();
    conversations.value = [...hasil, kosong];
    active.value = kosong;
  } catch (error) {
    if (error.status === 401) {
      emit('auth-expired', 'Sesi akun berakhir. Silakan masuk kembali.');
    } else {
      historyError.value = 'Riwayat belum dapat dimuat.';
    }
  } finally {
    historyLoading.value = false;
  }
}

watch(
  () => [props.authReady, props.user?.id],
  ([siap]) => {
    if (!siap) return;
    resetChat();
    if (isUser.value) muatRiwayat();
  },
  { immediate: true },
);

watch(
  () => props.visible,
  (tampil) => {
    if (tampil) {
      nextTick(() => {
        gulirBawah();
        textarea.value?.focus();
      });
    }
  },
);

watch(
  () => active.value?.messages.length,
  () => gulirBawah(),
);

function gulirBawah() {
  window.requestAnimationFrame(() => {
    if (thread.value) {
      thread.value.scrollTop = thread.value.scrollHeight;
    }
  });
}

function bukaMenu() {
  sidebarOpen.value = true;
}

function tutupMenu() {
  sidebarOpen.value = false;
}

function percakapanBaru(fokus = true) {
  if (loading.value) return;
  if (active.value && !active.value.messages.length) {
    if (fokus) textarea.value?.focus();
    tutupMenu();
    return;
  }
  const baru = percakapanKosong();
  conversations.value.push(baru);
  active.value = baru;
  formError.value = '';
  if (fokus) nextTick(() => textarea.value?.focus());
  tutupMenu();
}

async function pilihPercakapan(item) {
  if (loading.value || !item) return;
  if (item.serverId && !item.messagesLoaded) {
    historyLoading.value = true;
    try {
      const data = await api.conversation(item.serverId);
      const isi = data.conversation || {};
      item.title = isi.judul || item.title;
      item.updated = isi.diperbarui || item.updated;
      item.messages = pesanDariServer(isi.pesan);
      item.messagesLoaded = true;
      item.count = item.messages.length;
    } catch (error) {
      if (error.status === 401) {
        emit('auth-expired', 'Sesi akun berakhir. Silakan masuk kembali.');
      } else if (error.status === 404) {
        conversations.value = conversations.value.filter((baris) => baris !== item);
        emit('toast', 'Percakapan tidak ditemukan.');
      } else {
        emit('toast', 'Gagal memuat percakapan.');
      }
      historyLoading.value = false;
      return;
    }
    historyLoading.value = false;
  }
  active.value = item;
  formError.value = '';
  tutupMenu();
  nextTick(() => {
    gulirBawah();
    textarea.value?.focus();
  });
}

async function hapusPercakapan(item) {
  if (!item || loading.value) return;
  if (confirmDelete.value !== item.id) {
    confirmDelete.value = item.id;
    window.clearTimeout(timerKonfirmasi);
    timerKonfirmasi = window.setTimeout(() => { confirmDelete.value = ''; }, 3000);
    return;
  }
  confirmDelete.value = '';
  try {
    if (item.serverId) {
      await api.deleteConversation(item.serverId);
    } else if (item.sessionId) {
      await api.resetSession(item.sessionId);
    }
  } catch (error) {
    if (error.status !== 404 && error.status !== 401) {
      emit('toast', 'Gagal menghapus percakapan.');
      return;
    }
  }
  conversations.value = conversations.value.filter((baris) => baris !== item);
  if (active.value === item) {
    const baru = percakapanKosong();
    conversations.value.push(baru);
    active.value = baru;
  }
  emit('toast', 'Percakapan dihapus.');
  if (isUser.value) muatRiwayat();
}

function saranPertanyaan(teks) {
  kirim(teks);
}

function setMemproses(nilai) {
  loading.value = nilai;
  window.clearInterval(intervalDetik);
  if (nilai) {
    loadingElapsed.value = 0;
    const mulai = Date.now();
    intervalDetik = window.setInterval(() => {
      loadingElapsed.value = (Date.now() - mulai) / 1000;
    }, 100);
  }
}

function statusGalat(error, dibatalkan) {
  if (dibatalkan) return 'timeout';
  if (error?.status === 401) return 'belum_masuk';
  if (error?.status === 429) return 'rate_limit';
  return 'kesalahan_internal';
}

async function kirim(nilai) {
  if (loading.value) return;
  const pertanyaan = typeof nilai === 'string' ? nilai.trim() : '';
  if (!pertanyaan) {
    formError.value = 'Pertanyaan tidak boleh kosong.';
    textarea.value?.focus();
    return;
  }
  if (pertanyaan.length > MAX_PERTANYAAN) {
    formError.value = `Pertanyaan terlalu panjang. Maksimal ${MAX_PERTANYAAN} karakter.`;
    return;
  }
  if (!active.value) percakapanBaru(false);

  const percakapan = active.value;
  formError.value = '';
  percakapan.messages.push({
    id: uid(),
    role: 'user',
    text: pertanyaan,
    time: new Date().toISOString(),
  });
  if (!percakapan.title || percakapan.title === 'Percakapan baru') {
    percakapan.title = pertanyaan.length > 52 ? `${pertanyaan.slice(0, 51)}…` : pertanyaan;
  }
  percakapan.updated = new Date().toISOString();
  draft.value = '';
  if (textarea.value) textarea.value.style.height = 'auto';
  setMemproses(true);
  nextTick(() => {
    gulirBawah();
    textarea.value?.focus();
  });

  const lanjutan = percakapan.messages.filter((item) => item.role === 'assistant').length > 0;
  const payload = { question: pertanyaan };
  if (isUser.value && percakapan.serverId) {
    payload.conversation_id = percakapan.serverId;
  } else if (!isUser.value && percakapan.sessionId) {
    payload.session_id = percakapan.sessionId;
  }

  pengendali = new AbortController();
  const batas = window.setTimeout(() => pengendali.abort(), BATAS_WAKTU_KLIEN_MS);
  try {
    const data = await api.chat(payload, pengendali.signal);
    if (data.session_id) {
      percakapan.sessionId = data.session_id;
    }
    if (data.conversation_id) {
      percakapan.serverId = data.conversation_id;
      percakapan.guest = false;
    }
    if (data.judul) percakapan.title = data.judul;
    percakapan.updated = data.waktu || new Date().toISOString();
    percakapan.messages.push({
      id: uid(),
      role: 'assistant',
      text: typeof data.jawaban === 'string' ? data.jawaban : '',
      message: typeof data.pesan === 'string' ? data.pesan : '',
      status: typeof data.status === 'string' ? data.status : '',
      ok: data.ok !== false,
      sources: Array.isArray(data.sumber) ? data.sumber : [],
      steps: data.langkah,
      time: typeof data.waktu === 'string' ? data.waktu : new Date().toISOString(),
      performance: data.performansi && typeof data.performansi === 'object' ? data.performansi : null,
      question: pertanyaan,
      continued: lanjutan,
    });
    percakapan.count = percakapan.messages.length;
    emit('chat-status', data);
  } catch (error) {
    const dibatalkan = error?.name === 'AbortError';
    if (error?.status === 401) {
      emit('auth-expired', 'Sesi akun berakhir. Silakan masuk kembali.');
    }
    percakapan.messages.push({
      id: uid(),
      role: 'assistant',
      text: '',
      message: dibatalkan
        ? 'Permintaan melewati batas waktu pada sisi klien. Jawaban belum selesai. Silakan coba lagi.'
        : (error.message || 'Permintaan gagal. Silakan coba lagi.'),
      status: statusGalat(error, dibatalkan),
      ok: false,
      sources: [],
      time: new Date().toISOString(),
      question: pertanyaan,
      continued: lanjutan,
    });
  } finally {
    window.clearTimeout(batas);
    pengendali = null;
    setMemproses(false);
    percakapan.count = percakapan.messages.length;
    nextTick(() => {
      gulirBawah();
      textarea.value?.focus();
    });
  }
}

function ask(teks, mulaiBaru = false) {
  if (mulaiBaru && active.value?.messages.length) {
    percakapanBaru(false);
  }
  kirim(teks);
}

function retry(teks) {
  kirim(teks);
}

function saatInput() {
  if (textarea.value) {
    textarea.value.style.height = 'auto';
    textarea.value.style.height = `${Math.min(textarea.value.scrollHeight, 168)}px`;
  }
  if (formError.value) formError.value = '';
}

function tombolEnter(event) {
  if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    if (bisaKirim.value) kirim(draft.value);
  }
}

function logout() {
  tutupMenu();
  emit('logout');
}

function bukaLogin() {
  tutupMenu();
  emit('login');
}

function esc(event) {
  if (event.key === 'Escape' && sidebarOpen.value) tutupMenu();
}

onMounted(() => {
  document.addEventListener('keydown', esc);
  if (!active.value) resetChat();
});

onBeforeUnmount(() => {
  document.removeEventListener('keydown', esc);
  window.clearInterval(intervalDetik);
  window.clearTimeout(timerKonfirmasi);
  if (pengendali) pengendali.abort();
});

defineExpose({ ask, percakapanBaru, focus: () => textarea.value?.focus() });
</script>

<template>
  <div class="h-screen h-[100dvh] overflow-hidden bg-light-surface flex">
    <div v-if="sidebarOpen" class="fixed inset-0 z-40 bg-light-on-surface/40 lg:hidden" aria-hidden="true" @click="tutupMenu"></div>

    <aside
      class="fixed inset-y-0 left-0 z-50 w-72 max-w-[85vw] shrink-0 bg-light-surface-container-low border-r border-light-outline-variant p-gutter-md flex flex-col justify-between transition-transform duration-surface-enter ease-surface-enter lg:static lg:z-auto lg:translate-x-0"
      :class="sidebarOpen ? 'translate-x-0' : '-translate-x-full'"
      aria-label="Navigasi AURA"
    >
      <div class="flex flex-col gap-gutter-lg min-h-0">
        <div class="flex items-center justify-between gap-gutter-sm">
          <button type="button" class="text-left rounded-DEFAULT focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-light-primary" @click="emit('welcome')">
            <BrandMark mark-size="w-10 h-10" />
          </button>
          <span class="flex items-center gap-gutter-xs">
            <button type="button" class="inline-flex items-center justify-center w-9 h-9 rounded-full text-light-on-surface-variant hover:bg-light-surface-container hover:text-light-primary" aria-label="Buka beranda" @click="emit('welcome')">
              <AppIcon name="home" :size="18" />
            </button>
            <button type="button" class="inline-flex lg:hidden items-center justify-center w-9 h-9 rounded-full text-light-on-surface-variant hover:bg-light-surface-container hover:text-light-primary" aria-label="Tutup navigasi" @click="tutupMenu">
              <AppIcon name="close" :size="18" />
            </button>
          </span>
        </div>

        <button type="button" :disabled="loading" class="w-full inline-flex items-center justify-center gap-gutter-sm px-gutter-lg py-3 rounded-full bg-light-primary text-light-on-primary shadow-sm hover:bg-light-primary-container disabled:opacity-60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-light-primary transition-colors duration-state-change" @click="percakapanBaru()">
          <AppIcon name="plus" :size="18" />
          <span class="font-label text-label-lg">Percakapan Baru</span>
        </button>

        <nav aria-label="Riwayat percakapan" class="flex flex-col gap-gutter-md min-h-0 overflow-y-auto pr-1">
          <p v-if="historyLoading && !terlihat.length" class="font-body text-body-sm text-light-on-surface-variant px-gutter-sm">Memuat riwayat…</p>
          <p v-else-if="historyError" class="font-body text-body-sm text-light-error px-gutter-sm">{{ historyError }}</p>
          <p v-else-if="!terlihat.length" class="font-body text-body-sm text-light-on-surface-variant px-gutter-sm">
            {{ isUser ? 'Belum ada percakapan tersimpan.' : 'Riwayat tamu tersedia selama halaman terbuka.' }}
          </p>

          <div v-for="grup in grupRiwayat" :key="grup.label" class="flex flex-col gap-gutter-xs">
            <span class="font-label text-label-sm text-light-on-surface-variant px-gutter-sm">{{ grup.label }}</span>
            <div
              v-for="item in grup.items"
              :key="item.id"
              class="group flex items-center gap-1 rounded-DEFAULT"
              :class="active === item ? 'bg-light-surface-variant text-light-primary' : 'text-light-on-surface-variant hover:bg-light-surface-container'"
            >
              <button
                type="button"
                class="min-w-0 flex-1 text-left px-gutter-sm py-2.5 rounded-DEFAULT flex items-center gap-gutter-sm"
                :aria-current="active === item ? 'page' : undefined"
                @click="pilihPercakapan(item)"
              >
                <AppIcon :name="active === item ? 'chat' : 'chat'" :size="16" class="shrink-0" />
                <span class="min-w-0 flex flex-col">
                  <span class="truncate font-label text-label-md" :class="active === item ? 'text-light-primary' : 'text-light-on-surface'">{{ item.title }}</span>
                  <span class="font-body text-[11px] text-light-on-surface-variant">{{ formatTanggal(item.updated) || 'Sesi ini' }}</span>
                </span>
              </button>
              <button
                type="button"
                class="shrink-0 mr-1 rounded-full px-1.5 py-1 font-label text-[10px] text-light-on-surface-variant sm:opacity-0 sm:group-hover:opacity-100 focus:opacity-100 hover:text-light-error"
                :class="confirmDelete === item.id ? 'opacity-100 text-light-error' : ''"
                :aria-label="confirmDelete === item.id ? `Konfirmasi hapus ${item.title}` : `Hapus ${item.title}`"
                :disabled="loading"
                @click.stop="hapusPercakapan(item)"
              >
                {{ confirmDelete === item.id ? 'Hapus?' : '' }}
                <AppIcon v-if="confirmDelete !== item.id" name="trash" :size="15" />
              </button>
            </div>
          </div>

          <button type="button" class="text-left px-gutter-sm py-2 font-label text-label-md text-light-on-surface-variant hover:text-light-primary rounded-DEFAULT" @click="emit('about')">
            Tentang Sistem
          </button>
        </nav>
      </div>

      <div class="rounded-md bg-light-surface-container-lowest border border-light-outline-variant p-gutter-md flex flex-col gap-gutter-sm mt-gutter-md shrink-0">
        <template v-if="isUser">
          <div class="flex items-center gap-gutter-sm min-w-0">
            <span class="w-9 h-9 rounded-full bg-light-surface-variant text-light-primary flex items-center justify-center shrink-0 font-label text-label-lg">
              {{ (user.nama || user.email || 'A').slice(0, 1).toUpperCase() }}
            </span>
            <span class="flex flex-col min-w-0">
              <span class="font-label text-label-lg text-light-on-surface truncate">{{ user.nama || 'Mahasiswa' }}</span>
              <span class="font-mono text-mono-sm text-light-on-surface-variant truncate">{{ user.email }}</span>
            </span>
          </div>
          <button type="button" class="w-full inline-flex items-center justify-center gap-gutter-xs py-2 px-gutter-sm rounded-full bg-light-surface-container-low border border-light-outline-variant font-label text-label-md text-light-primary hover:bg-light-surface-variant" @click="logout">
            <AppIcon name="logout" :size="15" />
            Keluar akun
          </button>
        </template>
        <template v-else>
          <div class="flex items-center gap-gutter-sm">
            <span class="w-9 h-9 rounded-full bg-light-surface-variant text-light-primary flex items-center justify-center shrink-0"><AppIcon name="person" :size="18" /></span>
            <span class="flex flex-col min-w-0">
              <span class="font-label text-label-lg text-light-on-surface">Mode Tamu</span>
              <span class="font-mono text-mono-sm text-light-on-surface-variant">Riwayat sementara</span>
            </span>
          </div>
          <button type="button" class="w-full py-2 px-gutter-sm rounded-full bg-light-surface-container-low border border-light-outline-variant font-label text-label-md text-light-primary hover:bg-light-surface-variant" @click="bukaLogin">
            Masuk Akun Mahasiswa
          </button>
        </template>
      </div>
    </aside>

    <div class="flex-1 flex flex-col min-w-0">
      <header class="shrink-0 bg-light-surface border-b border-light-outline-variant px-page-margin py-gutter-md flex items-center justify-between gap-gutter-md">
        <div class="flex items-center gap-gutter-sm min-w-0">
          <button type="button" class="lg:hidden inline-flex items-center justify-center w-10 h-10 rounded-full border border-light-outline-variant bg-light-surface-container-lowest text-light-on-surface hover:bg-light-surface-container-low" aria-label="Buka riwayat percakapan" :aria-expanded="sidebarOpen" @click="bukaMenu">
            <AppIcon name="menu" :size="19" />
          </button>
          <div class="lg:hidden w-9 h-9 rounded-full bg-light-surface-container-lowest border border-light-outline-variant p-1 flex items-center justify-center shrink-0">
            <img src="/img/logo_ai_uir.png" alt="AURA UIR" class="w-full h-full object-contain rounded-full" width="500" height="500" />
          </div>
          <div class="flex flex-col min-w-0">
            <h1 class="font-title text-title-md text-light-on-surface truncate">{{ judulAktif }}</h1>
            <div class="flex items-center gap-gutter-xs">
              <span class="w-2 h-2 rounded-full shrink-0" :class="statusBaik ? 'bg-accent-lime' : 'bg-accent-gold'" aria-hidden="true"></span>
              <span class="font-label text-label-sm text-light-on-surface-variant truncate">Basis pengetahuan resmi UIR · {{ statusChat }}</span>
            </div>
          </div>
        </div>
        <div class="flex items-center gap-gutter-sm shrink-0">
          <span class="hidden xl:inline-flex items-center rounded-full border border-light-outline-variant bg-light-surface-container-lowest px-gutter-sm py-1.5 font-mono text-mono-sm text-light-on-surface-variant max-w-[220px] truncate" :title="model">{{ model }}</span>
          <button type="button" class="inline-flex items-center gap-gutter-xs px-gutter-md py-2 rounded-full bg-light-surface-container-lowest border border-light-outline-variant font-label text-label-md text-light-on-surface hover:border-light-primary transition-colors duration-state-change" @click="emit('welcome')">
            <AppIcon name="arrow-left" :size="16" />
            <span class="hidden sm:inline">Beranda</span>
          </button>
          <button v-if="!isUser" type="button" class="inline-flex items-center gap-gutter-xs rounded-full bg-light-primary px-gutter-md py-2 font-label text-label-md text-light-on-primary hover:bg-light-primary-container" @click="bukaLogin">
            <AppIcon name="badge" :size="16" />
            <span class="hidden sm:inline">Masuk</span>
          </button>
        </div>
      </header>

      <main ref="thread" class="flex-1 overflow-y-auto px-page-margin py-gutter-xl" role="log" aria-live="polite" aria-relevant="additions">
        <div class="max-w-3xl mx-auto flex flex-col gap-gutter-lg pb-gutter-lg">
          <div class="flex items-start gap-gutter-md">
            <span class="w-10 h-10 rounded-full bg-light-surface-container-lowest border border-light-outline-variant p-1 shrink-0 shadow-sm">
              <img src="/img/logo_ai_uir.png" alt="AURA" class="w-full h-full object-contain rounded-full" width="500" height="500" />
            </span>
            <div class="flex flex-col gap-gutter-xs max-w-2xl">
              <div class="flex items-center gap-gutter-sm">
                <span class="font-label text-label-md text-light-primary">AURA</span>
                <span class="font-mono text-mono-sm text-light-on-surface-variant">Asisten AI UIR</span>
              </div>
              <div class="rounded-md bg-light-surface-container-lowest border border-light-outline-variant p-gutter-md shadow-sm">
                <p class="font-body text-body-lg text-light-on-surface text-pretty">
                  Assalamu'alaikum! Saya <strong>AURA</strong>, asisten virtual Universitas Islam Riau. Ada informasi akademik, PMB, atau layanan kampus yang bisa saya bantu hari ini?
                </p>
              </div>
            </div>
          </div>

          <div v-if="!active?.messages.length" class="flex flex-wrap items-center gap-gutter-sm pl-0 sm:pl-14">
            <button
              v-for="saran in SARAN"
              :key="saran"
              type="button"
              class="rounded-full border border-light-outline-variant bg-light-surface-container-low px-gutter-md py-1.5 font-label text-label-md text-light-on-surface hover:border-light-primary hover:bg-light-surface-variant transition-colors duration-state-change"
              @click="saranPertanyaan(saran)"
            >
              {{ saran }}
            </button>
          </div>

          <template v-for="(pesan, index) in active?.messages || []" :key="pesan.id">
            <div v-if="pesan.role === 'user'" class="flex items-start justify-end gap-gutter-md animate-fade-up">
              <div class="flex flex-col items-end gap-gutter-xs max-w-xl">
                <div class="rounded-md bg-light-primary text-light-on-primary px-gutter-lg py-gutter-md shadow-sm">
                  <p class="font-body text-body-lg text-pretty whitespace-pre-wrap">{{ pesan.text }}</p>
                </div>
                <span class="font-mono text-mono-sm text-light-on-surface-variant">{{ formatJam(pesan.time) }}</span>
              </div>
            </div>
            <div v-else class="flex items-start gap-gutter-md animate-fade-up">
              <span class="w-10 h-10 rounded-full bg-light-surface-container-lowest border border-light-outline-variant p-1 shrink-0 shadow-sm">
                <img src="/img/logo_ai_uir.png" alt="AURA" class="w-full h-full object-contain rounded-full" width="500" height="500" />
              </span>
              <div class="flex flex-col gap-gutter-xs max-w-2xl min-w-0 flex-1">
                <div class="flex items-center gap-gutter-sm">
                  <span class="font-label text-label-md text-light-primary">AURA</span>
                  <span class="font-mono text-mono-sm text-light-on-surface-variant">{{ index > 1 ? 'Lanjutan percakapan' : 'Asisten AI UIR' }}</span>
                </div>
                <RichAnswer
                  :text="pesan.text"
                  :message="pesan.message || ''"
                  :status="pesan.status || ''"
                  :ok="pesan.ok !== false"
                  :sources="pesan.sources || []"
                  :steps="pesan.steps"
                  :time="pesan.time || ''"
                  :performance="pesan.performance"
                  :question="pesan.question || ''"
                  :continued="Boolean(pesan.continued)"
                  @retry="retry"
                  @toast="emit('toast', $event)"
                />
              </div>
            </div>
          </template>

          <div v-if="loading" class="flex items-start gap-gutter-md">
            <span class="w-10 h-10 rounded-full bg-light-surface-container-lowest border border-light-outline-variant p-1 shrink-0 shadow-sm">
              <img src="/img/logo_ai_uir.png" alt="" class="w-full h-full object-contain rounded-full" width="500" height="500" />
            </span>
            <div class="rounded-md bg-light-surface-container-lowest border border-light-outline-variant px-gutter-md py-gutter-sm shadow-sm flex flex-wrap items-center gap-gutter-sm">
              <span class="h-4 w-4 animate-spin rounded-full border-2 border-light-primary/25 border-t-light-primary" aria-hidden="true"></span>
              <span class="font-body text-body-sm text-light-on-surface-variant">Mencari → membaca → memverifikasi → menyusun jawaban…</span>
              <span class="font-mono text-mono-sm text-light-on-surface-variant">{{ loadingElapsed.toFixed(1) }} dtk</span>
            </div>
          </div>
        </div>
      </main>

      <div class="shrink-0 bg-light-surface border-t border-light-outline-variant px-page-margin py-gutter-md">
        <div class="max-w-3xl mx-auto flex flex-col gap-gutter-sm">
          <form class="flex items-end gap-gutter-sm p-2 rounded-xl bg-light-surface-container-lowest border border-light-outline-variant shadow-sm focus-within:border-light-primary focus-within:ring-2 focus-within:ring-light-primary/20" @submit.prevent="bisaKirim && kirim(draft)">
            <label for="chat-input" class="sr-only">Tulis pertanyaan untuk AURA</label>
            <textarea
              id="chat-input"
              ref="textarea"
              v-model="draft"
              rows="1"
              maxlength="2000"
              placeholder="Tanyakan seputar UIR..."
              class="flex-1 resize-none border-0 bg-transparent px-gutter-sm py-2.5 font-body text-body-lg text-light-on-surface placeholder:text-light-on-surface-variant focus:ring-0 focus:outline-none max-h-44"
              :aria-invalid="Boolean(formError)"
              @input="saatInput"
              @keydown="tombolEnter"
            ></textarea>
            <button
              type="submit"
              :disabled="!bisaKirim"
              class="inline-flex items-center justify-center w-10 h-10 rounded-full bg-light-primary text-light-on-primary hover:bg-light-primary-container disabled:opacity-50 disabled:cursor-not-allowed focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-light-primary transition-colors duration-state-change shrink-0"
              :aria-label="loading ? 'Memproses pertanyaan' : 'Kirim pertanyaan'"
            >
              <span v-if="loading" class="h-4 w-4 animate-spin rounded-full border-2 border-light-on-primary/40 border-t-light-on-primary" aria-hidden="true"></span>
              <AppIcon v-else name="arrow-up" :size="19" />
            </button>
          </form>
          <div class="flex items-start justify-between gap-gutter-sm">
            <p v-if="formError" role="alert" class="font-body text-body-sm text-light-error">{{ formError }}</p>
            <p v-else class="font-body text-body-sm text-light-on-surface-variant">
              AURA membantu navigasi informasi kampus UIR. Untuk data resmi pribadi, cek selalu portal <span class="font-mono text-mono-sm text-light-primary">sikad.uir.ac.id</span>.
            </p>
            <span class="hidden sm:inline font-mono text-mono-sm text-light-on-surface-variant shrink-0">{{ draft.length }}/2000</span>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>
