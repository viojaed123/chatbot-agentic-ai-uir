<script setup>
import { nextTick, onBeforeUnmount, onMounted, ref } from 'vue';
import { api } from './lib/api';
import AboutView from './components/AboutView.vue';
import AppIcon from './components/AppIcon.vue';
import BrandMark from './components/BrandMark.vue';
import ChatView from './components/ChatView.vue';
import LoginView from './components/LoginView.vue';
import WelcomeView from './components/WelcomeView.vue';

const view = ref('welcome');
const user = ref(null);
const authReady = ref(false);
const health = ref(null);
const loginBusy = ref(false);
const loginError = ref('');
const toasts = ref([]);
const chat = ref(null);
let nomorToast = 0;

const rute = ['welcome', 'chat', 'login', 'about'];

function dariHash() {
  const nilai = window.location.hash.replace(/^#\/?/, '').split('?')[0];
  return rute.includes(nilai) ? nilai : 'welcome';
}

function keRute(nama, ganti = false) {
  if (!rute.includes(nama)) nama = 'welcome';
  if (view.value !== nama) view.value = nama;
  const hash = nama === 'welcome' ? '' : `#/${nama}`;
  if (window.location.hash !== hash) {
    if (ganti) window.history.replaceState(null, '', hash || window.location.pathname);
    else window.location.hash = hash;
  }
}

function aturRute() {
  view.value = dariHash();
}

async function muatStatus() {
  try {
    health.value = await api.health();
  } catch {
    health.value = { ok: false, model_tersedia: false, pesan: 'Status layanan tidak diketahui.' };
  }
}

async function muatAkun() {
  try {
    const data = await api.me();
    user.value = data.pengguna || null;
  } catch (error) {
    user.value = null;
    if (error.status !== 401) {
      tampilkanToast('Status akun tidak dapat diperiksa.');
    }
  } finally {
    authReady.value = true;
  }
}

function tampilkanToast(pesan) {
  if (!pesan) return;
  const id = ++nomorToast;
  toasts.value.push({ id, pesan });
  window.setTimeout(() => {
    toasts.value = toasts.value.filter((item) => item.id !== id);
  }, 3400);
}

function bukaLogin() {
  loginError.value = '';
  keRute('login');
}

function bukaChat() {
  keRute('chat');
  nextTick(() => chat.value?.focus());
}

function mulaiDenganPrompt(teks) {
  keRute('chat');
  nextTick(() => chat.value?.ask(teks, true));
}

function selesaiLogin() {
  loginError.value = '';
}

async function kirimLogin(payload) {
  if (loginBusy.value) return;
  loginBusy.value = true;
  loginError.value = '';
  try {
    const data = payload.mode === 'register'
      ? await api.register(payload.email, payload.password, payload.nama)
      : await api.login(payload.email, payload.password);
    user.value = data.pengguna || null;
    tampilkanToast(payload.mode === 'register' ? 'Akun dibuat. Selamat datang.' : 'Berhasil masuk.');
    keRute('chat');
    nextTick(() => chat.value?.focus());
  } catch (error) {
    loginError.value = error.message || 'Gagal masuk. Silakan coba lagi.';
    if (error.status === 401) loginError.value = 'Email atau kata sandi salah.';
  } finally {
    loginBusy.value = false;
  }
}

async function keluar() {
  try {
    await api.logout();
  } catch {
    // Cookie tetap dihapus di klien oleh browser saat sesi tidak valid.
  }
  user.value = null;
  tampilkanToast('Berhasil keluar dari akun.');
  keRute('welcome');
}

function sesiBerakhir(pesan) {
  user.value = null;
  loginError.value = '';
  tampilkanToast(pesan || 'Sesi akun berakhir. Silakan masuk kembali.');
  keRute('login');
}

function statusChat(data) {
  if (!data || data.ok !== true) return;
  const rinci = data.detail_model && typeof data.detail_model === 'object' ? data.detail_model : null;
  if (!rinci || rinci.agent !== 'hermes') return;
  const model = typeof rinci.model === 'string' ? rinci.model.trim() : '';
  const statusRun = String(rinci.status || '').toLowerCase();
  // Jawaban yang diselamatkan saat batas langkah tetap berasal dari model yang
  // sudah diverifikasi (backend hanya menyelamatkan bila model cocok dan ada
  // bukti terbaca). Tanpa ini, banner tetap "Memeriksa layanan" padahal model
  // sudah terbukti aktif.
  const diselamatkan = data.status === 'batas_langkah_tercapai';
  if (!model || (statusRun !== 'completed' && !diselamatkan)) return;
  health.value = {
    ...(health.value || {}),
    ok: true,
    model_tersedia: true,
    model_api: model,
    penyedia: rinci.provider || health.value?.penyedia,
  };
}

onMounted(() => {
  view.value = dariHash();
  window.addEventListener('hashchange', aturRute);
  muatStatus();
  muatAkun();
});

onBeforeUnmount(() => {
  window.removeEventListener('hashchange', aturRute);
});
</script>

<template>
  <div v-if="!authReady" class="min-h-screen bg-light-surface flex flex-col items-center justify-center gap-gutter-md px-page-margin">
    <BrandMark mark-size="w-16 h-16" stacked />
    <div class="flex items-center gap-gutter-sm font-body text-body-sm text-light-on-surface-variant">
      <span class="h-4 w-4 animate-spin rounded-full border-2 border-light-primary/25 border-t-light-primary" aria-hidden="true"></span>
      Menyiapkan AURA…
    </div>
  </div>

  <template v-else>
    <WelcomeView
      v-show="view === 'welcome'"
      :user="user"
      :health="health"
      @ask="mulaiDenganPrompt"
      @login="bukaLogin"
      @chat="bukaChat"
      @about="keRute('about')"
    />

    <ChatView
      v-show="view === 'chat'"
      ref="chat"
      :user="user"
      :auth-ready="authReady"
      :health="health"
      :visible="view === 'chat'"
      @login="bukaLogin"
      @logout="keluar"
      @welcome="keRute('welcome')"
      @about="keRute('about')"
      @toast="tampilkanToast"
      @chat-status="statusChat"
      @auth-expired="sesiBerakhir"
    />

    <LoginView
      v-show="view === 'login'"
      :busy="loginBusy"
      :error="loginError"
      @submit="kirimLogin"
      @guest="bukaChat"
      @back="keRute('welcome')"
      @clear-error="selesaiLogin"
    />

    <AboutView
      v-show="view === 'about'"
      :health="health"
      @back="keRute('welcome')"
      @chat="bukaChat"
      @login="bukaLogin"
    />

    <div class="fixed inset-x-0 bottom-4 z-[70] flex flex-col items-center gap-gutter-sm pointer-events-none px-gutter-md" aria-live="polite">
      <div
        v-for="toast in toasts"
        :key="toast.id"
        class="pointer-events-auto flex items-center gap-gutter-sm rounded-full border border-light-outline-variant bg-light-inverse-surface px-gutter-md py-2.5 font-body text-body-sm text-light-inverse-on-surface shadow-lift"
      >
        <AppIcon name="check" :size="16" class="text-accent-lime" />
        {{ toast.pesan }}
      </div>
    </div>
  </template>
</template>
