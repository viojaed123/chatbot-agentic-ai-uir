<script setup>
import { computed, ref } from 'vue';
import AppIcon from './AppIcon.vue';
import BrandMark from './BrandMark.vue';

const props = defineProps({
  busy: { type: Boolean, default: false },
  error: { type: String, default: '' },
});
const emit = defineEmits(['submit', 'guest', 'back', 'clear-error']);

const mode = ref('login');
const email = ref('');
const password = ref('');
const nama = ref('');
const galatLokal = ref('');

const judul = computed(() => (mode.value === 'login' ? 'Masuk ke akun AURA' : 'Buat akun AURA'));
const tombol = computed(() => (mode.value === 'login' ? 'Masuk' : 'Daftar & mulai'));
const pesanGalat = computed(() => galatLokal.value || props.error);

function gantiMode(baru) {
  if (mode.value === baru) return;
  mode.value = baru;
  galatLokal.value = '';
  emit('clear-error');
}

function kirim() {
  galatLokal.value = '';
  emit('clear-error');
  const emailBersih = email.value.trim().toLowerCase();
  if (!emailBersih || !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(emailBersih)) {
    galatLokal.value = 'Masukkan alamat email yang valid.';
    return;
  }
  if (password.value.length < 8) {
    galatLokal.value = 'Kata sandi minimal 8 karakter.';
    return;
  }
  emit('submit', {
    mode: mode.value,
    email: emailBersih,
    password: password.value,
    nama: nama.value.trim(),
  });
}
</script>

<template>
  <div class="min-h-screen bg-light-surface flex flex-col">
    <header class="border-b border-light-outline-variant bg-light-surface/95 backdrop-blur">
      <div class="max-w-6xl mx-auto px-page-margin py-gutter-md flex items-center justify-between gap-gutter-md">
        <button type="button" class="text-left rounded-DEFAULT focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-light-primary" @click="emit('back')">
          <BrandMark tagline="UIR AI Assistant" mark-size="w-10 h-10" />
        </button>
        <button type="button" class="inline-flex items-center gap-gutter-xs font-label text-label-md text-light-on-surface-variant hover:text-light-primary" @click="emit('back')">
          <AppIcon name="arrow-left" :size="16" />
          Kembali ke beranda
        </button>
      </div>
    </header>

    <main class="flex-1 max-w-6xl w-full mx-auto px-page-margin py-gutter-xl md:py-section grid lg:grid-cols-2 gap-gutter-lg items-stretch">
      <section class="rounded-xl bg-light-primary text-light-on-primary p-gutter-lg md:p-gutter-xl flex flex-col justify-between gap-gutter-xl overflow-hidden relative">
        <div class="absolute -right-16 -top-20 w-64 h-64 rounded-full bg-light-on-primary/5" aria-hidden="true"></div>
        <div class="absolute -left-20 bottom-8 w-72 h-72 rounded-full bg-accent-lime/10" aria-hidden="true"></div>
        <div class="relative flex flex-col gap-gutter-md">
          <span class="inline-flex w-fit items-center gap-gutter-sm rounded-full border border-light-on-primary/25 px-gutter-md py-1.5 font-label text-label-md text-light-on-primary">
            <span class="w-2 h-2 rounded-full bg-accent-lime" aria-hidden="true"></span>
            Akun AURA · Riwayat tersimpan
          </span>
          <h1 class="font-display text-display-md-mobile md:text-display-md text-light-on-primary text-balance">
            Satu akun, riwayat belajar yang tidak hilang.
          </h1>
          <p class="font-body text-body-lg text-light-on-primary/90 max-w-prose text-pretty">
            Masuk untuk menyimpan percakapan, membuka kembali jawaban lama, dan melanjutkan pertanyaan dari perangkat mana pun.
          </p>
        </div>
        <div class="relative flex flex-col gap-gutter-md">
          <div class="flex items-start gap-gutter-md">
            <span class="rounded-full bg-light-on-primary/10 p-2 shrink-0"><AppIcon name="chat" :size="18" /></span>
            <span class="flex flex-col gap-gutter-xs">
              <span class="font-title text-title-md text-light-on-primary">Riwayat per akun</span>
              <span class="font-body text-body-sm text-light-on-primary/80">Percakapan dipisahkan untuk setiap akun dan disimpan di server.</span>
            </span>
          </div>
          <div class="flex items-start gap-gutter-md">
            <span class="rounded-full bg-light-on-primary/10 p-2 shrink-0"><AppIcon name="shield" :size="18" /></span>
            <span class="flex flex-col gap-gutter-xs">
              <span class="font-title text-title-md text-light-on-primary">Bukan kredensial Sikad</span>
              <span class="font-body text-body-sm text-light-on-primary/80">Akun ini khusus AURA. Jangan gunakan kata sandi portal akademik UIR.</span>
            </span>
          </div>
        </div>
        <p class="relative font-body text-body-sm text-light-on-primary/65">
          Dengan masuk, Anda menyetujui bahwa riwayat percakapan disimpan untuk akun ini.
        </p>
      </section>

      <section class="rounded-xl bg-light-surface-container-lowest border border-light-outline-variant p-gutter-lg md:p-gutter-xl flex flex-col gap-gutter-lg shadow-soft">
        <div class="flex flex-col gap-gutter-xs">
          <h2 class="font-headline text-headline-md text-light-on-surface">{{ judul }}</h2>
          <p class="font-body text-body-sm text-light-on-surface-variant">
            {{ mode === 'login' ? 'Gunakan email dan kata sandi akun AURA Anda.' : 'Daftar dengan email aktif dan kata sandi minimal 8 karakter.' }}
          </p>
        </div>

        <div role="tablist" aria-label="Pilihan akun" class="inline-flex w-fit items-center gap-gutter-xs p-1.5 rounded-full bg-light-surface-container-low border border-light-outline-variant">
          <button
            type="button"
            role="tab"
            :aria-selected="mode === 'login'"
            class="px-gutter-md py-2 rounded-full font-label text-label-md transition-colors duration-state-change"
            :class="mode === 'login' ? 'bg-light-primary text-light-on-primary shadow-sm' : 'text-light-on-surface-variant hover:text-light-on-surface'"
            @click="gantiMode('login')"
          >
            Masuk
          </button>
          <button
            type="button"
            role="tab"
            :aria-selected="mode === 'register'"
            class="px-gutter-md py-2 rounded-full font-label text-label-md transition-colors duration-state-change"
            :class="mode === 'register' ? 'bg-light-primary text-light-on-primary shadow-sm' : 'text-light-on-surface-variant hover:text-light-on-surface'"
            @click="gantiMode('register')"
          >
            Daftar
          </button>
        </div>

        <form class="flex flex-col gap-gutter-md" novalidate @submit.prevent="kirim">
          <label v-if="mode === 'register'" class="flex flex-col gap-gutter-xs">
            <span class="font-label text-label-md text-light-on-surface">Nama lengkap</span>
            <input
              v-model="nama"
              type="text"
              autocomplete="name"
              maxlength="120"
              placeholder="Nama mahasiswa"
              class="w-full rounded-DEFAULT border border-light-outline-variant bg-light-surface-container-lowest px-gutter-md py-3 font-body text-body-md text-light-on-surface placeholder:text-light-on-surface-variant focus:border-light-primary focus:ring-2 focus:ring-light-primary/20 focus:outline-none"
              @input="emit('clear-error')"
            />
          </label>

          <label class="flex flex-col gap-gutter-xs">
            <span class="font-label text-label-md text-light-on-surface">Email</span>
            <span class="relative">
              <AppIcon name="mail" :size="17" class="absolute left-gutter-md top-1/2 -translate-y-1/2 text-light-on-surface-variant" />
              <input
                v-model="email"
                type="email"
                autocomplete="email"
                required
                placeholder="nama@contoh.com"
                class="w-full rounded-DEFAULT border border-light-outline-variant bg-light-surface-container-lowest pl-10 pr-gutter-md py-3 font-body text-body-md text-light-on-surface placeholder:text-light-on-surface-variant focus:border-light-primary focus:ring-2 focus:ring-light-primary/20 focus:outline-none"
                @input="emit('clear-error')"
              />
            </span>
          </label>

          <label class="flex flex-col gap-gutter-xs">
            <span class="font-label text-label-md text-light-on-surface">Kata sandi</span>
            <span class="relative">
              <AppIcon name="lock" :size="17" class="absolute left-gutter-md top-1/2 -translate-y-1/2 text-light-on-surface-variant" />
              <input
                v-model="password"
                type="password"
                :autocomplete="mode === 'login' ? 'current-password' : 'new-password'"
                required
                minlength="8"
                maxlength="128"
                placeholder="Minimal 8 karakter"
                class="w-full rounded-DEFAULT border border-light-outline-variant bg-light-surface-container-lowest pl-10 pr-gutter-md py-3 font-body text-body-md text-light-on-surface placeholder:text-light-on-surface-variant focus:border-light-primary focus:ring-2 focus:ring-light-primary/20 focus:outline-none"
                @input="emit('clear-error')"
              />
            </span>
          </label>

          <p v-if="pesanGalat" role="alert" class="rounded-DEFAULT border border-light-error/30 bg-light-error-container px-gutter-md py-2.5 font-body text-body-sm text-light-on-error-container">
            {{ pesanGalat }}
          </p>

          <button
            type="submit"
            :disabled="busy"
            class="mt-gutter-xs inline-flex items-center justify-center gap-gutter-sm rounded-full bg-light-primary px-gutter-lg py-3 font-label text-label-lg text-light-on-primary hover:bg-light-primary-container disabled:opacity-60 disabled:cursor-wait transition-colors duration-state-change"
          >
            <span v-if="busy" class="h-4 w-4 animate-spin rounded-full border-2 border-light-on-primary/40 border-t-light-on-primary" aria-hidden="true"></span>
            <AppIcon v-else name="badge" :size="18" />
            {{ busy ? 'Memproses…' : tombol }}
          </button>
        </form>

        <div class="border-t border-light-outline-variant pt-gutter-md flex flex-col gap-gutter-sm">
          <button type="button" class="inline-flex items-center justify-center gap-gutter-sm rounded-full px-gutter-lg py-2.5 font-label text-label-md text-light-primary hover:bg-light-surface-container-low transition-colors duration-state-change" @click="emit('guest')">
            <AppIcon name="arrow-right" :size="16" />
            Lanjut sebagai tamu
          </button>
          <p class="text-center font-body text-body-sm text-light-on-surface-variant">
            Tamu tetap bisa bertanya, tetapi riwayat tidak disimpan setelah halaman ditutup.
          </p>
        </div>
      </section>
    </main>
  </div>
</template>
