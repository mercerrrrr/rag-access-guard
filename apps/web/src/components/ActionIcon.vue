<script setup lang="ts">
const paths = {
  add: "M5 12h14M12 5v14",
  refresh: "M20 5v5h-5M4 19v-5h5M19.6 10A8 8 0 0 0 5 8M4.4 14A8 8 0 0 0 19 16",
  send: "M12 20V4m-7 7 7-7 7 7",
  choose: "M19 18 6 5m0 11V5h11",
  open: "m9 6 6 6-6 6",
  search: "M17 10.5A6.5 6.5 0 1 1 4 10.5a6.5 6.5 0 0 1 13 0ZM15 15l5.5 5.5",
  clear: "M6 6l12 12M6 18 18 6",
  info: "M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0ZM12 11v5M12 7.5v.25",
  exit: "M10 4H5a1 1 0 0 0-1 1v14a1 1 0 0 0 1 1h5M10 12h11m-5-5 5 5-5 5",
  history: "M3 5v5h5M3.3 10a9 9 0 1 1 1.8 7M12 7v5l3 2",
  reference: "M10 13.5a4.5 4.5 0 0 0 6.4 0l3-3a4.5 4.5 0 0 0-6.4-6.4L11 6m2 12-2 1.9a4.5 4.5 0 0 1-6.4-6.4l3-3a4.5 4.5 0 0 1 6.4 0",
} as const;
defineProps<{ name: keyof typeof paths }>();
</script>

<template>
  <svg
    class="action-icon"
    viewBox="0 0 24 24"
    aria-hidden="true"
    fill="none"
    stroke="currentColor"
    stroke-width="1.8"
    stroke-linecap="round"
    stroke-linejoin="round"
  >
    <path :d="paths[name]" />
  </svg>
</template>

<style scoped>
.action-icon { flex: none; inline-size: var(--size-icon-small); block-size: var(--size-icon-small); }
</style>
