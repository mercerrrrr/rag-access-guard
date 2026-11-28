<script setup lang="ts">
import { computed } from "vue";
import type { Suggestion, SystemStatus } from "@/api/demo";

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
  <section
    class="chat-empty"
    aria-labelledby="assistant-purpose"
  >
    <h2 id="assistant-purpose">
      Задайте вопрос по доступным документам
    </h2>
    <p v-if="items.length">
      Напишите свой вопрос или выберите пример. При необходимости отредактируйте текст и нажмите «Отправить».
    </p>
    <p v-else>
      Введите вопрос и нажмите «Отправить».
    </p>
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
          class="session-button"
          type="button"
          :disabled="loading || disabled"
          @click="$emit('choose', item.question)"
        >
          {{ item.question }}
        </button>
      </li>
    </ul>
  </section>
</template>
