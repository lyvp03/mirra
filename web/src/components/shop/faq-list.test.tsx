// WAOC-03: the FAQ and policy page (S25), and how the footer leads to it.
import { fireEvent, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { faqListSchema } from "@/lib/faqs/schemas";
import { fakeAi, newChat } from "@/test/chat";
import { FAQS } from "@/test/catalog-data.mjs";
import { CUSTOMER, fakeCore, GUEST_ROUTES, signedInRoutes } from "@/test/core";
import { renderApp } from "@/test/render";

import en from "../../../messages/en.json";
import { FaqList } from "./faq-list";

vi.mock("next/navigation", () => ({
  usePathname: () => "/faq",
  useRouter: () => ({ push: vi.fn() }),
}));

const items = faqListSchema.parse({ items: FAQS }).items;

const sections = () => screen.getAllByRole("region");

describe("FaqList", () => {
  it("shows the questions and then the policies, each answer in its own disclosure", () => {
    renderApp(<FaqList items={items} />, fakeCore(GUEST_ROUTES));

    // As in the mockup: the page is "Hỗ trợ & chính sách", its heading the questions.
    expect(screen.getByRole("heading", { level: 1, name: "Câu hỏi thường gặp" })).toBeVisible();
    const crumbs = within(screen.getByRole("navigation", { name: "Đường dẫn" }));
    expect(crumbs.getByRole("link", { name: "Trang chủ" })).toHaveAttribute("href", "/");
    expect(crumbs.getByText("Hỗ trợ & chính sách")).toHaveAttribute("aria-current", "page");
    expect(
      sections().map((section) => within(section).getByRole("heading").textContent),
    ).toEqual(["Câu hỏi thường gặp", "Chính sách"]);
    const [questions, policies] = sections();
    expect(within(questions).getAllByText(/\?$/).map((item) => item.textContent)).toEqual([
      "Làm sao theo dõi đơn đã đặt?",
      "Tôi có cần tài khoản để mua hàng không?",
    ]);
    expect(within(policies).getByText("Chính sách đổi trả")).toBeInTheDocument();
    // The first one starts open, as in the mockup; the others are closed until asked for.
    const details = [...document.querySelectorAll("details")];
    expect(details.map((item) => item.open)).toEqual([true, false, false, false]);
  });

  it("opens and closes each item", () => {
    renderApp(<FaqList items={items} />, fakeCore(GUEST_ROUTES));
    const [open, closed] = [...document.querySelectorAll("details")];
    expect(open.open).toBe(true);
    expect(closed.open).toBe(false);

    fireEvent.click(closed.querySelector("summary")!);
    expect(closed.open).toBe(true);
    fireEvent.click(open.querySelector("summary")!);
    expect(open.open).toBe(false);
    // The answer stays in the page, so a search of the page finds it.
    expect(screen.getByText(/Bạn dùng link trong email/)).toBeInTheDocument();
  });

  it("writes the answers as text, keeping their lines", () => {
    const text = faqListSchema.parse({
      items: [{ ...FAQS[2], answer: 'Dòng một.\nDòng hai <b onmouseover="x()">đậm</b>' }],
    }).items;
    renderApp(<FaqList items={text} />, fakeCore(GUEST_ROUTES));

    const answer = screen.getByText(/Dòng một\./);
    expect(answer.textContent).toBe('Dòng một.\nDòng hai <b onmouseover="x()">đậm</b>');
    expect(answer).toHaveClass("whitespace-pre-line");
    expect(answer.querySelector("b")).toBeNull();
  });

  it("links the contents to the sections it has", () => {
    renderApp(<FaqList items={items} />, fakeCore(GUEST_ROUTES));
    const contents = within(screen.getByRole("navigation", { name: "Các mục" }));

    expect(contents.getAllByRole("link").map((link) => link.getAttribute("href"))).toEqual([
      "#questions",
      "#policies",
    ]);
    expect(document.getElementById("policies")).toBe(sections()[1]);
  });

  it("leaves out a kind that has no entry, and says when there is nothing", () => {
    const { unmount } = renderApp(
      <FaqList items={items.filter((item) => item.kind === "POLICY")} />,
      fakeCore(GUEST_ROUTES),
    );
    expect(sections()).toHaveLength(1);
    expect(screen.queryByRole("link", { name: "Câu hỏi thường gặp" })).not.toBeInTheDocument();
    unmount();

    renderApp(<FaqList items={[]} />, fakeCore(GUEST_ROUTES));
    expect(screen.getByText("Chưa có nội dung nào.")).toBeInTheDocument();
  });

  it("reads in English too", () => {
    renderApp(<FaqList items={items} />, fakeCore(GUEST_ROUTES), "en");

    expect(screen.getByRole("heading", { level: 1, name: en.faq.title })).toBeVisible();
    expect(screen.getByText(en.faq.crumb)).toBeVisible();
    expect(screen.getByRole("link", { name: en.faq.kinds.POLICY })).toBeInTheDocument();
  });

  it("invites a guest to ask Mirra, and opens the chat", async () => {
    const { chat } = newChat(fakeAi());
    renderApp(<FaqList items={items} />, fakeCore(GUEST_ROUTES), "vi", chat);

    fireEvent.click(await screen.findByRole("button", { name: "Hỏi Mirra" }));

    expect(chat.getState().open).toBe(true);
  });

  it("does not, for Staff, who have no chat yet (C7)", async () => {
    const core = fakeCore(signedInRoutes({ ...CUSTOMER, role: "STAFF" }));
    renderApp(<FaqList items={items} />, core);
    await vi.waitFor(() => expect(core.count("GET /me")).toBe(1));

    expect(screen.queryByRole("button", { name: "Hỏi Mirra" })).not.toBeInTheDocument();
  });
});
