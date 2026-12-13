<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from "vue";
import ActionIcon from "@/components/ActionIcon.vue";
import PageHeader from "@/components/PageHeader.vue";
import AuditFilters from "@/components/AuditFilters.vue";
import AuditTable from "@/components/AuditTable.vue";
import { auditApi, type AuditFilters as Filters } from "@/api/audit";
import { useSession } from "@/composables/sessionContext";
import { createAuditState } from "@/composables/useAudit";
import "@/styles/audit.css";
const session = useSession(), state = createAuditState(auditApi, session);
const { items, nextCursor, busy, message } = state;
const appliedFilters = ref<Filters>({});
const filterCount = computed(() => Object.keys(appliedFilters.value).filter(key => key !== "limit").length);
async function load(filters: Filters) { appliedFilters.value = filters; await state.load(filters); }
onMounted(() => { void load({}); });
onUnmounted(state.dispose);
</script>
<template>
  <PageHeader title="Аудит">
    <button
      v-if="session.user.value?.is_admin && !session.protectedBlocked.value"
      type="button"
      class="session-button"
      :disabled="busy"
      @click="load(appliedFilters)"
    >
      <ActionIcon name="refresh" />
      <span>Обновить журнал</span>
    </button>
  </PageHeader>
  <section
    v-if="session.user.value?.is_admin && !session.protectedBlocked.value"
    class="audit-workspace"
    aria-label="Журнал аудита"
  >
    <details class="audit-filter-panel">
      <summary>Фильтры<span v-if="filterCount"> ({{ filterCount }})</span></summary>
      <AuditFilters
        :busy="busy"
        @submit="load"
      />
    </details>
    <p
      class="audit-count"
      role="status"
    >
      {{ busy ? 'Загрузка событий…' : `Загружено событий: ${items.length}` }}
    </p>
    <p
      v-if="message"
      role="alert"
      class="session-error"
    >
      {{ message }}
    </p>
    <AuditTable
      v-if="items.length"
      :items="items"
    />
    <p
      v-else-if="!busy && !message"
      role="status"
    >
      События не найдены. Измените фильтры или период.
    </p>
    <button
      v-if="nextCursor"
      type="button"
      class="session-button"
      :disabled="busy"
      @click="state.loadMore"
    >
      Загрузить ещё
    </button>
  </section>
</template>
