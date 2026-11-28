<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from "vue";
import { demoApi, type SystemStatus } from "@/api/demo";
import { ApiError } from "@/api/errors";
import { protectedResult } from "@/api/protectedResult";
import { useSession } from "@/composables/sessionContext";

defineEmits<{ close: [] }>();
const session = useSession();
const dialog = ref<HTMLDialogElement | null>(null);
const controller = new AbortController();
const status = ref<SystemStatus | null>(null);
const checkedAt = ref("");
const feedback = ref("Проверяем модель и поиск…");
const modelStates = {
  ready: "Готова", unavailable: "Недоступна", disabled: "Отключена", test: "Тестовый режим",
} satisfies Record<SystemStatus["model"]["state"], string>;

onMounted(async () => {
  dialog.value?.showModal();
  try {
    const result = await session.runProtected(signal => protectedResult(() =>
      demoApi.status(AbortSignal.any([controller.signal, signal]))));
    if (controller.signal.aborted) return;
    if (result.ok) {
      status.value = result.value;
      checkedAt.value = new Date().toLocaleTimeString("ru-RU");
      return;
    }
  } catch (error) {
    if (!(error instanceof ApiError)) throw error;
  }
  feedback.value = "Не удалось проверить состояние модели и поиска.";
});
onBeforeUnmount(() => { controller.abort(); });
</script>

<template>
  <dialog
    ref="dialog"
    class="about-dialog"
    aria-labelledby="about-title"
    @close="$emit('close')"
  >
    <h2 id="about-title">
      О системе
    </h2>
    <p>Помощник ищет ответы в документах, доступных вашей учётной записи.</p>
    <p>В демонстрационной базе собраны внутренние документы вымышленной компании.</p>
    <div role="status">
      <template v-if="status">
        <dl class="about-dialog__status">
          <dt>Модель</dt><dd>{{ modelStates[status.model.state] }}</dd>
          <dt>Поиск</dt><dd>{{ status.search.state === "ready" ? "Доступен" : "Недоступен" }}</dd>
        </dl>
        <p class="about-dialog__checked">
          Проверено в {{ checkedAt }}
        </p>
      </template>
      <p v-else>
        {{ feedback }}
      </p>
    </div>
    <button
      type="button"
      class="session-button"
      @click="dialog?.close()"
    >
      Закрыть
    </button>
  </dialog>
</template>

<style scoped>
.about-dialog {
  max-inline-size: min(var(--measure-session), calc(100% - 2 * var(--space-4)));
  padding: var(--space-5);
  border: var(--border-size-thin) solid var(--color-border);
  border-radius: var(--radius-surface);
  color: var(--color-text-primary);
  background: var(--color-surface-primary);
}
.about-dialog h2 { margin: 0; font-size: var(--font-size-section); }
.about-dialog__status {
  display: grid;
  grid-template-columns: auto 1fr;
  gap: var(--space-1) var(--space-4);
  padding-block-start: var(--space-3);
  border-block-start: var(--border-size-thin) solid var(--color-border);
}
.about-dialog__status dd { margin: 0; }
.about-dialog__status dt, .about-dialog__checked { color: var(--color-text-secondary); }
.about-dialog__checked { font-size: var(--font-size-label); }
</style>
