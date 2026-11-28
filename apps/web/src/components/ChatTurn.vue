<script setup lang="ts">
import type { TurnView } from "@/api/types";
import UnavailableAnswer from "@/components/UnavailableAnswer.vue";
import AnswerBody from "@/components/AnswerBody.vue";
defineProps<{ readonly turn: TurnView;
  readonly selected?: boolean }>();
defineEmits<{ select: [] }>();
const demoPrefix = "Учебный пример; вымышленный материал, не официальный документ.\n\n";

function visibleAnswer(turn: Extract<TurnView, { state: "available" }>): string {
  if (turn.answer.startsWith(demoPrefix) && turn.sources.every(source => source.origin?.kind === "synthetic_demo")) {
    return turn.answer.slice(demoPrefix.length);
  }
  return turn.answer;
}

</script>

<template>
  <article class="chat-turn">
    <section aria-label="Вопрос">
      <h3>Вы</h3><p>{{ turn.user_input }}</p>
    </section>
    <section aria-label="Ответ">
      <h3>Ответ</h3>
      <UnavailableAnswer v-if="turn.state === 'unavailable'" />
      <AnswerBody
        v-else-if="turn.state === 'available'"
        :text="visibleAnswer(turn)"
      />
      <slot
        v-else-if="turn.state === 'pending'"
        name="pending"
      >
        <p>Ответ ещё готовится. Обновите диалог позже.</p>
      </slot>
      <p v-else-if="turn.state === 'neutral'">
        {{ turn.message }}
      </p>
    </section>
    <button
      v-if="turn.state === 'available'"
      class="session-button"
      type="button"
      :aria-pressed="selected ?? false"
      @click="$emit('select')"
    >
      Источники ответа ({{ turn.sources.length }})
    </button>
  </article>
</template>
