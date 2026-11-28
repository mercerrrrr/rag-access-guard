import { mount } from "@vue/test-utils";
import { expect, it } from "vitest";
import SourceList from "@/components/SourceList.vue";
import { source } from "@/test/chat";

it("lists_reauthorized_source_titles_without_repeating_publication_metadata", () => {
  const wrapper = mount(SourceList, { props: { sources: [{ ...source, origin: {
    kind: "synthetic_demo", publisher: "Учебный корпус", source_url: null,
    retrieved_at: null, published_on: null, source_sha256: "a".repeat(64),
    transformation_revision: "v1",
  } }], selected: null } });
  expect(wrapper.get("button").text()).toContain(source.title);
  expect(wrapper.text()).not.toContain("Учебный корпус");
  expect(wrapper.text()).not.toContain("Проверено по ревизии");
  wrapper.unmount();
});

it("source_selection_uses_a_native_button_and_server_witness", async () => {
  const wrapper = mount(SourceList, { props: { sources: [source], selected: source.chunk_id } });
  expect(wrapper.find("button").exists()).toBe(true);
  const button = wrapper.get("button");
  expect(button.attributes("aria-pressed")).toBe("true");
  await button.trigger("click");
  expect(wrapper.emitted("select")).toEqual([[source]]);
  expect(wrapper.find("a").exists()).toBe(false);
});
