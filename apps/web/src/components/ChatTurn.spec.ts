import { mount } from "@vue/test-utils";
import { expect, it } from "vitest";
import ChatTurn from "@/components/ChatTurn.vue";
import { reply, source } from "@/test/chat";
import type { TurnView } from "@/api/types";
import { HELP_MESSAGE } from "@/api/types";

const notice = "Учебный пример; вымышленный материал, не официальный документ.";
const demoOrigin = { kind: "synthetic_demo" as const, publisher: "Демонстрационный корпус", source_url: null,
  retrieved_at: null, published_on: null, source_sha256: "a".repeat(64), transformation_revision: "v1" };

it("omits_only_the_leading_demo_label_in_an_entirely_attributed_demo_answer", async () => {
  const quoted = `Текст документа.\n\n${notice}`;
  const answer = `${notice}\n\n${quoted}`;
  const synthetic = { ...source, origin: demoOrigin };
  const turn = { ...reply.turn, state: "available" as const, message: null, user_input: notice, answer, sources: [synthetic] };
  const wrapper = mount(ChatTurn, { props: { turn } });
  expect(wrapper.get('[aria-label="Вопрос"] p').text()).toBe(notice);
  expect(wrapper.findAll(".answer-body p").map(p => p.text())).toEqual(["Текст документа.", notice]);
  await wrapper.setProps({ turn: { ...turn, sources: [synthetic, { ...synthetic, origin: null }] } });
  expect(wrapper.findAll(".answer-body p").map(p => p.text())).toEqual([notice, "Текст документа.", notice]);
});

it("keeps historical wording while hiding the repeated host prefix in a fully attributed answer", async () => {
  const history = "Из ранее сохранённого ответа.";
  const text = "Срок согласования составляет два рабочих дня.";
  const answer = [history, notice, notice, text, notice].join("\n\n");
  const synthetic = { ...source, origin: demoOrigin };
  const turn = { ...reply.turn, state: "available" as const, message: null, user_input: notice, answer, sources: [synthetic] };
  const wrapper = mount(ChatTurn, { props: { turn } });
  expect(wrapper.findAll(".answer-body p").map(p => p.text())).toEqual([history, text, notice]);
  await wrapper.setProps({ turn: { ...turn, sources: [source] } });
  expect(wrapper.findAll(".answer-body p").map(p => p.text())).toEqual([history, notice, notice, text, notice]);
});

it("folds only an exact stored repetition of a currently quoted synthetic passage", async () => {
  const text = "Срок согласования составляет два рабочих дня.";
  const history = "Из ранее сохранённого ответа.";
  const answer = [notice, text, history, notice, notice, text].join("\n\n");
  const turn = { ...reply.turn, state: "available" as const, message: null, user_input: notice,
    answer, sources: [{ ...source, origin: demoOrigin }] };
  const wrapper = mount(ChatTurn, { props: { turn } });
  expect(wrapper.get(".answer-body").text()).toBe(text);
  await wrapper.setProps({ turn: { ...turn, answer: answer + " Дополнение." } });
  expect(wrapper.findAll(".answer-body p").map(p => p.text()))
    .toEqual([text, history, notice, notice, text + " Дополнение."]);
});

it("keeps a matched publication heading available without displacing the requested fact", async () => {
  const heading = "Компания Пример\nРегламент\nDOC-4 · Редакция от 17 июня 2026 года\n\nПолучение оборудования";
  const fact = "Ноутбук выдаёт дежурный инженер.";
  const answer = [notice, heading, fact].join("\n\n");
  const turn = { ...reply.turn, state: "available" as const, message: null, user_input: heading,
    answer, sources: [{ ...source, origin: demoOrigin }] };
  const wrapper = mount(ChatTurn, { props: { turn } });
  expect(wrapper.get(".answer-body").text()).toBe(fact);
  expect(wrapper.get("details").attributes("open")).toBeUndefined();
  expect(wrapper.get("details p").text()).toBe(heading);
  expect(wrapper.get('[aria-label="Вопрос"] p').text()).toBe(heading);
  await wrapper.setProps({ turn: { ...turn, state: "unavailable", answer: null, sources: [],
    user_input: "Когда?", message: "Ответ недоступен: права на один из источников изменились." } });
  expect(wrapper.find("details").exists()).toBe(false);
  expect(wrapper.text()).not.toContain("Регламент");
  expect(wrapper.text()).not.toContain(fact);
});

it("does not collapse ambiguous, incomplete, untrusted or substantive text", async () => {
  const header = "Компания Пример\n\nРегламент\n\nD-4 · Редакция от 17 июня 2026 года";
  const fact = "На заявку ответят в течение часа.";
  const answer = [notice, header, fact, "Без выходных."].join("\n\n");
  const synthetic = { ...source, origin: demoOrigin };
  const turn = { ...reply.turn, state: "available" as const, message: null, user_input: "Вопрос",
    answer, sources: [synthetic] };
  const wrapper = mount(ChatTurn, { props: { turn } });
  expect(wrapper.get(".answer-body").text()).toContain(fact);
  for (const test of [
    { sources: [{ ...synthetic, title: "Другое название" }] }, { sources: [source] },
    { sources: [synthetic, source] }, { answer: header }, { answer: notice + "\n\n" + header },
    { answer: answer.replace("Редакция", "Отмена") }, { answer: fact + "\n\n" + answer },
  ]) {
    await wrapper.setProps({ turn: { ...turn, ...test } });
    expect(wrapper.find("details").exists()).toBe(false);
    expect(wrapper.get(".answer-body").text()).toContain("Регламент");
  }
});

it("llm_url_is_plain_text", () => {
  const wrapper = mount(ChatTurn, { props: {
    turn: { ...reply.turn, state: "available", message: null,
      answer: '<img src=x onerror=alert(1)> https://example.invalid/secret',
      user_input: "Что сказано в документе?" },
  } });
  expect(wrapper.find("img").exists()).toBe(false);
  expect(wrapper.find("a").exists()).toBe(false);
  expect(wrapper.text()).toContain('<img src=x onerror=alert(1)>');
});

it("available_answer_has_semantic_lists_without_model_links", async () => {
  const wrapper = mount(ChatTurn, { props: { turn: { ...reply.turn,
    state: "available", message: null, user_input: "**Вопрос**",
    answer: "1. **Подготовьте заявку**\n2. Откройте [ссылку](javascript:alert(1))\n\n`версия`",
  } } });
  const answer = wrapper.get('[aria-label="Ответ"]');
  expect(answer.findAll("li")).toHaveLength(2);
  expect(answer.get("strong").text()).toBe("Подготовьте заявку");
  expect(answer.get("code").text()).toBe("версия");
  expect(answer.find("a").exists()).toBe(false);
  expect(wrapper.get('[aria-label="Вопрос"]').find("strong").exists()).toBe(false);
  await wrapper.setProps({ turn: { ...reply.turn, state: "unavailable", answer: null, sources: [],
    message: "Ответ недоступен: права на один из источников изменились." } });
  expect(wrapper.find("li, strong, code").exists()).toBe(false);
  expect(wrapper.html()).not.toContain("Подготовьте заявку");
  expect(wrapper.find("button").exists()).toBe(false);
  wrapper.unmount();
});

it.each([
  { ...reply.turn, state: "pending", answer: null, sources: [], message: null },
  { ...reply.turn, state: "neutral", answer: null, sources: [], message: "Нет доступных источников для ответа." },
  { ...reply.turn, state: "neutral", answer: null, sources: [], message: HELP_MESSAGE },
] satisfies readonly TurnView[])("renders $state without an answer-source action", turn => {
  const wrapper = mount(ChatTurn, { props: { turn } });
  expect(wrapper.get('[aria-label="Ответ"]').text()).not.toContain("Защищённый ответ");
  expect(wrapper.find("button").exists()).toBe(false);
  expect(wrapper.find('[role="status"]').exists()).toBe(false);
  expect(wrapper.get('[aria-label="Ответ"] p').text().length).toBeGreaterThan(0);
  wrapper.unmount();
});

it("replacing_an_available_turn_unmounts_answer_and_source_controls", async () => {
  const wrapper = mount(ChatTurn, { props: { turn: reply.turn, selected: true } });
  expect(wrapper.text()).toContain("Защищённый ответ");
  expect(wrapper.get("button").attributes("aria-pressed")).toBe("true");

  await wrapper.setProps({ turn: { ...reply.turn, state: "unavailable", answer: null, sources: [],
    message: "Ответ недоступен: права на один из источников изменились." } });

  expect(wrapper.get('[aria-label="Вопрос"]').text()).toContain("Вопрос");
  expect(wrapper.html()).not.toContain("Защищённый ответ");
  expect(wrapper.find("button").exists()).toBe(false);
  expect(wrapper.get('[role="status"]').text()).toContain("Ответ недоступен");
  wrapper.unmount();
});
