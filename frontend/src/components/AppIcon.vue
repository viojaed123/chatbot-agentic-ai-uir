<script setup>
import { computed } from 'vue';

const props = defineProps({
  name: { type: String, required: true },
  size: { type: [Number, String], default: 20 },
  strokeWidth: { type: [Number, String], default: 1.8 },
});

const icons = {
  home: { paths: ['M3 10.8 12 3l9 7.8', 'M5.5 9.5V21h13V9.5', 'M9.5 21v-6h5v6'] },
  chat: { paths: ['M20 15a3 3 0 0 1-3 3H9l-4.5 3v-3.4A3 3 0 0 1 3 15V7a3 3 0 0 1 3-3h11a3 3 0 0 1 3 3Z'] },
  plus: { paths: ['M12 5v14', 'M5 12h14'] },
  menu: { paths: ['M4 7h16', 'M4 12h16', 'M4 17h16'] },
  close: { paths: ['m6 6 12 12', 'm18 6-12 12'] },
  'arrow-right': { paths: ['M4 12h16', 'm14 6 6 6-6 6'] },
  'arrow-up': { paths: ['M12 20V4', 'm6 10 6-6 6 6'] },
  'arrow-left': { paths: ['M20 12H4', 'm10 18-6-6 6-6'] },
  'external': { paths: ['M7 17 17 7', 'M8 7h9v9'] },
  search: { paths: ['m21 21-4.35-4.35', 'M19 11a8 8 0 1 1-16 0 8 8 0 0 1 16 0Z'] },
  person: { paths: ['M20 21a8 8 0 0 0-16 0'], circles: [{ cx: 12, cy: 7, r: 4 }] },
  logout: { paths: ['M10 17l5-5-5-5', 'M15 12H3', 'M15 4h4a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2h-4'] },
  trash: { paths: ['M4 7h16', 'M9 7V4h6v3', 'm6 7 1 13h10l1-13', 'M10 11v5', 'M14 11v5'] },
  copy: { paths: ['M9 9h10a2 2 0 0 1 2 2v9a1 1 0 0 1-1 1H9a2 2 0 0 1-2-2V9Z', 'M5 15V5a2 2 0 0 1 2-2h8'] },
  check: { paths: ['m5 12.5 4.5 4.5L19 7'] },
  link: { paths: ['M10 13a5 5 0 0 0 7.1 0l2-2a5 5 0 0 0-7.1-7.1l-1.1 1.1', 'M14 11a5 5 0 0 0-7.1 0l-2 2A5 5 0 0 0 12 20.1l1.1-1.1'] },
  spark: { paths: ['m12 3 1.5 4.5L18 9l-4.5 1.5L12 15l-1.5-4.5L6 9l4.5-1.5L12 3Z', 'm19 15 .8 2.2L22 18l-2.2.8L19 21l-.8-2.2L16 18l2.2-.8L19 15Z'] },
  verified: { paths: ['M12 3 5 6v5c0 4.5 3 8.2 7 10 4-1.8 7-5.5 7-10V6l-7-3Z', 'm9 12 2 2 4-4'] },
  schedule: { paths: ['M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18Z', 'M12 7v5l3 2'] },
  badge: { paths: ['M12 3 4 7v5c0 4.5 3.3 8.3 8 9 4.7-.7 8-4.5 8-9V7l-8-4Z', 'M9 12h6', 'M12 9v6'] },
  lock: { paths: ['M6 10h12v11H6z', 'M8 10V7a4 4 0 0 1 8 0v3'] },
  mail: { paths: ['M3 6h18v12H3z', 'm3 7 9 6 9-6'] },
  book: { paths: ['M4 4h6a3 3 0 0 1 3 3v13a3 3 0 0 0-3-3H4Z', 'M20 4h-6a3 3 0 0 0-3 3v13a3 3 0 0 1 3-3h6Z'] },
  globe: { paths: ['M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18Z', 'M3 12h18', 'M12 3a14 14 0 0 1 0 18', 'M12 3a14 14 0 0 0 0 18'] },
  cap: { paths: ['m3 9 9-5 9 5-9 5-9-5Z', 'M7 12v4.5c0 1.4 2.2 2.5 5 2.5s5-1.1 5-2.5V12', 'M21 9v6'] },
  shield: { paths: ['M12 3 5 6v5c0 4.5 3 8.2 7 10 4-1.8 7-5.5 7-10V6l-7-3Z'] },
  refresh: { paths: ['M20 7v5h-5', 'M4 17v-5h5', 'M6.1 9a7 7 0 0 1 11.4-2L20 12', 'M4 12l2.5 5a7 7 0 0 0 11.4-2'] },
  alert: { paths: ['M12 9v4', 'M12 17h.01', 'M10.3 3.9 2.8 17a2 2 0 0 0 1.7 3h15a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0Z'] },
  users: { paths: ['M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2'], circles: [{ cx: 9, cy: 7, r: 4 }, { cx: 19, cy: 11, r: 2 }] },
  settings: { paths: ['M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6Z', 'M19.4 15a1.7 1.7 0 0 0 .3 1.9l.1.1-2.8 2.8-.1-.1a1.7 1.7 0 0 0-1.9-.3 1.7 1.7 0 0 0-1 1.6v.2h-4v-.2a1.7 1.7 0 0 0-1-1.6 1.7 1.7 0 0 0-1.9.3l-.1.1L4.2 17l.1-.1a1.7 1.7 0 0 0 .3-1.9 1.7 1.7 0 0 0-1.6-1H2.8v-4H3a1.7 1.7 0 0 0 1.6-1 1.7 1.7 0 0 0-.3-1.9L4.2 7 7 4.2l.1.1a1.7 1.7 0 0 0 1.9.3 1.7 1.7 0 0 0 1-1.6v-.2h4V3a1.7 1.7 0 0 0 1 1.6 1.7 1.7 0 0 0 1.9-.3l.1-.1L19.8 7l-.1.1a1.7 1.7 0 0 0-.3 1.9 1.7 1.7 0 0 0 1.6 1h.2v4H21a1.7 1.7 0 0 0-1.6 1Z'] },
};

const icon = computed(() => icons[props.name] || icons.chat);
</script>

<template>
  <svg
    :width="size"
    :height="size"
    viewBox="0 0 24 24"
    fill="none"
    stroke="currentColor"
    :stroke-width="strokeWidth"
    stroke-linecap="round"
    stroke-linejoin="round"
    aria-hidden="true"
    focusable="false"
  >
    <path v-for="path in icon.paths" :key="path" :d="path" />
    <circle
      v-for="circle in icon.circles || []"
      :key="`${circle.cx}-${circle.cy}`"
      :cx="circle.cx"
      :cy="circle.cy"
      :r="circle.r"
    />
  </svg>
</template>
