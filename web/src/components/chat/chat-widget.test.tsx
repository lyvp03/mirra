// WAOC-02: the guest chat on screen: its states, its cards, and how it is reached.
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ProductView } from "@/components/shop/product-view";
import { productBySlug } from "@/test/catalog";
import {
  answer,
  fakeAi,
  frames,
  MESSAGE,
  memoryStorage,
  newChat,
  productCard,
  refusal,
  says,
} from "@/test/chat";
import { CUSTOMER, fakeCore, GUEST_ROUTES, signedInRoutes } from "@/test/core";
import { renderApp } from "@/test/render";

import vi_ from "../../../messages/vi.json";
import { ChatWidget } from "./chat-widget";

const path = vi.hoisted(() => ({ current: "/" }));
vi.mock("next/navigation", () => ({
  usePathname: () => path.current,
  useRouter: () => ({ push: vi.fn() }),
}));

beforeEach(() => {
  path.current = "/";
});

function show(routes: Parameters<typeof fakeAi>[0] = {}, saved = memoryStorage()) {
  const api = fakeAi(routes);
  const { chat, storage } = newChat(api, saved);
  const view = renderApp(<ChatWidget />, fakeCore(GUEST_ROUTES), "vi", chat);
  return { api, chat, storage, ...view };
}

const launcher = () => screen.findByRole("button", { name: "Hỏi Mirra" });
const panel = () => within(screen.getByRole("dialog", { name: "Mirra" }));
const field = () => panel().getByRole("textbox", { name: "Nhắn cho Mirra" });
const log = () => panel().getByRole("log", { name: "Nội dung trò chuyện" });

async function open(...args: Parameters<typeof show>) {
  const made = show(...args);
  fireEvent.click(await launcher());
  await waitFor(() => expect(field()).toBeEnabled());
  await waitFor(() => expect(made.chat.getState().status).not.toBe("connecting"));
  return made;
}

function ask(text: string) {
  fireEvent.change(field(), { target: { value: text } });
  fireEvent.click(panel().getByRole("button", { name: "Gửi" }));
}

describe("who sees the chat", () => {
  it("shows the button to a guest and asks ai-service for nothing yet", async () => {
    const { api } = show();

    expect(await launcher()).toHaveAttribute("aria-haspopup", "dialog");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(api.createSession).not.toHaveBeenCalled();
  });

  it("does not show it to a signed-in user, whose own chat comes later", async () => {
    const core = fakeCore(signedInRoutes());
    const { chat } = newChat(fakeAi());
    renderApp(<ChatWidget />, core, "vi", chat);

    await waitFor(() => expect(core.count("GET /me")).toBe(1));
    expect(screen.queryByRole("button", { name: "Hỏi Mirra" })).not.toBeInTheDocument();
  });

  it("forgets the guest's conversation when someone signs in", async () => {
    const saved = memoryStorage({
      session: "s",
      conversation: MESSAGE(1),
      product: null,
      productName: null,
      limitUntil: null,
      created: Date.now(),
    });
    const { chat, storage } = newChat(fakeAi(), saved);

    renderApp(<ChatWidget />, fakeCore(signedInRoutes(CUSTOMER)), "vi", chat);

    await waitFor(() => expect(storage.value).toBeNull());
  });
});

describe("the panel", () => {
  it("greets, names itself as AI, and offers questions to start from", async () => {
    await open();

    expect(panel().getByText("Trợ lý mua sắm · trả lời bằng AI")).toBeInTheDocument();
    expect(within(log()).getByText(/Chào bạn, mình là Mirra/)).toBeInTheDocument();
    for (const name of ["Tìm đầm đi tiệc cưới", "Cách chọn size", "Phí giao hàng tính thế nào?"]) {
      expect(panel().getByRole("button", { name })).toBeInTheDocument();
    }
    expect(field()).toHaveFocus();
  });

  it("closes with the button or the Escape key, and the button gets the focus back", async () => {
    await open();

    fireEvent.click(panel().getByRole("button", { name: "Đóng trò chuyện" }));

    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(await launcher()).toHaveFocus();
  });

  it("sends a question and writes the answer as it comes, as text", async () => {
    const { api } = await open({
      send: vi.fn(async () =>
        answer(
          says("Chào bạn! ", '<img src=x onerror="alert(1)"> **đậm** https://evil.test'),
        ),
      ),
    });

    ask("  Cho mình hỏi về size  ");

    const reply = await within(log()).findByText(/Chào bạn! <img/);
    expect(reply.textContent).toContain('<img src=x onerror="alert(1)"> **đậm** https://evil.test');
    expect(log().querySelector("img, a[href*='evil']")).toBeNull();
    expect(within(log()).getByText("Cho mình hỏi về size")).toBeInTheDocument();
    expect(api.send).toHaveBeenCalledOnce();
    expect(field()).toHaveValue("");
    expect(panel().queryByRole("button", { name: "Cách chọn size" })).not.toBeInTheDocument();
  });

  it("says which tool is at work while the answer is on its way", async () => {
    let finish!: () => void;
    const gate = new Promise<void>((resolve) => (finish = resolve));
    await open({
      send: vi.fn(async () => {
        const body = new ReadableStream<Uint8Array>({
          async start(controller) {
            const encode = (text: string) => new TextEncoder().encode(text);
            controller.enqueue(
              encode(frames([["tool.start", { tool: "faq_policy", label: "Đang tra cứu chính sách" }]])),
            );
            await gate;
            controller.enqueue(encode(frames(says("Đổi trong 7 ngày."))));
            controller.close();
          },
        });
        return new Response(body);
      }),
    });

    ask("Đổi trả thế nào?");

    expect(await within(log()).findByText("Đang tra cứu chính sách…")).toBeInTheDocument();
    expect(log()).toHaveAttribute("aria-busy", "true");
    expect(panel().getByRole("button", { name: "Gửi" })).toBeDisabled();
    finish();
    expect(await within(log()).findByText("Đổi trong 7 ngày.")).toBeInTheDocument();
    expect(within(log()).queryByText("Đang tra cứu chính sách…")).not.toBeInTheDocument();
    expect(log()).toHaveAttribute("aria-busy", "false");
  });

  it("shows product cards that link to their pages, with the prices as they were sent", async () => {
    await open({
      send: vi.fn(async () =>
        answer([
          productCard(
            {},
            { slug: "linh-lan-dress", name: "Đầm Ngắn Linh Lan", price: 995_000, in_stock: false },
            { slug: "may-silk-dress", name: "Đầm Lụa Dài Mây", price: 649_000, sale_price: 649_000 },
            // Tool data is not trusted: an address that is not one of ours leads nowhere.
            { slug: "../admin", name: "Lạ", thumbnail_url: "javascript:alert(1)" },
          ),
          ...says("Mirra gợi ý vài mẫu."),
        ]),
      ),
    });

    ask("Tìm đầm");

    const card = within(await screen.findByRole("region", { name: "Gợi ý từ Mirra" }));
    expect(card.getByText("4 sản phẩm")).toBeInTheDocument();
    expect(card.getByRole("link", { name: "Xem Đầm Ngắn Linh Lan" })).toHaveAttribute(
      "href",
      "/products/linh-lan-dress",
    );
    expect(card.getByText("995.000đ")).toBeInTheDocument();
    expect(card.getByText("Hết hàng")).toBeInTheDocument();
    expect(card.getAllByText(/649\.000đ/)).toHaveLength(3);
    expect(card.getAllByText(/Giá khuyến mãi/)).toHaveLength(1);
    expect(card.queryByRole("link", { name: "Xem Lạ" })).not.toBeInTheDocument();
    expect(card.getAllByRole("link")).toHaveLength(3);
    // The photo of a card is a web address, or nothing.
    const photos = [...card.getAllByRole("listitem")].map((item) => item.querySelector("img"));
    expect(photos.map((photo) => photo?.getAttribute("src") ?? null)).toEqual([
      "http://media.test/may-silk-dress/0-0.svg",
      "http://media.test/may-silk-dress/0-0.svg",
      "http://media.test/may-silk-dress/0-0.svg",
      null,
    ]);
    // No try-on button yet, whatever the card says.
    expect(screen.queryByRole("button", { name: /thử/i })).not.toBeInTheDocument();
  });

  it("shows what could not be answered, by its code", async () => {
    await open({
      send: vi.fn(async () =>
        answer([
          ["message.start", { message_id: MESSAGE(9) }],
          ["error", { code: "LLM_UNAVAILABLE", message: "text of the server" }],
        ]),
      ),
    });

    ask("Xin chào");

    expect(await within(log()).findByRole("alert")).toHaveTextContent(vi_.errors.LLM_UNAVAILABLE);
    expect(field()).toBeEnabled();
  });

  it("gives a refused message back, with the reason", async () => {
    const { api } = await open();
    api.send.mockRejectedValueOnce(refusal(429, "RATE_LIMITED"));

    ask("Xin chào");

    expect(await panel().findByRole("alert")).toHaveTextContent(vi_.errors.RATE_LIMITED);
    expect(field()).toHaveValue("Xin chào");
  });
});

describe("another tab", () => {
  it("locks the input while it waits for an answer, with a note, and frees it after", async () => {
    const { api, storage } = await open();

    act(() => storage.otherTurn({ tab: "other", until: Date.now() + 60_000 }));

    expect(await panel().findByText(vi_.chat.elsewhere)).toBeInTheDocument();
    expect(field()).toBeDisabled();
    expect(panel().getByRole("button", { name: "Gửi" })).toBeDisabled();
    expect(panel().getByRole("button", { name: "Tìm đầm đi tiệc cưới" })).toBeDisabled();

    api.listMessages.mockResolvedValue([
      { id: MESSAGE(5), role: "USER", content: "Hỏi ở thẻ khác", cards: null },
      { id: MESSAGE(6), role: "ASSISTANT", content: "Trả lời ở thẻ khác", cards: null },
    ]);
    act(() => storage.otherTurn(null));

    await waitFor(() => expect(field()).toBeEnabled());
    expect(panel().queryByText(vi_.chat.elsewhere)).not.toBeInTheDocument();
    expect(await within(log()).findByText("Trả lời ở thẻ khác")).toBeInTheDocument();
  });

  it("follows a conversation that the other tab forgot", async () => {
    const { api, storage } = await open();
    ask("Xin chào");
    await within(log()).findByText("Chào bạn");

    act(() => storage.change(null));

    await waitFor(() => expect(api.createSession).toHaveBeenCalledTimes(2));
    await waitFor(() => expect(within(log()).queryByText("Chào bạn")).not.toBeInTheDocument());
  });
});

describe("the states that stop the chat", () => {
  it("locks the input when the limit is reached, and says until when", async () => {
    const reset = new Date(2030, 0, 2, 9, 5).toISOString();
    const { api } = await open();
    api.send.mockRejectedValueOnce(refusal(429, "CHAT_LIMIT_REACHED", { reset_at: reset }));

    ask("Tin thứ 21");

    expect(await panel().findByRole("status")).toHaveTextContent(
      /Bạn đã hết lượt nhắn\. Bạn có thể nhắn tiếp sau .*09:05/,
    );
    expect(field()).toBeDisabled();
    expect(panel().getByRole("button", { name: "Gửi" })).toBeDisabled();
  });

  it("says the assistant is switched off, with a way to the questions", async () => {
    show({
      createSession: vi.fn(async () => {
        throw refusal(503, "FEATURE_DISABLED");
      }),
    });

    fireEvent.click(await launcher());

    expect(await panel().findByText("Trợ lý Mirra đang tạm tắt.")).toBeInTheDocument();
    expect(field()).toBeDisabled();
    expect(panel().getByRole("link", { name: "Xem câu hỏi thường gặp" })).toHaveAttribute(
      "href",
      "/faq",
    );
  });

  it("says the session expired, and starts a new one on request", async () => {
    const { api, chat } = await open();
    api.send.mockRejectedValueOnce(refusal(401, "GUEST_SESSION_INVALID"));
    ask("Xin chào");
    expect(await panel().findByText(vi_.errors.GUEST_SESSION_INVALID)).toBeInTheDocument();
    expect(field()).toBeDisabled();

    fireEvent.click(panel().getByRole("button", { name: "Bắt đầu cuộc trò chuyện mới" }));

    await waitFor(() => expect(chat.getState().status).toBe("ready"));
    await waitFor(() => expect(field()).toBeEnabled());
    expect(api.createSession).toHaveBeenCalledTimes(2);
    expect(field()).toHaveFocus();
  });

  it("shows why it could not connect, and tries again", async () => {
    const api = fakeAi();
    api.createSession.mockRejectedValueOnce(refusal(429, "RATE_LIMITED"));
    const { chat } = newChat(api);
    renderApp(<ChatWidget />, fakeCore(GUEST_ROUTES), "vi", chat);

    fireEvent.click(await launcher());
    expect(await panel().findByRole("alert")).toHaveTextContent(vi_.errors.RATE_LIMITED);
    fireEvent.click(panel().getByRole("button", { name: "Thử lại" }));

    await waitFor(() => expect(panel().queryByRole("alert")).not.toBeInTheDocument());
    expect(panel().getByRole("button", { name: "Tìm đầm đi tiệc cưới" })).toBeInTheDocument();
  });
});

describe("a product", () => {
  it("opens the conversation on the product page, and says which product it is about", async () => {
    path.current = "/products/linh-lan-dress";
    const { api } = await open();

    expect(api.createConversation).toHaveBeenCalledWith("session-1", "linh-lan-dress");
    expect(panel().getByRole("link", { name: "Đầm Ngắn Linh Lan" })).toHaveAttribute(
      "href",
      "/products/linh-lan-dress",
    );
    expect(panel().getByRole("button", { name: "Tư vấn size mẫu này giúp mình" })).toBeInTheDocument();
  });

  it("offers to ask about another product without dropping the conversation", async () => {
    path.current = "/products/linh-lan-dress";
    const { api, chat } = await open();
    ask("Còn size S không?");
    await within(log()).findByText("Chào bạn");
    expect(panel().queryByText("Bạn đang xem một sản phẩm khác.")).not.toBeInTheDocument();

    // The page changes under the open chat.
    path.current = "/products/may-silk-dress";
    act(() => chat.setDraft("."));
    expect(await panel().findByText("Bạn đang xem một sản phẩm khác.")).toBeInTheDocument();
    expect(api.createConversation).toHaveBeenCalledTimes(1);

    fireEvent.click(panel().getByRole("button", { name: "Hỏi về sản phẩm đang xem" }));

    await waitFor(() =>
      expect(api.createConversation).toHaveBeenLastCalledWith("session-1", "may-silk-dress"),
    );
    await waitFor(() =>
      expect(panel().queryByText("Bạn đang xem một sản phẩm khác.")).not.toBeInTheDocument(),
    );
  });

  it("opens from the size chart on that product, with the chart closed first", async () => {
    const api = fakeAi();
    const { chat } = newChat(api);
    renderApp(
      <>
        <ProductView
          product={productBySlug("linh-lan-dress")}
          breadcrumb={<nav aria-label="crumbs" />}
          freeRules={[]}
        />
        <ChatWidget />
      </>,
      fakeCore(GUEST_ROUTES),
      "vi",
      chat,
    );
    await launcher();
    fireEvent.click(screen.getByRole("button", { name: "Hướng dẫn chọn size" }));
    const guide = within(screen.getByRole("dialog", { name: "Hướng dẫn chọn size" }));
    expect(guide.getByText(/Chưa chắc size\?/)).toBeInTheDocument();

    fireEvent.click(guide.getByRole("button", { name: "Hỏi Mirra về size" }));

    await waitFor(() =>
      expect(screen.queryByRole("dialog", { name: "Hướng dẫn chọn size" })).not.toBeInTheDocument(),
    );
    expect(await screen.findByRole("dialog", { name: "Mirra" })).toBeInTheDocument();
    await waitFor(() =>
      expect(api.createConversation).toHaveBeenCalledWith("session-1", "linh-lan-dress"),
    );
    await waitFor(() => expect(field()).toBeEnabled());
    expect(
      within(log()).getByText(/Bạn cho Mirra biết chiều cao \(cm\) và cân nặng \(kg\)/),
    ).toBeInTheDocument();
    expect(field()).toHaveAttribute("placeholder", "Ví dụ: cao 160 cm, nặng 50 kg");
    await waitFor(() => expect(field()).toHaveFocus());
  });

  it("says so when the question about a size replaces a conversation that had messages", async () => {
    const { chat } = await open(); // a conversation in general, started on the home page
    expect(within(log()).queryByText(/Đã mở cuộc trò chuyện mới/)).not.toBeInTheDocument();
    ask("Còn size S không?");
    await within(log()).findByText("Chào bạn");

    // The size chart of a product page.
    path.current = "/products/linh-lan-dress";
    act(() => chat.askAbout("linh-lan-dress", { size: true }));

    expect(
      await within(log()).findByText("Đã mở cuộc trò chuyện mới về Đầm Ngắn Linh Lan"),
    ).toBeInTheDocument();
    expect(within(log()).queryByText(/Còn size S không/)).not.toBeInTheDocument();
    await waitFor(() => expect(field()).toBeEnabled());
    ask("Mình cao 160 cm");
    await within(log()).findByText(/Mình cao 160 cm/);
    expect(within(log()).queryByText(/Đã mở cuộc trò chuyện mới/)).not.toBeInTheDocument();
  });

  it("offers no size question to a signed-in user", () => {
    renderApp(
      <ProductView
        product={productBySlug("linh-lan-dress")}
        breadcrumb={<nav aria-label="crumbs" />}
        freeRules={[]}
      />,
      fakeCore(signedInRoutes()),
    );

    fireEvent.click(screen.getByRole("button", { name: "Hướng dẫn chọn size" }));

    expect(screen.queryByRole("button", { name: "Hỏi Mirra về size" })).not.toBeInTheDocument();
  });
});
