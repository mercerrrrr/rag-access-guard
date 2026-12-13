<script setup lang="ts">
import type { SourceContent } from "@/api/types";
import SourceOrigin from "@/components/SourceOrigin.vue";
defineProps<{ readonly content: SourceContent | null; readonly busy: boolean; readonly message: string }>();
defineEmits<{ close: [] }>();
</script>

<template>
  <div
    class="source-inspector"
    :aria-busy="busy"
  >
    <p
      v-if="busy"
      role="status"
    >
      Проверяем доступ к источнику…
    </p>
    <p
      v-if="message"
      role="status"
    >
      {{ message }}
    </p>
    <section
      v-if="content"
      aria-label="Содержимое источника"
    >
      <h3 class="sr-only">
        {{ content.title }}
      </h3>
      <div class="source-inspector__heading">
        <details
          :key="content.chunk_id"
          class="source-inspector__details"
        >
          <summary>Сведения об источнике</summary>
          <p>Проверено по ревизии {{ content.policy_revision }}</p>
          <p>Версия: {{ content.document_version_id }}</p>
          <SourceOrigin :origin="content.origin" />
        </details>
        <button
          type="button"
          class="session-button"
          @click="$emit('close')"
        >
          Закрыть
        </button>
      </div>
      <p class="source-inspector__text">
        {{ content.text }}
      </p>
    </section>
  </div>
</template>
