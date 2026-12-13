<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { chatApi } from "@/api/chat";
import type { ThreadView } from "@/api/types";
import { demoApi } from "@/api/demo";
import { createAssistantGuidance } from "@/composables/useAssistantGuidance";
import { routeToCreatedThread } from "@/composables/createdThreadRoute";
import { createChatState } from "@/composables/useChat";
import { useSession } from "@/composables/sessionContext";
import AppShell from "@/components/AppShell.vue";
import ActionIcon from "@/components/ActionIcon.vue";
import AssistantWelcome from "@/components/AssistantWelcome.vue";
import ChatComposer from "@/components/ChatComposer.vue";
import ChatTurn from "@/components/ChatTurn.vue";
import PendingQuestion from "@/components/PendingQuestion.vue";
import RequestProgress from "@/components/RequestProgress.vue";
import SourceList from "@/components/SourceList.vue";
import SourceInspector from "@/components/SourceInspector.vue";
import "@/styles/chat.css";
const route = useRoute();
const router = useRouter();
const session = useSession();
const chat = createChatState(chatApi, session, id => routeToCreatedThread(router, session, id));
const guidance = createAssistantGuidance(demoApi, session);
const draft = ref("");
const composer = ref<{ focus(): void } | null>(null);
const inspectorPanel = ref<HTMLElement | null>(null);
const transcript = ref<HTMLElement | null>(null);
const threadTime = new Intl.DateTimeFormat("ru", { dateStyle: "short", timeStyle: "medium" });
const recentThreads = computed(() => {
  const recent = new Map<string, ThreadView>();
  const current = chat.thread.value;
  for (const item of chat.threads.value) {
    const title = item.title.trim();
    if (!title || item.id === current?.id || title === current?.title.trim() || recent.has(title)) continue;
    recent.set(title, item);
    if (recent.size === 6) break;
  }
  return [...recent.values()];
});
const history = computed(() => {
  const counts = new Map<string, number>();
  for (const { title } of chat.threads.value) counts.set(title, (counts.get(title) ?? 0) + 1);
  return chat.threads.value.map(({ id, title, created_at }) => {
    const created = Date.parse(created_at);
    const repeat = (counts.get(title) ?? 0) > 1 && Number.isFinite(created);
    return { id, label: repeat ? title + " · " + threadTime.format(created) : title };
  });
});
const welcome = computed(() => !chat.pendingSubmission.value && !chat.restoredId.value && !chat.thread.value?.turns.length
  && (route.params["threadId"] === undefined || chat.thread.value !== null));
const heading = computed(() => {
  const current = chat.thread.value;
  if (!current) return "Новый диалог";
  const summary = chat.threads.value.find(item => item.id === current.id && item.revision === current.revision);
  return summary?.title ?? current.title;
});
const localPending = computed(() => {
  const pending = chat.pendingSubmission.value;
  return pending && !chat.thread.value?.turns.some(turn => turn.request_id === pending.request_id) ? pending : null;
});
let viewEpoch = 0;
watch(() => route.params["threadId"], async (id) => {
  if (typeof id === "string" && id === chat.thread.value?.id) return;
  const current = ++viewEpoch;
  guidance.clear();
  draft.value = "";
  if (typeof id === "string") await chat.loadThread(id);
  else chat.newThread();
  if (current !== viewEpoch) return;
  await chat.listThreads();
  if (current === viewEpoch && welcome.value) await guidance.refresh();
}, { immediate: true });
function refreshGuidance() {
  if (welcome.value && !chat.loading.value && !chat.sending.value) void guidance.refresh();
}
onMounted(() => { window.addEventListener("focus", refreshGuidance); });
onBeforeUnmount(() => {
  viewEpoch += 1;
  window.removeEventListener("focus", refreshGuidance);
  guidance.dispose(); chat.dispose();
});
async function chooseQuestion(question: string) {
  if (chat.loading.value || chat.sending.value || chat.retryRequest.value !== null) return;
  draft.value = question;
  await nextTick();
  composer.value?.focus();
}
async function newConversation() {
  viewEpoch += 1;
  guidance.clear(); draft.value = "";
  chat.newThread();
  if (route.params["threadId"] !== undefined) { await router.push("/chat"); return; }
  await guidance.refresh();
}
async function chooseThread(event: Event) {
  if (!(event.target instanceof HTMLSelectElement)) return;
  await router.push(event.target.value ? `/chat/${event.target.value}` : "/chat");
}
async function refresh() {
  const current = ++viewEpoch;
  guidance.clear();
  const id = chat.thread.value?.id ?? route.params["threadId"];
  if (typeof id === "string") await chat.loadThread(id);
  if (current !== viewEpoch) return;
  await chat.listThreads();
  if (current === viewEpoch && welcome.value) await guidance.refresh();
}
async function send(input: string) {
  await chat.sendQuestion(input);
}
async function retry() {
  await chat.retry();
}
watch(chat.completedSubmission, (result) => {
  if (!result || chat.thread.value?.id !== result.threadId || chat.retryRequest.value !== null) return;
  if (draft.value === result.userInput) draft.value = "";
});

watch(() => localPending.value?.request_id ?? chat.thread.value?.turns.at(-1)?.id, async (id) => {
  if (!id) return;
  await nextTick();
  const last = transcript.value?.lastElementChild;
  if (last?.getClientRects().length) last.scrollIntoView({ block: "nearest" });
});
async function selectTurn(id: string) {
  chat.selectTurn(id);
  await nextTick();
  inspectorPanel.value?.focus();
  inspectorPanel.value?.scrollIntoView({ block: "nearest" });
}
</script>

<template>
  <AppShell :show-context="chat.sources.value.length > 0">
    <template #sidebar>
      <nav
        v-if="recentThreads.length"
        class="chat-recent"
        aria-label="Недавние диалоги"
      >
        <h2>Недавние</h2>
        <RouterLink
          v-for="item in recentThreads"
          :key="item.id"
          :title="item.title"
          :to="'/chat/' + item.id"
        >
          {{ item.title }}
        </RouterLink>
      </nav>
    </template>
    <div
      class="chat-workspace"
      :class="{ 'chat-workspace--start': welcome }"
    >
      <header class="chat-header">
        <h1
          v-if="!welcome"
          class="sr-only"
        >
          {{ heading }}
        </h1>
        <div class="chat-toolbar">
          <label
            for="thread-choice"
            class="sr-only"
          >Диалог</label>
          <ActionIcon name="history" />
          <select
            id="thread-choice"
            :title="heading"
            :value="chat.thread.value?.id ?? ''"
            @change="chooseThread"
          >
            <option value="">
              История диалогов
            </option>
            <option
              v-for="item in history"
              :key="item.id"
              :value="item.id"
            >
              {{ item.label }}
            </option>
          </select>
          <button
            class="session-button"
            type="button"
            title="Новый диалог"
            @click="newConversation"
          >
            <ActionIcon name="add" />
            <span>Новый</span>
          </button>
          <button
            class="session-button"
            type="button"
            title="Обновить"
            :disabled="chat.loading.value"
            @click="refresh"
          >
            <ActionIcon name="refresh" />
            <span class="sr-only">Обновить</span>
          </button>
        </div>
      </header>
      <div
        v-if="!welcome"
        ref="transcript"
        class="chat-transcript"
        :aria-busy="chat.loading.value"
      >
        <p
          v-if="chat.loading.value"
          role="status"
        >
          Загружаем диалог…
        </p>
        <ChatTurn
          v-for="turn in chat.thread.value?.turns ?? []"
          :key="turn.id"
          :turn="turn"
          :selected="chat.selectedTurn.value === turn.id"
          @select="selectTurn(turn.id)"
        >
          <template #pending>
            <RequestProgress
              v-if="chat.pendingSubmission.value?.request_id === turn.request_id || chat.restoredId.value === turn.request_id"
              :phase="chat.progress.phase.value"
              :elapsed="chat.progress.elapsed.value"
            />
            <p v-else>
              Ответ ещё готовится. Обновите диалог позже.
            </p>
          </template>
        </ChatTurn>
        <RequestProgress
          v-if="chat.restoredId.value && !chat.thread.value?.turns.some(turn => turn.request_id === chat.restoredId.value)"
          :phase="chat.progress.phase.value"
          :elapsed="chat.progress.elapsed.value"
        />
        <PendingQuestion
          v-if="localPending"
          :input="localPending.user_input"
          :phase="chat.progress.phase.value"
          :elapsed="chat.progress.elapsed.value"
        />
      </div>
      <div
        v-if="chat.message.value"
        class="chat-feedback"
        role="status"
      >
        {{ chat.message.value }}
      </div>
      <div
        v-if="chat.retryRequest.value && !chat.sending.value"
        class="chat-retry"
      >
        <button
          class="session-button"
          type="button"
          :disabled="chat.loading.value"
          @click="retry"
        >
          Повторить тот же запрос
        </button>
        <button
          class="session-button"
          type="button"
          :disabled="chat.loading.value"
          @click="chat.loadThread(chat.retryRequest.value.threadId, true)"
        >
          Проверить историю и продолжить
        </button>
      </div>
      <div
        class="chat-compose-area"
        :class="{ 'chat-empty': welcome }"
      >
        <h1 v-if="welcome">
          Что найти в документах?
        </h1>
        <ChatComposer
          ref="composer"
          v-model="draft"
          :disabled="chat.loading.value || chat.sending.value || chat.retryRequest.value !== null
            || (route.params['threadId'] !== undefined && chat.thread.value === null)"
          :sending="chat.sending.value"
          @send="send"
          @cancel="chat.cancel"
        />
        <AssistantWelcome
          v-if="welcome"
          :items="guidance.items.value"
          :system="guidance.system.value"
          :loading="guidance.loading.value"
          :disabled="chat.sending.value || chat.retryRequest.value !== null"
          :message="guidance.message.value"
          @choose="chooseQuestion"
        />
      </div>
    </div>
    <template #context>
      <div
        ref="inspectorPanel"
        class="chat-sources"
        tabindex="-1"
        aria-label="Источники выбранного ответа"
      >
        <SourceList
          :sources="chat.sources.value"
          :selected="chat.inspector.selected.value?.chunk_id ?? null"
          @select="chat.inspector.open"
        />
        <SourceInspector
          :content="chat.inspector.content.value"
          :busy="chat.inspector.busy.value"
          :message="chat.inspector.message.value"
          @close="chat.inspector.clear"
        />
      </div>
    </template>
  </AppShell>
</template>
