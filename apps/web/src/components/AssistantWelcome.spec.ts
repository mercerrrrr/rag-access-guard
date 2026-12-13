import { mount } from "@vue/test-utils";
import { expect, it } from "vitest";
import AssistantWelcome from "@/components/AssistantWelcome.vue";
import { suggestions, system } from "@/test/demo";

const props = { items: suggestions.items, system, loading: false, message: "" };
it("explains_the_document_scope_and_emits_only_the_selected_question", async () => {
  const question = "<img src=x onerror=alert(1)>";
  const wrapper = mount(AssistantWelcome, { props: { ...props, items: [{ id: "q", question }] } });
  expect(wrapper.get("h2").text()).toBe("Примеры вопросов");
  expect(wrapper.get("ul").attributes("aria-label")).toBe("Примеры вопросов по доступным документам");
  expect(wrapper.text()).toContain("Примеры вопросов");
  expect(wrapper.text()).not.toContain("нажмите «Отправить»");
  expect(wrapper.text()).not.toContain("Исследовательский прототип");
  expect(wrapper.find('[role="status"]').exists()).toBe(false);
  expect(wrapper.find("img").exists()).toBe(false); expect(wrapper.find("a").exists()).toBe(false);
  await wrapper.get("button").trigger("click");
  expect(wrapper.emitted("choose")).toEqual([[question]]);
});
it.each([
  { status: { ...system, mode: "test", model: { name: null, state: "test" } }, label: "Тестовый режим: ответы модели отключены" },
  { status: { ...system, mode: "disabled", model: { name: null, state: "disabled" } }, label: "Модель недоступна" },
  { status: { ...system, model: { name: "audited", state: "unavailable" } }, label: "Модель недоступна" },
] as const)("shows_honest_model_state_$label", ({ status, label }) => {
  const wrapper = mount(AssistantWelcome, { props: { ...props, system: status } });
  expect(wrapper.get('[role="status"]').text()).toContain(label);
});
it("loading_unknown_and_search_unavailable_are_explicit_without_invented_examples", async () => {
  const wrapper = mount(AssistantWelcome, { props: { ...props, items: [], system: null, loading: true } });
  expect(wrapper.text()).toContain("Проверяем состояние модели"); expect(wrapper.find("button").exists()).toBe(false);
  await wrapper.setProps({ loading: false, message: "Не удалось загрузить подсказки. Повторите обновление." });
  expect(wrapper.text()).toContain("Состояние модели неизвестно");
  expect(wrapper.find("h2").exists()).toBe(false);
  expect(wrapper.find("ul").exists()).toBe(false);
  expect(wrapper.text()).not.toContain("Примеры вопросов");
  await wrapper.setProps({ system: { ...system, search: { state: "unavailable" } } });
  expect(wrapper.text()).toContain("Поиск по документам недоступен");
});
it("disabled_composer_does_not_offer_an_active_question_action", () => {
  const wrapper = mount(AssistantWelcome, { props: { ...props, disabled: true } });
  expect(wrapper.get<HTMLButtonElement>("button").element.disabled).toBe(true);
});
