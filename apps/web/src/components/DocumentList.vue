<script setup lang="ts">
import { computed, ref, watch } from "vue";
import type { DocumentEntry } from "@/api/documentTypes";
import ActionIcon from "@/components/ActionIcon.vue";
const props = defineProps<{ documents: readonly DocumentEntry[]; selectedId: string | null; busy: boolean }>();
defineEmits<{ select: [id: string] }>();
const query = ref("");
const search = ref<HTMLInputElement | null>(null);
function normalized(value: string) {
  return value.trim().toLocaleLowerCase("ru").replaceAll("ё", "е");
}
const matches = computed(() => {
  const term = normalized(query.value);
  return term ? props.documents.filter(item => normalized(item.title).includes(term)) : props.documents;
});
watch(() => props.documents.length, count => {
  if (!count) query.value = "";
});
function clearSearch() {
  query.value = "";
  search.value?.focus();
}
</script>
<template>
  <section aria-label="Реестр документов">
    <div
      v-if="documents.length"
      class="document-search"
    >
      <ActionIcon name="search" />
      <input
        ref="search"
        v-model="query"
        type="search"
        aria-label="Поиск по названию"
        placeholder="Поиск по названию"
        autocomplete="off"
        @keydown.esc="clearSearch"
      >
      <button
        v-if="query"
        type="button"
        aria-label="Очистить поиск"
        @click="clearSearch"
      >
        <ActionIcon name="clear" />
      </button>
    </div>
    <p v-if="documents.length === 0 && !busy">
      Документов нет.
    </p>
    <p
      v-else-if="!busy && !matches.length"
      role="status"
    >
      Ничего не найдено. Измените запрос.
    </p>
    <ul class="document-list">
      <li
        v-for="document in matches"
        :key="document.id"
      >
        <button
          type="button"
          data-action="select-document"
          :aria-pressed="selectedId === document.id"
          :disabled="busy"
          @click="$emit('select', document.id)"
        >
          <span class="document-list__title">{{ document.title }}</span>
          <span
            v-if="'is_active' in document && !document.is_active"
            class="document-list__state"
          >Отключён</span>
          <span
            v-if="document.active_version_id === null"
            class="document-list__state"
          >Нет активной версии</span>
        </button>
      </li>
    </ul>
  </section>
</template>

<style scoped>
.document-search {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  margin-block-end: var(--space-3);
  padding-inline: var(--space-3) 0;
  border: var(--border-size-thin) solid var(--color-border);
  border-radius: var(--radius-control);
  color: var(--color-text-secondary);
}
.document-search:focus-within { outline: var(--size-focus-ring) solid var(--color-accent); }
.document-search input {
  background: transparent;
  flex: 1;
  min-inline-size: 0;
  min-block-size: var(--size-control);
  border: 0;
  outline: 0;
  color: var(--color-text-primary);
}
.document-search input::-webkit-search-cancel-button { display: none; }
.document-search button {
  display: grid;
  place-items: center;
  inline-size: var(--size-control);
  min-block-size: var(--size-control);
  border: 0;
  color: inherit;
  background: transparent;
  cursor: pointer;
}
.document-search button:hover { color: var(--color-accent); }
.document-list { list-style: none; padding: 0; margin: 0; }
.document-list li { border-block-start: var(--border-size-thin) solid var(--color-border); }
.document-list button { display: grid; gap: var(--space-2); inline-size: 100%; min-block-size: var(--size-control); padding: var(--space-4); text-align: start; color: var(--color-text-primary); background: transparent; border: 0; cursor: pointer; overflow-wrap: anywhere; }
.document-list button:hover { background: var(--color-surface-subtle); }
.document-list button[aria-pressed="true"] { background: var(--color-accent-subtle); box-shadow: inset var(--size-active-indicator) 0 var(--color-accent); }
.document-list button:focus-visible { outline: var(--size-focus-ring) solid var(--color-accent); outline-offset: calc(-1 * var(--size-focus-ring)); }
.document-list button:disabled { cursor: wait; }
.document-list__title { font-weight: var(--font-weight-semibold); }
.document-list__state { color: var(--color-text-secondary); font-size: var(--font-size-label); }
.document-list button:hover .document-list__state,
.document-list button[aria-pressed="true"] .document-list__state { color: var(--color-text-primary); }
</style>
