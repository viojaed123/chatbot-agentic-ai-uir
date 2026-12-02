<script setup>
import { computed } from 'vue';
import AppIcon from './AppIcon.vue';
import BrandMark from './BrandMark.vue';

const props = defineProps({
  health: { type: Object, default: null },
});
const emit = defineEmits(['back', 'chat', 'login']);

const model = computed(() => props.health?.model_api || props.health?.model || 'deepseek-v4.1-flash:free');
const runtime = computed(() => props.health?.agent_runtime === 'internal' ? 'Orkestrator internal' : 'Hermes Agent Runtime');
const penyedia = computed(() => {
  const nilai = String(props.health?.penyedia || '').toLowerCase();
  if (nilai === 'ollama') return 'Ollama lokal';
  if (nilai === 'tokenharbor') return 'TokenHarbor';
  return 'DeepSeek';
});

const fakta = computed(() => [
  {
    judul: 'Sumber informasi',
    isi: 'Halaman publik pada domain uir.ac.id. Tautan diperiksa ulang oleh backend sebelum ditampilkan.',
    ikon: 'globe',
  },
  {
    judul: 'Penalaran agen',
    isi: `${penyedia.value} melalui ${runtime.value}, memakai model ${model.value}.`,
    ikon: 'spark',
  },
  {
    judul: 'Verifikasi jawaban',
    isi: 'Jawaban hanya disajikan bila bagian yang diklaim memiliki bukti dari halaman yang benar-benar dibaca.',
    ikon: 'verified',
  },
  {
    judul: 'Batas langkah',
    isi: 'Agen berhenti paling lambat setelah lima langkah pencarian dan pembacaan.',
    ikon: 'shield',
  },
  {
    judul: 'Cache halaman',
    isi: 'Konten halaman disimpan sementara selama 24 jam agar pembacaan berulang lebih hemat.',
    ikon: 'schedule',
  },
  {
    judul: 'Riwayat percakapan',
    isi: 'Tamu memakai sesi sementara di memori server. Akun AURA menyimpan riwayat secara terpisah di database.',
    ikon: 'book',
  },
]);
</script>

<template>
  <div class="min-h-screen bg-light-surface flex flex-col">
    <header class="border-b border-light-outline-variant bg-light-surface/95 backdrop-blur">
      <div class="max-w-6xl mx-auto px-page-margin py-gutter-md flex items-center justify-between gap-gutter-md">
        <button type="button" class="text-left rounded-DEFAULT focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-light-primary" @click="emit('back')">
          <BrandMark tagline="UIR AI Assistant" mark-size="w-10 h-10" />
        </button>
        <div class="flex items-center gap-gutter-sm">
          <button type="button" class="hidden sm:inline-flex items-center gap-gutter-xs rounded-full border border-light-outline-variant px-gutter-md py-2 font-label text-label-md text-light-on-surface hover:border-light-primary" @click="emit('back')">
            <AppIcon name="arrow-left" :size="16" />
            Beranda
          </button>
          <button type="button" class="inline-flex items-center gap-gutter-sm rounded-full bg-light-primary px-gutter-lg py-2.5 font-label text-label-lg text-light-on-primary hover:bg-light-primary-container" @click="emit('chat')">
            <AppIcon name="chat" :size="17" />
            Buka Chat
          </button>
        </div>
      </div>
    </header>

    <main class="flex-1">
      <section class="max-w-5xl mx-auto px-page-margin pt-gutter-xl md:pt-section pb-gutter-xl">
        <div class="flex flex-col gap-gutter-md max-w-3xl">
          <span class="inline-flex w-fit items-center gap-gutter-sm rounded-full bg-light-surface-container-low border border-light-outline-variant px-gutter-md py-1.5 font-label text-label-md text-light-primary">
            <span class="w-2 h-2 rounded-full bg-accent-lime" aria-hidden="true"></span>
            Tentang AURA UIR
          </span>
          <h1 class="font-display text-display-md-mobile md:text-display-md text-light-on-surface text-balance">
            Jawaban kampus yang bisa ditelusuri.
          </h1>
          <p class="font-body text-body-lg text-light-on-surface-variant text-pretty">
            AURA menjawab pertanyaan publik tentang Universitas Islam Riau sambil mempertahankan jejak bukti untuk setiap jawaban. Sistem bersifat read-only dan hanya membaca halaman publik pada domain uir.ac.id.
          </p>
        </div>
      </section>

      <section class="max-w-6xl mx-auto px-page-margin pb-section">
        <div class="grid md:grid-cols-2 lg:grid-cols-3 gap-gutter-md">
          <article v-for="item in fakta" :key="item.judul" class="rounded-md border border-light-outline-variant bg-light-surface-container-lowest p-gutter-lg flex flex-col gap-gutter-sm">
            <span class="w-fit rounded-DEFAULT bg-light-surface-variant p-2 text-light-primary"><AppIcon :name="item.ikon" :size="19" /></span>
            <h2 class="font-title text-title-md text-light-on-surface">{{ item.judul }}</h2>
            <p class="font-body text-body-md text-light-on-surface-variant text-pretty">{{ item.isi }}</p>
          </article>
        </div>
      </section>

      <section class="max-w-6xl mx-auto px-page-margin pb-section">
        <div class="rounded-xl bg-light-primary text-light-on-primary p-gutter-lg md:p-gutter-xl flex flex-col lg:flex-row lg:items-center justify-between gap-gutter-lg">
          <div class="flex flex-col gap-gutter-sm max-w-2xl">
            <h2 class="font-display text-headline-lg text-light-on-primary text-balance">Mulai dengan tamu atau simpan riwayat dengan akun.</h2>
            <p class="font-body text-body-md text-light-on-primary/85 text-pretty">
              Informasi resmi pribadi tetap harus diperiksa melalui portal kampus. AURA tidak mengakses sistem akademik yang memerlukan autentikasi.
            </p>
          </div>
          <div class="flex flex-wrap gap-gutter-sm shrink-0">
            <button type="button" class="rounded-full bg-light-surface-container-lowest px-gutter-lg py-3 font-label text-label-lg text-light-primary hover:bg-light-surface-variant" @click="emit('chat')">Mulai Percakapan</button>
            <button type="button" class="rounded-full border border-light-on-primary/40 px-gutter-lg py-3 font-label text-label-lg text-light-on-primary hover:bg-light-primary-container" @click="emit('login')">Masuk Akun</button>
          </div>
        </div>
      </section>
    </main>

    <footer class="border-t border-light-outline-variant bg-light-surface-container-low">
      <div class="max-w-6xl mx-auto px-page-margin py-gutter-lg flex flex-col sm:flex-row items-start sm:items-center justify-between gap-gutter-sm">
        <span class="font-body text-body-sm text-light-on-surface-variant">AURA — UIR AI Assistant</span>
        <span class="font-body text-body-sm text-light-on-surface-variant">© 2026 Universitas Islam Riau</span>
      </div>
    </footer>
  </div>
</template>
