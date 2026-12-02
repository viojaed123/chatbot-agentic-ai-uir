<script setup>
import { computed, ref } from 'vue';
import AppIcon from './AppIcon.vue';
import BrandMark from './BrandMark.vue';

const props = defineProps({
  user: { type: Object, default: null },
  health: { type: Object, default: null },
});
const emit = defineEmits(['ask', 'login', 'chat', 'about']);

const prompt = ref('');
const activeTab = ref('mahasiswa');
const tabs = [
  { id: 'mahasiswa', label: 'Mahasiswa' },
  { id: 'camaba', label: 'Calon Mahasiswa' },
  { id: 'dosen', label: 'Dosen & Staf' },
  { id: 'publik', label: 'Publik & Tamu' },
];

const panels = {
  mahasiswa: [
    {
      title: 'Akademik & KRS Sikad',
      desc: 'Panduan pengisian KRS, batas maksimal SKS, dan jadwal perwalian dosen pembimbing.',
      prompt: 'Bagaimana alur pengisian KRS dan perwalian di Sikad UIR?',
    },
    {
      title: 'Administrasi & Surat',
      desc: 'Prosedur surat aktif kuliah, legalisir ijazah, pengajuan cuti akademik, dan bebas pustaka.',
      prompt: 'Apa syarat pengajuan cuti kuliah dan surat aktif mahasiswa?',
    },
    {
      title: 'Tugas Akhir & Wisuda',
      desc: 'Syarat seminar proposal, unggah repositori perpustakaan, serta jadwal pendaftaran wisuda.',
      prompt: 'Kapan pendaftaran wisuda dan sidang skripsi UIR dibuka?',
    },
  ],
  camaba: [
    {
      title: 'Program Studi & Fakultas',
      desc: 'Jelajahi daftar fakultas, program S1 hingga Pascasarjana, beserta status akreditasi.',
      prompt: 'Apa saja program studi dan akreditasi di Universitas Islam Riau?',
    },
    {
      title: 'Jadwal PMB & Biaya Kuliah',
      desc: 'Cek jadwal gelombang pendaftaran, jalur prestasi tanpa tes, dan estimasi biaya kuliah.',
      prompt: 'Berapa rincian biaya kuliah dan jadwal gelombang PMB UIR?',
    },
    {
      title: 'Beasiswa Mahasiswa Baru',
      desc: 'Informasi KIP Kuliah, beasiswa prestasi akademik, dan beasiswa tahfidz Al-Qur’an UIR.',
      prompt: 'Bagaimana cara mendaftar beasiswa KIP Kuliah dan beasiswa tahfidz di UIR?',
    },
  ],
  dosen: [
    {
      title: 'Portal Dosen & Perwalian',
      desc: 'Panduan persetujuan KRS mahasiswa bimbingan, unggah RPS, dan jadwal input nilai.',
      prompt: 'Bagaimana prosedur input nilai dan validasi KRS dosen PA di Sikad?',
    },
    {
      title: 'Penelitian & LPPM',
      desc: 'Informasi hibah penelitian internal, insentif publikasi SINTA/Scopus, dan pengabdian masyarakat.',
      prompt: 'Apa jadwal hibah penelitian dan pengabdian LPPM UIR tahun ini?',
    },
    {
      title: 'Kepegawaian & BKD',
      desc: 'Alur pengajuan surat tugas dinas, pelaporan BKD semesteran, dan layanan IT kampus.',
      prompt: 'Bagaimana layanan kepegawaian dan surat tugas di UIR?',
    },
  ],
  publik: [
    {
      title: 'Lokasi & Fasilitas Kampus',
      desc: 'Peta kampus Jalan Kaharuddin Nasution, Masjid Raya UIR, auditorium, dan fasilitas olahraga.',
      prompt: 'Di mana lokasi kampus UIR dan apa saja fasilitas umumnya?',
    },
    {
      title: 'Kerja Sama & Humas',
      desc: 'Kontak resmi humas UIR, informasi kunjungan studi sekolah, dan kemitraan institusi.',
      prompt: 'Bagaimana cara menghubungi humas atau mengajukan kunjungan ke UIR?',
    },
    {
      title: 'Agenda & Perpustakaan',
      desc: 'Jadwal seminar terbuka, jam operasional perpustakaan pusat, dan layanan informasi publik.',
      prompt: 'Apa saja agenda terbaru dan layanan perpustakaan umum UIR?',
    },
  ],
};

const daftarPanel = computed(() => panels[activeTab.value]);
const statusTeks = computed(() => {
  if (!props.health) return 'Memeriksa layanan';
  return props.health.ok && props.health.model_tersedia ? 'Aktif & siap melayani' : 'Sebagian layanan belum siap';
});

function kirimPrompt(nilai) {
  const teks = typeof nilai === 'string' ? nilai.trim() : '';
  if (!teks) return;
  emit('ask', teks);
  prompt.value = '';
}

function kirim() {
  kirimPrompt(prompt.value);
}

function pilihTab(id) {
  activeTab.value = id;
}

function pindahTab(event, index) {
  if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return;
  event.preventDefault();
  let tujuan = index;
  if (event.key === 'ArrowLeft') tujuan = (index - 1 + tabs.length) % tabs.length;
  if (event.key === 'ArrowRight') tujuan = (index + 1) % tabs.length;
  if (event.key === 'Home') tujuan = 0;
  if (event.key === 'End') tujuan = tabs.length - 1;
  activeTab.value = tabs[tujuan].id;
  document.getElementById(`tab-${tabs[tujuan].id}`)?.focus();
}

function gulir(id) {
  document.getElementById(id)?.scrollIntoView({ behavior: 'smooth', block: 'start' });
}
</script>

<template>
  <div class="min-h-screen bg-light-surface flex flex-col">
    <header class="sticky top-0 z-30 bg-light-surface/95 backdrop-blur border-b border-light-outline-variant">
      <div class="max-w-6xl mx-auto px-page-margin py-gutter-md flex items-center justify-between gap-gutter-md">
        <button type="button" class="text-left rounded-DEFAULT focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-light-primary" @click="gulir('atas')">
          <BrandMark tagline="UIR AI Assistant" mark-size="w-11 h-11" />
        </button>

        <nav aria-label="Navigasi utama" class="hidden md:flex items-center gap-gutter-xl">
          <button type="button" class="font-label text-label-lg text-light-on-surface-variant hover:text-light-primary transition-colors duration-state-change" @click="gulir('layanan')">Layanan Kampus</button>
          <button type="button" class="font-label text-label-lg text-light-on-surface-variant hover:text-light-primary transition-colors duration-state-change" @click="gulir('akses')">Mode Akses</button>
          <button type="button" class="font-label text-label-lg text-light-on-surface-variant hover:text-light-primary transition-colors duration-state-change" @click="emit('chat')">Ruang Chat</button>
          <button type="button" class="font-label text-label-lg text-light-on-surface-variant hover:text-light-primary transition-colors duration-state-change" @click="emit('about')">Tentang</button>
        </nav>

        <div class="flex items-center gap-gutter-sm">
          <button
            v-if="!user"
            type="button"
            class="hidden sm:inline-flex items-center justify-center px-gutter-md py-2.5 rounded-full bg-light-surface-container-lowest text-light-primary border border-light-outline-variant hover:bg-light-surface-container-low focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-light-primary transition-colors duration-state-change"
            @click="emit('login')"
          >
            <span class="font-label text-label-lg">Masuk Akun</span>
          </button>
          <button
            type="button"
            :aria-label="user ? 'Buka percakapan' : 'Mulai percakapan'"
            class="inline-flex items-center justify-center gap-gutter-sm px-gutter-md sm:px-gutter-lg py-2.5 rounded-full bg-light-primary text-light-on-primary shadow-sm hover:bg-light-primary-container focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-light-primary transition-colors duration-state-change"
            @click="emit('chat')"
          >
            <AppIcon name="chat" :size="18" />
            <span class="font-label text-label-lg hidden sm:inline">{{ user ? 'Buka Percakapan' : 'Mulai Percakapan' }}</span>
          </button>
        </div>
      </div>
    </header>

    <main id="atas" class="flex-1 flex flex-col gap-section pb-section">
      <section class="pt-gutter-xl md:pt-section px-page-margin">
        <div class="max-w-4xl mx-auto flex flex-col items-center text-center gap-gutter-lg">
          <div class="flex flex-col items-center gap-gutter-md">
            <div class="w-28 h-28 md:w-32 md:h-32 flex items-center justify-center">
              <img src="/img/logo_ai_uir.png" alt="Logo AURA Universitas Islam Riau" class="w-full h-full object-contain drop-shadow-sm" width="500" height="500" />
            </div>
            <div class="inline-flex items-center gap-gutter-sm px-gutter-md py-1.5 rounded-full bg-light-surface-container-low border border-light-outline-variant">
              <span class="w-2 h-2 rounded-full bg-accent-lime" aria-hidden="true"></span>
              <span class="font-label text-label-md text-light-primary">Universitas Islam Riau · Pekanbaru</span>
            </div>
          </div>

          <div class="flex flex-col items-center gap-gutter-md max-w-3xl">
            <h1 class="font-display text-display-lg-mobile md:text-display-lg text-light-on-surface text-balance">
              Asisten cerdas untuk seluruh civitas Universitas Islam Riau
            </h1>
            <p class="font-body text-body-lg text-light-on-surface-variant max-w-prose text-pretty">
              Tanyakan informasi akademik, pengisian KRS, pendaftaran mahasiswa baru, beasiswa, hingga prosedur administrasi kampus dalam satu percakapan yang bersumber jelas.
            </p>
          </div>

          <form class="w-full max-w-2xl flex flex-col gap-gutter-md" @submit.prevent="kirim">
            <div class="flex flex-col sm:flex-row items-stretch sm:items-center gap-gutter-sm p-2 rounded-xl bg-light-surface-container-lowest border border-light-outline-variant shadow-soft focus-within:border-light-primary focus-within:ring-2 focus-within:ring-light-primary/20">
              <div class="flex items-center gap-gutter-sm flex-1 px-gutter-sm">
                <AppIcon name="search" :size="20" class="text-light-primary shrink-0" />
                <label for="hero-prompt" class="sr-only">Tanyakan sesuatu kepada AURA</label>
                <input
                  id="hero-prompt"
                  v-model="prompt"
                  type="text"
                  maxlength="2000"
                  placeholder="Tanyakan jadwal KRS, syarat beasiswa, atau info pendaftaran UIR..."
                  class="w-full border-0 bg-transparent py-2.5 font-body text-body-lg text-light-on-surface placeholder:text-light-on-surface-variant focus:ring-0 focus:outline-none"
                />
              </div>
              <button type="submit" class="inline-flex items-center justify-center gap-gutter-sm px-gutter-lg py-3 rounded-full bg-light-primary text-light-on-primary shadow-sm hover:bg-light-primary-container focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-light-primary transition-colors duration-state-change shrink-0">
                <span class="font-label text-label-lg">Tanya AURA</span>
                <AppIcon name="arrow-right" :size="18" />
              </button>
            </div>

            <div class="flex flex-wrap items-center justify-center gap-gutter-sm">
              <span class="font-label text-label-md text-light-on-surface-variant">Populer:</span>
              <button type="button" class="px-gutter-md py-1.5 rounded-full bg-light-surface-container-low border border-light-outline-variant font-label text-label-md text-light-on-surface hover:border-light-primary hover:bg-light-surface-variant transition-colors duration-state-change" @click="kirimPrompt('Kapan jadwal pengisian KRS semester genap UIR?')">Jadwal KRS Genap</button>
              <button type="button" class="px-gutter-md py-1.5 rounded-full bg-light-surface-container-low border border-light-outline-variant font-label text-label-md text-light-on-surface hover:border-light-primary hover:bg-light-surface-variant transition-colors duration-state-change" @click="kirimPrompt('Apa saja jalur pendaftaran PMB UIR dan syaratnya?')">Info PMB &amp; Jalur Masuk</button>
              <button type="button" class="px-gutter-md py-1.5 rounded-full bg-light-surface-container-low border border-light-outline-variant font-label text-label-md text-light-on-surface hover:border-light-primary hover:bg-light-surface-variant transition-colors duration-state-change" @click="kirimPrompt('Bagaimana cara mengurus surat keterangan aktif kuliah?')">Surat Aktif Kuliah</button>
              <button type="button" class="px-gutter-md py-1.5 rounded-full bg-light-surface-container-low border border-light-outline-variant font-label text-label-md text-light-on-surface hover:border-light-primary hover:bg-light-surface-variant transition-colors duration-state-change" @click="kirimPrompt('Beasiswa apa saja yang tersedia untuk mahasiswa UIR?')">Beasiswa UIR</button>
            </div>
          </form>
        </div>
      </section>

      <section id="layanan" class="px-page-margin scroll-mt-24">
        <div class="max-w-6xl mx-auto rounded-xl bg-light-surface-container-low border border-light-outline-variant p-gutter-lg md:p-gutter-xl flex flex-col gap-gutter-lg">
          <div class="flex flex-col lg:flex-row lg:items-end justify-between gap-gutter-md">
            <div class="flex flex-col gap-gutter-xs">
              <h2 class="font-headline text-headline-lg text-light-on-surface text-balance">Dirancang untuk setiap peran di kampus</h2>
              <p class="font-body text-body-md text-light-on-surface-variant text-pretty">Pilih kategori peran Anda untuk melihat contoh topik yang bisa langsung ditanyakan ke AURA.</p>
            </div>
            <div role="tablist" aria-label="Kategori pengguna UIR" class="inline-flex flex-wrap items-center gap-gutter-xs p-1.5 rounded-full bg-light-surface-container-lowest border border-light-outline-variant shrink-0">
              <button
                v-for="(tab, index) in tabs"
                :id="`tab-${tab.id}`"
                :key="tab.id"
                role="tab"
                :aria-selected="activeTab === tab.id"
                :aria-controls="`panel-${tab.id}`"
                :tabindex="activeTab === tab.id ? 0 : -1"
                type="button"
                class="whitespace-nowrap px-gutter-md py-2 rounded-full font-label text-label-lg transition-colors duration-state-change"
                :class="activeTab === tab.id ? 'bg-light-primary text-light-on-primary shadow-sm' : 'text-light-on-surface-variant hover:text-light-on-surface hover:bg-light-surface-container'"
                @click="pilihTab(tab.id)"
                @keydown="pindahTab($event, index)"
              >
                {{ tab.label }}
              </button>
            </div>
          </div>

          <div
            :id="`panel-${activeTab}`"
            role="tabpanel"
            :aria-labelledby="`tab-${activeTab}`"
            tabindex="0"
            class="grid grid-cols-1 md:grid-cols-3 gap-gutter-md items-stretch"
          >
            <button
              v-for="kartu in daftarPanel"
              :key="kartu.title"
              type="button"
              class="h-full text-left rounded-md bg-light-surface-container-lowest border border-light-outline-variant p-gutter-lg hover:border-light-primary hover:bg-light-surface transition-colors duration-state-change flex flex-col justify-between gap-gutter-md group"
              @click="kirimPrompt(kartu.prompt)"
            >
              <span class="flex flex-col gap-gutter-sm">
                <span class="flex items-center justify-between gap-gutter-sm">
                  <span class="font-title text-title-md text-light-on-surface">{{ kartu.title }}</span>
                  <AppIcon name="external" :size="18" class="text-light-primary shrink-0" />
                </span>
                <span class="font-body text-body-md text-light-on-surface-variant text-balance">{{ kartu.desc }}</span>
              </span>
              <span class="font-label text-label-md text-light-primary group-hover:underline">Tanyakan sekarang</span>
            </button>
          </div>
        </div>
      </section>

      <section id="akses" class="px-page-margin scroll-mt-24">
        <div class="max-w-6xl mx-auto grid grid-cols-1 lg:grid-cols-12 gap-gutter-lg items-stretch">
          <div class="lg:col-span-7 rounded-xl bg-light-primary text-light-on-primary p-gutter-lg md:p-gutter-xl flex flex-col justify-between gap-gutter-lg">
            <div class="flex flex-col gap-gutter-sm">
              <span class="font-label text-label-md text-light-on-primary-container">Akses fleksibel · tamu atau akun AURA</span>
              <h2 class="font-display text-display-md-mobile md:text-display-md text-light-on-primary text-balance">
                Langsung bertanya tanpa hambatan, atau simpan riwayat dengan akun
              </h2>
              <p class="font-body text-body-lg text-light-on-primary/90 max-w-prose text-pretty">
                Pengunjung dan calon mahasiswa dapat memulai chat sebagai tamu. Mahasiswa dapat masuk dengan email dan kata sandi untuk menyimpan riwayat percakapan secara terpisah.
              </p>
            </div>
            <div class="flex flex-wrap items-center gap-gutter-md">
              <button type="button" class="inline-flex items-center justify-center gap-gutter-sm px-gutter-lg py-3 rounded-full bg-light-surface-container-lowest text-light-primary font-label text-label-lg hover:bg-light-surface-variant transition-colors duration-state-change" @click="emit('chat')">
                Lanjut sebagai Tamu
                <AppIcon name="arrow-right" :size="18" />
              </button>
              <button type="button" class="inline-flex items-center justify-center gap-gutter-sm px-gutter-lg py-3 rounded-full border border-light-on-primary/40 text-light-on-primary font-label text-label-lg hover:bg-light-primary-container transition-colors duration-state-change" @click="user ? emit('chat') : emit('login')">
                <AppIcon name="badge" :size="18" />
                {{ user ? 'Buka Akun Saya' : 'Masuk dengan Email' }}
              </button>
            </div>
          </div>

          <div class="lg:col-span-5 rounded-xl bg-light-surface-container-lowest border border-light-outline-variant p-gutter-lg md:p-gutter-xl flex flex-col justify-between gap-gutter-lg">
            <div class="flex flex-col gap-gutter-md">
              <h3 class="font-headline text-headline-md text-light-on-surface text-balance">Cakupan informasi kampus</h3>
              <ul class="flex flex-col gap-gutter-md">
                <li class="flex items-start gap-gutter-md">
                  <span class="text-light-primary bg-light-surface-variant p-2 rounded-DEFAULT shrink-0"><AppIcon name="verified" :size="20" /></span>
                  <span class="flex flex-col gap-gutter-xs">
                    <span class="font-title text-title-md text-light-on-surface">Fakultas &amp; program studi</span>
                    <span class="font-body text-body-md text-light-on-surface-variant">Referensi kurikulum, prodi, dan kontak akademik resmi.</span>
                  </span>
                </li>
                <li class="flex items-start gap-gutter-md">
                  <span class="text-light-primary bg-light-surface-variant p-2 rounded-DEFAULT shrink-0"><AppIcon name="schedule" :size="20" /></span>
                  <span class="flex flex-col gap-gutter-xs">
                    <span class="font-title text-title-md text-light-on-surface">Informasi dari halaman publik UIR</span>
                    <span class="font-body text-body-md text-light-on-surface-variant">Setiap jawaban menyertakan tautan sumber yang dapat diperiksa.</span>
                  </span>
                </li>
              </ul>
            </div>
            <div class="pt-gutter-md border-t border-light-outline-variant flex items-center justify-between gap-gutter-sm">
              <span class="font-body text-body-sm text-light-on-surface-variant">Status layanan AURA</span>
              <span class="inline-flex items-center gap-gutter-xs px-gutter-sm py-1 rounded-full bg-light-surface-variant font-label text-label-sm text-light-primary">
                <span class="w-2 h-2 rounded-full" :class="health && health.ok && health.model_tersedia ? 'bg-accent-lime' : 'bg-accent-gold'" aria-hidden="true"></span>
                {{ statusTeks }}
              </span>
            </div>
          </div>
        </div>
      </section>
    </main>

    <footer class="border-t border-light-outline-variant bg-light-surface-container-low">
      <div class="max-w-6xl mx-auto px-page-margin py-gutter-xl flex flex-col md:flex-row items-start md:items-center justify-between gap-gutter-md">
        <div class="flex items-center gap-gutter-sm">
          <img src="/img/logo_ai_uir.png" alt="AURA UIR" class="w-9 h-9 object-contain" width="500" height="500" />
          <div class="flex flex-col">
            <span class="font-title text-title-md text-light-on-surface">AURA — UIR AI Assistant</span>
            <span class="font-body text-body-sm text-light-on-surface-variant">Jl. Kaharuddin Nasution No. 113, Marpoyan, Pekanbaru, Riau</span>
          </div>
        </div>
        <div class="flex flex-wrap items-center gap-gutter-lg">
          <button type="button" class="font-label text-label-md text-light-on-surface-variant hover:text-light-primary" @click="emit('chat')">Buka Chatbot</button>
          <button type="button" class="font-label text-label-md text-light-on-surface-variant hover:text-light-primary" @click="gulir('layanan')">Layanan Kampus</button>
          <button type="button" class="font-label text-label-md text-light-on-surface-variant hover:text-light-primary" @click="emit('about')">Tentang Sistem</button>
          <span class="font-body text-body-sm text-light-on-surface-variant">© 2026 Universitas Islam Riau</span>
        </div>
      </div>
    </footer>
  </div>
</template>
