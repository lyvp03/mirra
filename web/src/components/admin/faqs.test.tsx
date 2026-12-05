// WPRD-05: the FAQ and policy screen A07 (UC21; plan C8 D1) on the C3 routes `/admin/faqs`:
// tabs, the shown switch, writing, editing and deleting, against a fake core-api.
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { fakeCore, json, problem, signedInRoutes, type Call } from "@/test/core";
import { STAFF } from "@/test/admin";
import { adminFaq, FAQ_ID } from "@/test/products";
import { renderApp } from "@/test/render";
import type { AdminFaq } from "@/lib/admin/faqs";

import vi_ from "../../../messages/vi.json";
import { FaqsScreen } from "./faqs";

vi.mock("next/navigation", () => ({
  usePathname: () => "/admin/faqs",
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
}));

const t = vi_.admin.faqs;
const LIST = "GET /admin/faqs?kind=FAQ";
const ONE = `/admin/faqs/${FAQ_ID}`;
const dialog = () => within(screen.getByRole("dialog"));
const bodies = (core: ReturnType<typeof fakeCore>, route: string) =>
  core.calls.filter((call: Call) => call.route === route).map((call) => call.body);

afterEach(() => vi.clearAllMocks());

/** A core holding `items`, changed by the writes as core would. */
function faqCore(items: AdminFaq[], extra: Parameters<typeof fakeCore>[0] = {}) {
  let rows = [...items];
  return fakeCore({
    ...signedInRoutes(STAFF),
    [LIST]: () => json(200, { items: rows.filter((row) => row.kind === "FAQ") }),
    "GET /admin/faqs?kind=POLICY": () => json(200, { items: rows.filter((row) => row.kind === "POLICY") }),
    "POST /admin/faqs": (call) => {
      const row = adminFaq({ ...(call.body as Partial<AdminFaq>), id: "fa9-new" });
      rows = [...rows, row];
      return json(201, row);
    },
    [`PATCH ${ONE}`]: (call) => {
      rows = rows.map((row) => (row.id === FAQ_ID ? { ...row, ...(call.body as Partial<AdminFaq>) } : row));
      return json(200, rows.find((row) => row.id === FAQ_ID));
    },
    [`DELETE ${ONE}`]: () => {
      rows = rows.filter((row) => row.id !== FAQ_ID);
      return json(204);
    },
    ...extra,
  });
}

describe("the FAQ and policy screen A07 (WPRD-05)", () => {
  it("lists the entries of a tab and hides one with its switch", async () => {
    const core = faqCore([adminFaq(), adminFaq({ id: "other", kind: "POLICY", question: "Đổi trả" })]);
    renderApp(<FaqsScreen kind="FAQ" />, core);

    const table = within(await screen.findByRole("table", { name: t.table }));
    const row = table.getAllByRole("row")[1];
    expect(table.getAllByRole("row")).toHaveLength(2);
    expect(within(row).getByText(adminFaq().answer)).toBeInTheDocument();
    const tabs = within(screen.getByRole("navigation", { name: t.tabs }));
    expect(tabs.getByRole("link", { name: t.kinds.FAQ })).toHaveAttribute("aria-current", "page");
    expect(tabs.getByRole("link", { name: t.kinds.POLICY })).toHaveAttribute("href", "/admin/faqs?kind=POLICY");

    const shown = within(row).getByRole("switch", { name: `Hiển thị “${adminFaq().question}”` });
    expect(shown).toHaveAttribute("aria-checked", "true");
    fireEvent.click(shown);
    expect(await screen.findByText(`Đã ẩn “${adminFaq().question}”.`)).toBeInTheDocument();
    expect(bodies(core, `PATCH ${ONE}`)).toEqual([{ active: false }]);
    await waitFor(() => expect(shown).toHaveAttribute("aria-checked", "false"));
  });

  it("asks for the policies on their tab", async () => {
    const core = faqCore([adminFaq({ kind: "POLICY", question: "Chính sách đổi trả" })]);
    renderApp(<FaqsScreen kind="POLICY" />, core);

    expect(await screen.findByText("Chính sách đổi trả")).toBeInTheDocument();
    expect(core.count("GET /admin/faqs?kind=POLICY")).toBe(1);
    expect(core.count(LIST)).toBe(0);
  });

  it("writes a new entry after checking it like core", async () => {
    const core = faqCore([]);
    renderApp(<FaqsScreen kind="FAQ" />, core);
    expect(await screen.findByText(t.empty)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: t.add }));
    expect(dialog().getByRole("combobox", { name: t.kind })).toHaveValue("FAQ");
    fireEvent.click(dialog().getByRole("button", { name: t.save }));
    expect(dialog().getByText(t.validation.questionRequired)).toBeInTheDocument();
    expect(dialog().getByText(t.validation.answerRequired)).toBeInTheDocument();
    expect(core.count("POST /admin/faqs")).toBe(0);

    fireEvent.change(dialog().getByRole("textbox", { name: t.question }), { target: { value: " Có giao hỏa tốc không? " } });
    fireEvent.change(dialog().getByRole("textbox", { name: t.answer }), { target: { value: "Có, trong nội thành." } });
    fireEvent.click(dialog().getByRole("checkbox", { name: t.active }));
    fireEvent.click(dialog().getByRole("button", { name: t.save }));

    expect(await screen.findByText("Đã lưu “Có giao hỏa tốc không?”.")).toBeInTheDocument();
    expect(bodies(core, "POST /admin/faqs")).toEqual([
      { question: "Có giao hỏa tốc không?", answer: "Có, trong nội thành.", kind: "FAQ", active: false },
    ]);
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(await screen.findByRole("table", { name: t.table })).toBeInTheDocument();
  });

  it("edits only what changed and moves an entry to the policies", async () => {
    const core = faqCore([adminFaq()]);
    renderApp(<FaqsScreen kind="FAQ" />, core);
    const question = adminFaq().question;

    fireEvent.click(await screen.findByRole("button", { name: `Sửa “${question}”` }));
    expect(dialog().getByRole("textbox", { name: t.question })).toHaveValue(question);
    fireEvent.change(dialog().getByRole("combobox", { name: t.kind }), { target: { value: "POLICY" } });
    fireEvent.change(dialog().getByRole("textbox", { name: t.answer }), { target: { value: "Từ 1 đến 5 ngày." } });
    fireEvent.click(dialog().getByRole("button", { name: t.save }));
    expect(await screen.findByText(`Đã lưu “${question}”.`)).toBeInTheDocument();
    expect(bodies(core, `PATCH ${ONE}`)).toEqual([{ answer: "Từ 1 đến 5 ngày.", kind: "POLICY" }]);
    // It is a policy now: the FAQ tab is read again without it.
    expect(await screen.findByText(t.empty)).toBeInTheDocument();
  });

  it("deletes an entry, and shows a refusal by its code", async () => {
    let refuse = true;
    const core = faqCore([adminFaq()], {
      [`DELETE ${ONE}`]: () => (refuse ? problem(403, "FORBIDDEN") : json(204)),
    });
    renderApp(<FaqsScreen kind="FAQ" />, core);
    const question = adminFaq().question;

    fireEvent.click(await screen.findByRole("button", { name: `Xóa “${question}”` }));
    expect(dialog().getByText(`“${question}” sẽ bị xóa hẳn.`)).toBeInTheDocument();
    fireEvent.click(dialog().getByRole("button", { name: t.deleteConfirm }));
    expect(await dialog().findByText(vi_.errors.FORBIDDEN)).toBeInTheDocument();

    refuse = false;
    fireEvent.click(dialog().getByRole("button", { name: t.deleteConfirm }));
    expect(await screen.findByText(`Đã xóa “${question}”.`)).toBeInTheDocument();
    expect(core.count(`DELETE ${ONE}`)).toBe(2);
  });
});
