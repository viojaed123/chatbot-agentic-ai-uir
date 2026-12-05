<script setup>
import { computed, onMounted, ref, watch } from 'vue';
import AppIcon from './AppIcon.vue';
import {
  STATUS_LABEL,
  formatDetik,
  formatJam,
  infoTampilan,
  renderRich,
  statusKind,
  urlSumberValid,
} from '../lib/format';

const props = defineProps({
  text: { type: String, default: '' },
  message: { type: String, default: '' },
  status: { type: String, default: '' },
  ok: { type: Boolean, default: true },
  sources: { type: Array, default: () => [] },
  steps: { type: [Number, String], default: null },
  time: { type: String, default: '' },
  performance: { type: Object, default: null },
  question: { type: String, default: '' },
  continued: { type: Boolean, default: false },
});

const emit = defineEmits(['retry', 'toast']);
const prose = ref(null);
const copied = ref(false);

const displayText = computed(() => (
  typeof props.text === 'string' && props.text.trim()
    ? props.text
    : (props.message || 'Jawaban tidak tersedia.')
));
const kind = computed(() => statusKind(props.status, props.ok));
const rejected = computed(() => kind.value === 'rejected');
const failed = computed(() => kind.value === 'error');
const statusText = computed(() => STATUS_LABEL[props.status] || 'Jawaban tidak tersedia');
const info = computed(() => infoTampilan(props.question, props.continued));

const sourceItems = computed(() => props.sources
  .map((item) => {
    const url = urlSumberValid(item && item.url);
    if (!url) return null;
    return {
      href: url.href,
      title: typeof item.judul === 'string' && item.judul.trim()
        ? item.judul.trim()
        : 'Sumber',
      host: url.hostname,
      path: `${url.pathname}${url.search}`,
      badge: failed.value ? 'Ditemukan' : 'Terverifikasi',
    };
  })
  .filter(Boolean));

const perfRows = computed(() => {
  const perf = props.performance;
  if (!perf || typeof perf !== 'object') return [];
  const rows = [
    `Total: ${formatDetik(perf.total_detik)} detik`,
    `Panggilan model: ${Number(perf.panggilan_model) || 0}`,
    `Langkah agen: ${Number(perf.langkah) || 0}`,
  ];
  if (perf.cache && typeof perf.cache === 'object') {
    rows.push(`Cache: ${Number(perf.cache.hit) || 0} hit / ${Number(perf.cache.miss) || 0} miss`);
  }
  if (Array.isArray(perf.paling_lambat)) {
    perf.paling_lambat.forEach((tahap) => {
      if (tahap && tahap.nama) {
        rows.push(`${tahap.nama}: ${formatDetik(tahap.total_detik)} detik (${Number(tahap.jumlah) || 0}x)`);
      }
    });
  }
  if (perf.token && typeof perf.token === 'object') {
    rows.push(`Token: ${Number(perf.token.total) || 0} (prompt ${Number(perf.token.prompt) || 0}, jawaban ${Number(perf.token.completion) || 0})`);
  }
  if (perf.api && typeof perf.api === 'object') {
    rows.push(`Penyedia API: ${perf.api.penyedia || '-'}`);
    rows.push(`Model API: ${perf.api.model || '-'} (${Number(perf.api.panggilan) || 0} panggilan)`);
    if (Number.isFinite(Number(perf.api.biaya_estimasi_usd))) {
      rows.push(`Estimasi biaya: $${Number(perf.api.biaya_estimasi_usd).toFixed(6)}`);
    }
  }
  return rows;
});

function gambar() {
  renderRich(prose.value, displayText.value, {
    judul: info.value.judul,
    tonjolkanAngka: info.value.jenis === 'jumlah',
  });
}

onMounted(gambar);
watch(
  () => [displayText.value, info.value.judul, info.value.jenis],
  gambar,
  { flush: 'post' },
);

async function salin() {
  const teks = displayText.value;
  let berhasil = false;
  if (navigator.clipboard && window.isSecureContext) {
    try {
      await navigator.clipboard.writeText(teks);
      berhasil = true;
    } catch {
      berhasil = false;
    }
  }
  if (!berhasil) {
    const sementara = document.createElement('textarea');
    sementara.value = teks;
    sementara.setAttribute('readonly', '');
    sementara.style.position = 'fixed';
    sementara.style.opacity = '0';
    document.body.appendChild(sementara);
    sementara.select();
    try {
      berhasil = document.execCommand('copy');
    } catch {
      berhasil = false;
    }
    sementara.remove();
  }
  emit('toast', berhasil ? 'Jawaban disalin.' : 'Gagal menyalin jawaban.');
  if (berhasil) {
    copied.value = true;
    window.setTimeout(() => { copied.value = false; }, 1800);
  }
}
</script>

<template>
  <article
    class="rounded-md border p-gutter-md sm:p-gutter-lg shadow-sm flex flex-col gap-gutter-md"
    :class="rejected
      ? 'bg-[#FFFDF3] border-accent-gold/50'
      : (failed ? 'bg-light-error-container/30 border-light-error/30' : 'bg-light-surface-container-lowest border-light-outline-variant')"
  >
    <div class="flex items-center justify-between gap-gutter-md">
      <span
        class="inline-flex items-center gap-gutter-xs rounded-full px-gutter-sm py-1 font-label text-label-sm"
        :class="rejected
          ? 'bg-accent-gold/15 text-light-tertiary'
          : (failed ? 'bg-light-error-container text-light-error' : 'bg-light-secondary-container/40 text-light-secondary')"
      >
        <span
          class="w-1.5 h-1.5 rounded-full"
          :class="rejected ? 'bg-accent-gold' : (failed ? 'bg-light-error' : 'bg-accent-lime')"
        ></span>
        {{ statusText }}
      </span>
      <span class="font-mono text-mono-sm text-light-on-surface-variant">{{ formatJam(time) }}</span>
    </div>

    <div ref="prose" class="answer-prose"></div>

    <div v-if="sourceItems.length || rejected || failed" class="pt-gutter-md border-t border-light-outline-variant">
      <h3 class="font-label text-label-md text-light-on-surface mb-gutter-sm">
        {{ failed ? 'Halaman ditemukan (belum diverifikasi untuk jawaban)' : (rejected ? 'Sumber terverifikasi' : 'Sumber terverifikasi') }}
      </h3>
      <ul v-if="sourceItems.length" class="grid gap-gutter-sm">
        <li v-for="item in sourceItems" :key="item.href">
          <a
            :href="item.href"
            target="_blank"
            rel="noopener noreferrer"
            class="group flex flex-col gap-gutter-xs rounded-DEFAULT border border-light-outline-variant bg-light-surface-container-low p-gutter-sm hover:border-light-primary transition-colors duration-state-change ease-state-change"
          >
            <span class="flex items-center justify-between gap-gutter-sm">
              <span class="font-label text-label-md text-light-on-surface group-hover:text-light-primary">{{ item.title }}</span>
              <span class="shrink-0 rounded-full bg-light-surface-container-lowest px-2 py-0.5 font-label text-[10px] text-light-on-surface-variant border border-light-outline-variant">{{ item.badge }}</span>
            </span>
            <span class="flex items-center gap-gutter-xs font-mono text-mono-sm text-light-on-surface-variant">
              <AppIcon name="link" :size="13" />
              <span class="truncate">{{ item.host }}{{ item.path }}</span>
            </span>
          </a>
        </li>
      </ul>
      <p v-else class="font-body text-body-sm text-light-on-surface-variant">
        {{ rejected ? 'Tidak ada sumber terverifikasi untuk jawaban ini.' : 'Sumber tidak tersedia.' }}
      </p>
    </div>

    <div class="flex flex-wrap items-center gap-gutter-sm pt-gutter-xs">
      <button
        type="button"
        class="inline-flex items-center gap-gutter-xs rounded-full border border-light-outline-variant bg-light-surface-container-low px-gutter-sm py-1.5 font-label text-label-md text-light-on-surface-variant hover:text-light-primary hover:border-light-primary transition-colors duration-state-change ease-state-change"
        @click="salin"
      >
        <AppIcon :name="copied ? 'check' : 'copy'" :size="14" />
        {{ copied ? 'Tersalin' : 'Salin' }}
      </button>
      <button
        v-if="failed && question"
        type="button"
        class="inline-flex items-center gap-gutter-xs rounded-full border border-light-outline-variant bg-light-surface-container-low px-gutter-sm py-1.5 font-label text-label-md text-light-on-surface-variant hover:text-light-primary hover:border-light-primary transition-colors duration-state-change ease-state-change"
        @click="emit('retry', question)"
      >
        <AppIcon name="refresh" :size="14" />
        Coba lagi
      </button>
      <span v-if="steps !== null && steps !== undefined" class="font-body text-body-sm text-light-on-surface-variant">
        {{ Number(steps) || 0 }} langkah
      </span>
      <details v-if="perfRows.length" class="group relative">
        <summary class="cursor-pointer list-none rounded-full px-gutter-sm py-1.5 font-body text-body-sm text-light-on-surface-variant hover:text-light-primary">
          Detail proses · {{ formatDetik(performance?.total_detik) }} dtk
        </summary>
        <div class="absolute bottom-full left-0 z-20 mb-1 w-72 max-w-[78vw] rounded-DEFAULT border border-light-outline-variant bg-light-surface-container-lowest p-gutter-sm shadow-lift">
          <div v-for="row in perfRows" :key="row" class="font-mono text-mono-sm text-light-on-surface-variant py-0.5">{{ row }}</div>
        </div>
      </details>
    </div>
  </article>
</template>
