<script setup lang="ts">
import { computed } from "vue";
import type { Suggestion, SystemStatus } from "@/api/demo";
import ActionIcon from "@/components/ActionIcon.vue";

const props = defineProps<{ readonly items: readonly Suggestion[];
  readonly system: SystemStatus | null; readonly loading: boolean; readonly message: string;
  readonly disabled?: boolean }>();
defineEmits<{ choose: [question: string] }>();
const modelMessages = {
  ready: "", test: "Тестовый режим: ответы модели отключены",
  disabled: "Модель недоступна", unavailable: "Модель недоступна",
} as const satisfies Record<SystemStatus["model"]["state"], string>;
const modelMessage = computed(() => {
  if (props.loading) return "Проверяем состояние модели…";
  if (props.system === null) return "Состояние модели неизвестно.";
  const { mode, model } = props.system;
  switch (mode) {
    case "test": return modelMessages.test;
    case "disabled": return modelMessages.disabled;
    case "local": return modelMessages[model.state];
    default: { const unreachable: never = mode; return unreachable; }
  }
});
</script>

<template>
  <div class="assistant-guidance">
    <p
      v-if="modelMessage"
      role="status"
    >
      {{ modelMessage }}
    </p>
    <p
      v-if="system?.search.state === 'unavailable'"
      role="status"
    >
      Поиск по документам недоступен.
    </p>
    <p
      v-if="message"
      role="alert"
    >
      {{ message }}
    </p>
    <h2 v-if="items.length">
      Примеры вопросов
    </h2>
    <ul
      v-if="items.length"
      class="assistant-suggestions"
      aria-label="Примеры вопросов по доступным документам"
    >
      <li
        v-for="item in items"
        :key="item.id"
      >
        <button
          type="button"
          title="Подставить вопрос"
          :disabled="loading || disabled"
          @click="$emit('choose', item.question)"
        >
          <span>{{ item.question }}</span>
          <ActionIcon name="choose" />
        </button>
      </li>
    </ul>
  </div>
</template>
