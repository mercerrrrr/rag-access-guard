<script setup lang="ts">
import { computed } from "vue";
import type { TurnView } from "@/api/types";
import UnavailableAnswer from "@/components/UnavailableAnswer.vue";
import AnswerBody from "@/components/AnswerBody.vue";
import ActionIcon from "@/components/ActionIcon.vue";
const props = defineProps<{ readonly turn: TurnView;
  readonly selected?: boolean }>();
defineEmits<{ select: [] }>();
const demoPrefix = "Учебный пример; вымышленный материал, не официальный документ.\n\n";

const historyPrefix = "Из ранее сохранённого ответа.\n\n";

function visibleAnswer(turn: Extract<TurnView, { state: "available" }>): string {
  const { answer, sources } = turn;
  if (!sources.length || !sources.every(source => source.origin?.kind === "synthetic_demo")) return answer;
  if (answer.startsWith(historyPrefix + demoPrefix)) {
    const body = answer.slice(historyPrefix.length + demoPrefix.length);
    return historyPrefix + (body.startsWith(demoPrefix) ? body.slice(demoPrefix.length) : body);
  }
  if (!answer.startsWith(demoPrefix)) return answer;
  const body = answer.slice(demoPrefix.length);
  const separator = "\n\n" + historyPrefix + demoPrefix;
  const first = body.indexOf(separator);
  if (first > 0) {
    const current = body.slice(0, first);
    const previous = body.slice(first + separator.length);
    if (previous === current || previous === demoPrefix + current) return current;
  }
  return body;
}

const excerpt = computed(() => {
  const { turn } = props;
  if (turn.state !== "available") return null;
  const text = visibleAnswer(turn);
  const [source] = turn.sources;
  if (turn.sources.length !== 1 || source?.origin?.kind !== "synthetic_demo") return { text };
  // Only fold a cover that matches the authorized document. Keep the section visible.
  const cover = /^Компания [^\n]{1,120}\n{1,2}([^\n]{1,240})\n{1,2}[\p{L}\d.-]{1,32} · Редакция от \d{1,2} [а-яё]{3,8} \d{4} года\n{1,2}([\p{L}][\p{L} -]{0,64})\n{1,2}/u.exec(text);
  if (!cover || cover[1] !== source.title) return { text };
  const body = text.slice(cover[0].length);
  return body.trim() ? { text: body, section: cover[2], heading: cover[0].trimEnd() } : { text };
});

</script>

<template>
  <article class="chat-turn">
    <section aria-label="Вопрос">
      <h2>Вы</h2><p>{{ turn.user_input }}</p>
    </section>
    <section aria-label="Ответ">
      <div class="answer-heading">
        <h2>Ответ</h2>
        <details v-if="excerpt?.heading">
          <summary title="Заголовок документа">
            {{ excerpt.section }}
          </summary>
          <p>{{ excerpt.heading }}</p>
        </details>
      </div>
      <UnavailableAnswer v-if="turn.state === 'unavailable'" />
      <AnswerBody
        v-else-if="excerpt"
        :text="excerpt.text"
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
      class="session-button chat-references"
      type="button"
      :aria-pressed="selected ?? false"
      @click="$emit('select')"
    >
      <ActionIcon name="reference" />
      <span>Источники ответа ({{ turn.sources.length }})</span>
    </button>
  </article>
</template>
