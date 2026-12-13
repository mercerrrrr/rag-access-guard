import { mount } from "@vue/test-utils";
import { expect, it } from "vitest";
import DocumentList from "@/components/DocumentList.vue";
import { document } from "@/test/documents";

it("selects_document_by_id_without_linkifying_untrusted_title", async () => {
  const wrapper = mount(DocumentList, { props: { documents: [{ ...document, title: "<script>test</script>" }], selectedId: null, busy: false } });
  await wrapper.get("button").trigger("click");
  expect(wrapper.emitted("select")).toEqual([[document.id]]);
  expect(wrapper.find("script").exists()).toBe(false);
  expect(wrapper.text()).toContain("<script>test</script>");
});

it("empty_registry_is_explicit", () => {
  const wrapper = mount(DocumentList, { props: { documents: [], selectedId: null, busy: false } });
  expect(wrapper.text()).toContain("Документов нет");
  expect(wrapper.find("button").exists()).toBe(false);
});

it("filters the current registry by title and forgets entries removed on refresh", async () => {
  const first = { ...document, title: "Приём обращения" };
  const second = { ...document, title: "Порядок отпуска", id: "00000000-0000-4000-8000-000000000033" };
  const wrapper = mount(DocumentList, { props: {
    documents: [first, second], selectedId: null, busy: false,
  } });
  const filter = wrapper.get('input[type="search"]');
  await filter.setValue("  ПРИЕМ ");
  expect(wrapper.text()).toContain(first.title);
  expect(wrapper.text()).not.toContain(second.title);
  await wrapper.get('[data-action="select-document"]').trigger("click");
  expect(wrapper.emitted("select")).toEqual([[first.id]]);
  await wrapper.setProps({ documents: [second] });
  expect(wrapper.html()).not.toContain(first.title);
  expect(wrapper.get('[role="status"]').text()).toContain("Ничего не найдено");
  await wrapper.get('button[aria-label="Очистить поиск"]').trigger("click");
  expect(wrapper.text()).toContain(second.title);
  expect(wrapper.text()).not.toContain(first.title);
  await wrapper.setProps({ documents: [] });
  expect(wrapper.find('input[type="search"]').exists()).toBe(false);
  wrapper.unmount();
});

it("keeps_publication_details_out_of_the_document_picker", async () => {
  const origin = { kind: "synthetic_demo" as const, publisher: "Учебный демонстрационный корпус",
    source_url: null, retrieved_at: null, published_on: null, source_sha256: "a".repeat(64),
    transformation_revision: "v1" };
  const wrapper = mount(DocumentList, { props: {
    documents: [{ ...document, origin }], selectedId: null, busy: false,
  } });
  expect(wrapper.get("button").text()).toContain(document.title);
  expect(wrapper.text()).not.toContain(origin.publisher);
  await wrapper.setProps({ documents: [] });
  expect(wrapper.find(".source-origin").exists()).toBe(false);
  expect(wrapper.text()).not.toContain(origin.publisher);
  wrapper.unmount();
});
