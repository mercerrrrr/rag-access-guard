import { flushPromises, mount } from "@vue/test-utils";
import { createMemoryHistory, createRouter } from "vue-router";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { chatApi } from "@/api/chat";
import { demoApi } from "@/api/demo";
import { ApiError } from "@/api/errors";
import type { MessageRequest, MessageResponse } from "@/api/types";
import { sessionKey } from "@/composables/sessionContext";
import { createSessionState } from "@/composables/useSession";
import { reply, thread } from "@/test/chat";
import { deferred, sessionApi } from "@/test/session";
import { profile, system } from "@/test/demo";
import App from "@/App.vue";
import { createAppRouter } from "@/router";
import ChatView from "@/views/ChatView.vue";

beforeEach(() => {
  vi.spyOn(demoApi, "suggestions").mockResolvedValue({ items: [], policy_revision: 0 });
  vi.spyOn(demoApi, "profile").mockResolvedValue(profile);
  vi.spyOn(demoApi, "status").mockResolvedValue(system);
  vi.spyOn(chatApi, "list").mockResolvedValue([thread]);
  vi.spyOn(chatApi, "create").mockResolvedValue(thread);
  vi.spyOn(chatApi, "detail").mockResolvedValue(thread);
  vi.spyOn(chatApi, "status").mockImplementation((_id, requestId) => Promise.resolve({
    request_id: requestId, state: "running", stage: "generation", elapsed_seconds: 1,
  }));
});
afterEach(() => { vi.restoreAllMocks(); vi.useRealTimers(); });
async function mountChat() {
  const session = createSessionState(sessionApi()); await session.refresh();
  const router = createRouter({ history: createMemoryHistory(), routes: [
    { path: "/chat", name: "chat", component: ChatView },
    { path: "/chat/:threadId", name: "chat-thread", component: ChatView },
    { path: "/documents", component: { template: "<p>Документы</p>" } },
  ] });
  await router.push("/chat");
  const wrapper = mount(ChatView, { global: { plugins: [router], provide: { [sessionKey]: session } } });
  await flushPromises(); return { wrapper, router, session };
}

it("shows the server title after the first successful answer without reopening the thread", async () => {
  const question = "Как получить оборудование?";
  const summary = { ...thread, revision: reply.thread_revision, title: question };
  vi.spyOn(chatApi, "list").mockResolvedValueOnce([]).mockResolvedValue([summary]);
  vi.spyOn(chatApi, "send").mockImplementation((_id, body) => Promise.resolve({ ...reply,
    turn: { ...reply.turn, request_id: body.request_id, user_input: question } }));
  const { wrapper } = await mountChat();
  await wrapper.get("textarea").setValue(question);
  await wrapper.get("form").trigger("submit"); await flushPromises();
  expect(wrapper.get("h1").text()).toBe(question);
  expect(wrapper.get("#thread-choice option:checked").text()).toBe(question);
  wrapper.unmount();
});

it("renders escaped pending input and hides welcome before completion", async () => {
  const post = deferred<MessageResponse>(); vi.spyOn(chatApi, "send").mockReturnValue(post.promise);
  const { wrapper } = await mountChat();
  const input = "<img src=x onerror=alert(1)>";
  await wrapper.get("textarea").setValue(input); await wrapper.get("form").trigger("submit"); await flushPromises();
  expect(wrapper.get('[aria-label="Вопрос"]').text()).toContain(input);
  expect(wrapper.find(".chat-empty").exists()).toBe(false);
  expect(wrapper.find(".chat-transcript img").exists()).toBe(false);
  expect(wrapper.text()).not.toContain(reply.turn.answer);
  wrapper.unmount(); post.resolve(reply); await flushPromises();
});

it("keeps elapsed time outside the polite stage region", async () => {
  vi.useFakeTimers(); const post = deferred<MessageResponse>();
  vi.spyOn(chatApi, "send").mockReturnValue(post.promise);
  const { wrapper } = await mountChat();
  await wrapper.get("textarea").setValue("Вопрос"); await wrapper.get("form").trigger("submit"); await flushPromises();
  await vi.advanceTimersByTimeAsync(1000); await flushPromises();
  const stage = wrapper.get('.request-progress [role="status"]');
  expect(stage.attributes("aria-live")).toBe("polite"); expect(stage.text()).toBe("Готовим ответ");
  expect(wrapper.get(".request-progress__elapsed").text()).toContain("1 с");
  expect(stage.find(".request-progress__elapsed").exists()).toBe(false);
  await vi.advanceTimersByTimeAsync(1000); await flushPromises();
  expect(stage.text()).toBe("Готовим ответ");
  wrapper.unmount(); post.resolve(reply); await flushPromises();
});

it("clears the first-question draft and opens history after lost POST recovery", async () => {
  vi.useFakeTimers(); let saved: MessageRequest | undefined;
  vi.spyOn(chatApi, "send").mockImplementation((_id, body) => { saved = body; return Promise.reject(new ApiError(0)); });
  vi.spyOn(chatApi, "status").mockImplementation((_id, requestId) => Promise.resolve({
    request_id: requestId, state: "terminal", stage: null, elapsed_seconds: null,
  }));
  vi.spyOn(chatApi, "detail").mockImplementation(() => Promise.resolve({ ...thread, revision: 1,
    turns: [{ ...reply.turn, request_id: saved?.request_id ?? "", user_input: "Вопрос" }] }));
  const { wrapper, router } = await mountChat();
  await wrapper.get("textarea").setValue("Вопрос"); await wrapper.get("form").trigger("submit"); await flushPromises();
  await vi.advanceTimersByTimeAsync(1000); await flushPromises();
  expect(wrapper.get<HTMLTextAreaElement>("textarea").element.value).toBe("");
  expect(router.currentRoute.value.path).toBe(`/chat/${thread.id}`);
  expect(wrapper.findAll('[aria-label="Вопрос"]')).toHaveLength(1); wrapper.unmount();
});

it("preserves draft and permits editing after a rejected admission", async () => {
  vi.spyOn(chatApi, "send").mockRejectedValue(new ApiError(429, 1, "inference_busy"));
  const { wrapper } = await mountChat();
  await wrapper.get("textarea").setValue("Вопрос  "); await wrapper.get("form").trigger("submit"); await flushPromises();
  expect(wrapper.get<HTMLTextAreaElement>("textarea").element.value).toBe("Вопрос  ");
  expect(wrapper.get("textarea").attributes("disabled")).toBeUndefined();
  expect(wrapper.findAll('[aria-label="Вопрос"]')).toHaveLength(0); wrapper.unmount();
});

it("offers enabled exact retry and history when status expires before POST settles", async () => {
  vi.useFakeTimers(); const post = deferred<MessageResponse>();
  vi.spyOn(chatApi, "send").mockReturnValue(post.promise);
  vi.spyOn(chatApi, "status").mockImplementation((_id, requestId) => Promise.resolve({
    request_id: requestId, state: "expired", stage: null, elapsed_seconds: null,
  }));
  const { wrapper } = await mountChat();
  await wrapper.get("textarea").setValue("Вопрос  "); await wrapper.get("form").trigger("submit"); await flushPromises();
  await vi.advanceTimersByTimeAsync(1000); await flushPromises();
  const actions = wrapper.findAll(".chat-retry button");
  expect(actions).toHaveLength(2); expect(actions.every(action => action.attributes("disabled") === undefined)).toBe(true);
  expect(actions.map(action => action.text())).toEqual(["Повторить тот же запрос", "Проверить историю и продолжить"]);
  expect(wrapper.get(".request-progress [role='status']").text()).toContain("истекло");
  expect(wrapper.get<HTMLTextAreaElement>("textarea").element.value).toBe("Вопрос  ");
  expect(wrapper.findAll('[aria-label="Вопрос"]')).toHaveLength(1);
  wrapper.unmount(); post.resolve(reply); await flushPromises();
});

it("binds the first URL before the POST completes and resumes only from authorized history", async () => {
  vi.useFakeTimers();
  const post = deferred<MessageResponse>();
  let terminal = false;
  let submitted: MessageRequest | undefined;
  const posted = vi.spyOn(chatApi, "send").mockImplementation((_id, body) => { submitted = body; return post.promise; });
  vi.spyOn(chatApi, "detail").mockImplementation(() => {
    if (!submitted) return Promise.resolve(thread);
    const identity = { id: reply.turn.id, request_id: submitted.request_id, user_input: submitted.user_input };
    return Promise.resolve({ ...thread, revision: terminal ? 1 : 0, turns: [terminal ? { ...reply.turn, ...identity } :
      { ...identity, state: "pending", answer: null, sources: [], message: null }] });
  });
  vi.spyOn(chatApi, "status").mockImplementation((_id, request_id) => Promise.resolve(terminal
    ? { request_id, state: "terminal", stage: null, elapsed_seconds: null }
    : { request_id, state: "running", stage: "generation", elapsed_seconds: 1 }));
  const session = createSessionState(sessionApi());
  const router = createAppRouter(createMemoryHistory(), session);
  await router.push("/chat"); await router.isReady();
  const wrapper = mount(App, { global: { plugins: [router], provide: { [sessionKey]: session } } });
  try {
    await flushPromises();
    await wrapper.get("textarea").setValue("Первый вопрос");
    await wrapper.get("form").trigger("submit"); await flushPromises();
    expect(router.currentRoute.value.path).toBe(`/chat/${thread.id}`);
    expect(posted).toHaveBeenCalledTimes(1);
    document.dispatchEvent(new Event("visibilitychange")); await flushPromises();
    expect(wrapper.get('[aria-label="Вопрос"]').text()).toContain("Первый вопрос");
    expect(wrapper.find(".request-progress").exists()).toBe(true);
    post.resolve({ ...reply, turn: { ...reply.turn, state: "available", message: null, answer: "STALE_POST" } }); await flushPromises();
    expect(wrapper.text()).not.toContain("STALE_POST");
    terminal = true; await vi.advanceTimersByTimeAsync(1100); await flushPromises();
    expect(wrapper.text()).toContain(reply.turn.answer);
    expect(wrapper.get(".source-list").text()).toContain("Регламент");
    expect(posted).toHaveBeenCalledTimes(1);
  } finally { wrapper.unmount(); }
});
