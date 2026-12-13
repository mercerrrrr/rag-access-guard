<script setup lang="ts">
import { ref } from "vue";
import ActionIcon from "@/components/ActionIcon.vue";
const input = defineModel<string>({ default: "" });
const props = defineProps<{ readonly disabled: boolean; readonly sending: boolean }>();
const emit = defineEmits<{ send: [input: string]; cancel: [] }>();
const textarea = ref<HTMLTextAreaElement | null>(null);
defineExpose({ focus: () => textarea.value?.focus() });
function submit() { if (!props.disabled && input.value.trim()) emit("send", input.value); }
function keydown(event: KeyboardEvent) {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    submit();
  }
}
</script>

<template>
  <form
    class="chat-composer"
    @submit.prevent="submit"
  >
    <label
      class="sr-only"
      for="chat-question"
    >Вопрос по документам</label>
    <textarea
      id="chat-question"
      ref="textarea"
      v-model="input"
      rows="2"
      :disabled="disabled"
      aria-describedby="chat-input-hint"
      placeholder="Задайте вопрос по доступным документам"
      @keydown="keydown"
    />
    <div class="chat-composer__actions">
      <p
        id="chat-input-hint"
        class="chat-hint"
      >
        <kbd>Enter</kbd> отправить <kbd>Shift + Enter</kbd> новая строка
      </p>
      <button
        v-if="sending"
        class="session-button"
        type="button"
        @click="$emit('cancel')"
      >
        Остановить ожидание
      </button>
      <button
        v-else
        class="session-button session-button--primary"
        type="submit"
        :disabled="disabled || !input.trim()"
      >
        Отправить
        <ActionIcon name="send" />
      </button>
    </div>
  </form>
</template>
