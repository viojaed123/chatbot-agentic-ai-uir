<script setup>
defineProps({
  tagline: {
    type: String,
    default: 'Adaptive Understanding & Responsive Assistant',
  },
  markSize: { type: String, default: 'w-10 h-10' },
  stacked: { type: Boolean, default: false },
});
</script>

<template>
  <span class="flex items-center gap-gutter-sm" :class="stacked ? 'flex-col text-center' : ''">
    <span
      :class="markSize"
      class="rounded-full bg-light-surface-container-lowest border border-light-outline-variant p-1 flex items-center justify-center shrink-0 shadow-sm"
    >
      <img
        src="/img/logo_ai_uir.png"
        alt="Logo AURA UIR"
        class="w-full h-full object-contain rounded-full"
        width="500"
        height="500"
      />
    </span>
    <span class="flex flex-col" :class="stacked ? 'items-center' : ''">
      <span class="font-title text-title-md text-light-primary leading-none">AURA</span>
      <span class="font-label text-label-sm text-light-on-surface-variant leading-tight">{{ tagline }}</span>
    </span>
  </span>
</template>
