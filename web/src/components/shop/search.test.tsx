// WCAT-04: the search overlay.
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { CATEGORIES, productBySlug } from "@/test/catalog";
import { fakeAi, newChat } from "@/test/chat";
import { fakeCore, GUEST_ROUTES, json, problem } from "@/test/core";
import { renderApp } from "@/test/render";

import { Search } from "./search";

const router = vi.hoisted(() => ({ push: vi.fn() }));
vi.mock("next/navigation", () => ({ useRouter: () => router }));

beforeEach(() => {
  vi.clearAllMocks();
  localStorage.clear();
});

const route = (q: string) => `GET /products?${new URLSearchParams({ q })}&page=1&page_size=8`;
const found = (...slugs: string[]) =>
  json(200, { items: slugs.map(productBySlug), page: 1, page_size: 8, total: slugs.length });

function open(routes: Parameters<typeof fakeCore>[0] = {}) {
  const core = fakeCore({ ...GUEST_ROUTES, ...routes });
  renderApp(<Search categories={CATEGORIES} showTryOn />, core);
  const trigger = screen.getByRole("button", { name: "Tìm sản phẩm" });
  trigger.focus();
  fireEvent.click(trigger);
  const dialog = within(screen.getByRole("dialog", { name: "Tìm kiếm" }));
  const field = dialog.getByRole("searchbox", { name: "Từ khóa tìm kiếm" });
  const type = (value: string) => fireEvent.change(field, { target: { value } });
  return { core, trigger, dialog, field, type };
}

const asked = (core: ReturnType<typeof fakeCore>) =>
  core.calls.map((call) => call.route).filter((name) => name.startsWith("GET /products"));

describe("search overlay", () => {
  it("opens on the words field, with the categories", () => {
    const { dialog, field } = open();

    expect(field).toHaveFocus();
    expect(dialog.getByRole("link", { name: "Quần" })).toHaveAttribute(
      "href",
      "/products?category=quan",
    );
    expect(dialog.queryByRole("region", { name: "Tìm gần đây" })).not.toBeInTheDocument();
  });

  it("previews the results once the typing pauses", async () => {
    const { core, dialog, type } = open({ [route("đầm")]: () => found("may-silk-dress") });

    type("đ");
    expect(dialog.getByText("Nhập ít nhất 2 ký tự để xem kết quả.")).toBeInTheDocument();
    type("đầ");
    type("đầm ");

    expect(await dialog.findByText('1 kết quả cho "đầm"')).toBeInTheDocument();
    expect(dialog.getByRole("link", { name: "Đầm Lụa Dài Mây" })).toHaveAttribute(
      "href",
      "/products/may-silk-dress",
    );
    expect(dialog.getByRole("link", { name: "Xem tất cả kết quả" })).toHaveAttribute(
      "href",
      "/products?q=%C4%91%E1%BA%A7m",
    );
    // Only the words that stayed were asked for.
    expect(asked(core)).toEqual([route("đầm")]);
  });

  it("says when nothing is found", async () => {
    const { dialog, type } = open({ [route("váy ngủ")]: () => found() });

    type("váy ngủ");

    expect(await dialog.findByText('0 kết quả cho "váy ngủ"')).toBeInTheDocument();
    expect(dialog.getByText(/Thử từ khóa ngắn hơn/)).toBeInTheDocument();
    expect(dialog.queryByRole("link", { name: "Xem tất cả kết quả" })).not.toBeInTheDocument();
  });

  it("suggests asking the assistant when nothing is found, and leaves the search for it", async () => {
    const chat = newChat(fakeAi()).chat;
    const core = fakeCore({ ...GUEST_ROUTES, [route("váy ngủ")]: () => found() });
    renderApp(<Search categories={CATEGORIES} showTryOn />, core, "vi", chat);
    fireEvent.click(screen.getByRole("button", { name: "Tìm sản phẩm" }));
    const dialog = within(screen.getByRole("dialog", { name: "Tìm kiếm" }));
    fireEvent.change(dialog.getByRole("searchbox"), { target: { value: "váy ngủ" } });

    fireEvent.click(await dialog.findByRole("button", { name: "Hỏi Mirra" }));

    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    await waitFor(() => expect(chat.getState().open).toBe(true));
    expect(JSON.parse(localStorage.getItem("mirra.recent-searches")!)).toEqual(["váy ngủ"]);
  });

  it("wraps a long word, in the results and among the recent searches", async () => {
    const word = "a".repeat(60);
    localStorage.setItem("mirra.recent-searches", JSON.stringify([word]));
    const { dialog, type } = open({ [route(word)]: () => found() });

    expect(dialog.getByRole("button", { name: word })).toHaveClass(
      "max-w-full",
      "whitespace-normal",
      "wrap-anywhere",
    );
    type(word);

    expect(await dialog.findByText(`0 kết quả cho "${word}"`)).toHaveClass(
      "min-w-0",
      "wrap-anywhere",
    );
  });

  it("says why it could not search, and tries again", async () => {
    let calls = 0;
    const { dialog, type } = open({
      [route("đầm")]: () => (++calls === 1 ? problem(429, "RATE_LIMITED") : found("kep-bag")),
    });

    type("đầm");
    expect(await dialog.findByRole("alert")).toHaveTextContent("Bạn thao tác quá nhanh.");
    fireEvent.click(dialog.getByRole("button", { name: "Thử lại" }));

    expect(await dialog.findByText('1 kết quả cho "đầm"')).toBeInTheDocument();
  });

  it("goes to the results page and remembers the words", async () => {
    const { dialog, field, trigger, type } = open({ [route("len")]: () => found("nha-knit") });

    type("  len ");
    fireEvent.submit(field.closest("form")!);

    expect(router.push).toHaveBeenCalledWith("/products?q=len");
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(trigger).toHaveFocus();
    expect(JSON.parse(localStorage.getItem("mirra.recent-searches")!)).toEqual(["len"]);
    expect(dialog).toBeDefined();
  });

  it("offers the recent searches again, newest first, and can forget them", () => {
    localStorage.setItem("mirra.recent-searches", JSON.stringify(["đầm đen", "áo len"]));
    const { dialog, field } = open();
    const recent = within(dialog.getByRole("region", { name: "Tìm gần đây" }));

    fireEvent.click(recent.getByRole("button", { name: "áo len" }));

    expect(router.push).toHaveBeenCalledWith("/products?q=%C3%A1o+len");
    expect(JSON.parse(localStorage.getItem("mirra.recent-searches")!)).toEqual([
      "áo len",
      "đầm đen",
    ]);
    expect(field).toBeDefined();
  });

  it("forgets the recent searches when asked", () => {
    localStorage.setItem("mirra.recent-searches", JSON.stringify(["đầm đen"]));
    const { dialog, field } = open();

    fireEvent.click(dialog.getByRole("button", { name: "Xóa lịch sử tìm" }));

    expect(dialog.queryByRole("region", { name: "Tìm gần đây" })).not.toBeInTheDocument();
    expect(field).toHaveFocus();
  });

  it("works when the browser keeps nothing", () => {
    localStorage.setItem("mirra.recent-searches", "not json");
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new DOMException("blocked");
    });
    const { field, type } = open();

    type("quần");
    fireEvent.submit(field.closest("form")!);

    expect(router.push).toHaveBeenCalledWith("/products?q=qu%E1%BA%A7n");
    vi.restoreAllMocks();
  });
});
