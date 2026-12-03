// WPAC-06: the chat of a signed-in Customer on screen: the confirmation card in its states and
// the outfit card with "Thêm cả set" (S24, plan C4 section 5).
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { createChat, type ChatOptions } from "@/lib/chat/store";
import { productBySlug } from "@/test/catalog";
import {
  ACTION,
  answer,
  fakeUserAi,
  MESSAGE,
  memoryStorage,
  outfitCard,
  pending,
  productCard,
  refusal,
  result,
  says,
} from "@/test/chat";
import { fakeCore, json, signedInRoutes } from "@/test/core";
import { renderApp } from "@/test/render";

import { ChatWidget } from "./chat-widget";

const path = vi.hoisted(() => ({ current: "/" }));
vi.mock("next/navigation", () => ({
  usePathname: () => path.current,
  useRouter: () => ({ push: vi.fn() }),
}));

beforeEach(() => {
  path.current = "/";
});

const blouse = productBySlug("suong-blouse");
const skirt = productBySlug("mai-pleated-skirt");
const BLOUSE_M = blouse.variants.find((variant) => variant.size === "M")!.id;
const SKIRT_S = skirt.variants.find((variant) => variant.size === "S")!.id;

function show(
  api = fakeUserAi(),
  routes: Parameters<typeof fakeCore>[0] = {},
  /** The browser's storage, to come back to a chat after a reload. */
  storage = memoryStorage(),
) {
  const options: ChatOptions[] = [];
  const core = fakeCore({ ...signedInRoutes(), ...routes });
  const view = renderApp(<ChatWidget />, core, "vi", undefined, undefined, (_user, given) => {
    options.push(given);
    return createChat(api, storage, given);
  });
  return { api, storage, core, options, ...view };
}

const launcher = () => screen.findByRole("button", { name: "Hỏi Mirra" });
const panel = () => within(screen.getByRole("dialog", { name: "Mirra" }));
const field = () => panel().getByRole("textbox", { name: "Nhắn cho Mirra" });

async function open(...args: Parameters<typeof show>) {
  const made = show(...args);
  fireEvent.click(await launcher());
  await waitFor(() => expect(field()).toBeEnabled());
  return made;
}

function ask(text: string) {
  fireEvent.change(field(), { target: { value: text } });
  fireEvent.click(panel().getByRole("button", { name: "Gửi" }));
}

const confirmCard = () => within(panel().getByRole("region", { name: "Cần bạn xác nhận" }));

/** A chat whose first answer waits for a confirmation. */
async function proposing(minutes = 10, routes: Parameters<typeof fakeUserAi>[0] = {}) {
  const api = fakeUserAi(routes);
  api.send.mockResolvedValueOnce(answer([...says("Mirra thêm nhé?").slice(0, 2), pending(minutes)]));
  const made = await open(api);
  ask("Thêm đầm Linh Lan size S vào giỏ");
  await panel().findByRole("region", { name: "Cần bạn xác nhận" });
  return made;
}

describe("a signed-in Customer", () => {
  it("has the chat, which carries on with the newest conversation", async () => {
    const api = fakeUserAi({ latestConversation: vi.fn(async () => MESSAGE(2)) });
    api.listMessages.mockResolvedValue([
      { id: MESSAGE(5), role: "USER", content: "Hôm qua mình hỏi về đầm", cards: null },
    ]);

    await open(api);

    expect(await panel().findByText("Hôm qua mình hỏi về đầm")).toBeInTheDocument();
    expect(api.createConversation).not.toHaveBeenCalled();
  });

  it("loses the chat at sign-out, and the browser forgets it", async () => {
    const { storage, session, core } = await open(fakeUserAi());
    core.routes["POST /auth/logout"] = () => json(204);
    expect(storage.value).not.toBeNull();

    await act(() => session.logout());

    await waitFor(() => expect(storage.value).toBeNull());
  });
});

describe("the confirmation card", () => {
  it("shows the summary and the time left, and confirms", async () => {
    const decide = vi.fn(async () =>
      answer([result("CONFIRMED", true), ...says("Đã thêm vào giỏ của bạn.")]),
    );
    await proposing(10, { decide });

    expect(confirmCard().getByText("Thêm Linh Lan Dress (Kem, S) x1 vào giỏ")).toBeInTheDocument();
    expect(confirmCard().getByText("hết hạn sau 10 phút")).toBeInTheDocument();
    fireEvent.click(confirmCard().getByRole("button", { name: "Xác nhận" }));

    expect(await confirmCard().findByText("Đã xác nhận.")).toBeInTheDocument();
    expect(decide).toHaveBeenCalledWith(expect.any(String), ACTION, "confirm", expect.anything());
    expect(confirmCard().getByRole("link", { name: "Xem giỏ hàng" })).toHaveAttribute("href", "/cart");
    expect(confirmCard().queryByRole("button")).not.toBeInTheDocument();
    expect(await panel().findByText("Đã thêm vào giỏ của bạn.")).toBeInTheDocument();
  });

  it("tells the cart to read itself again after a confirmed add_to_cart", async () => {
    const { options } = await proposing();

    expect(options[0].onActionResult).toEqual(expect.any(Function));
  });

  it("is rejected", async () => {
    const decide = vi.fn(async () => answer([result("REJECTED", false), ...says("Mình không thêm.")]));
    await proposing(10, { decide });

    fireEvent.click(confirmCard().getByRole("button", { name: "Hủy" }));

    expect(await confirmCard().findByText("Đã hủy.")).toBeInTheDocument();
    expect(decide.mock.calls[0]).toContain("reject");
  });

  it("says a write core-api refused was not done", async () => {
    const decide = vi.fn(async () =>
      answer([result("CONFIRMED", false, "Không thực hiện được: thêm vào giỏ"), ...says("Hết hàng rồi.")]),
    );
    await proposing(10, { decide });

    fireEvent.click(confirmCard().getByRole("button", { name: "Xác nhận" }));

    expect(await confirmCard().findByText("Chưa thực hiện được thao tác này.")).toBeInTheDocument();
    expect(confirmCard().queryByRole("link")).not.toBeInTheDocument();
  });

  it("has run out once its time is over", async () => {
    await proposing(-1);

    expect(confirmCard().getByText("Thẻ xác nhận đã hết hạn.")).toBeInTheDocument();
    expect(confirmCard().queryByRole("button")).not.toBeInTheDocument();
  });

  it("says when it was decided already", async () => {
    await proposing(10, { decide: vi.fn().mockRejectedValue(refusal(409, "ACTION_ALREADY_DECIDED")) });

    fireEvent.click(confirmCard().getByRole("button", { name: "Xác nhận" }));

    expect(await confirmCard().findByText("Thao tác này đã được xử lý.")).toBeInTheDocument();
  });

  it("expires when a new message is sent instead", async () => {
    await proposing();

    ask("Thôi, tìm áo khác giúp mình");

    expect(
      await confirmCard().findByText("Thẻ đã hết hạn vì bạn đã gửi tin nhắn mới."),
    ).toBeInTheDocument();
  });
});

describe("the outfit card", () => {
  const outfit = () =>
    outfitCard({
      items: [
        {
          variant_id: BLOUSE_M,
          product_slug: "suong-blouse",
          name: "Suong Blouse",
          color: "Kem",
          price: 445_000,
          image_url: "http://media.test/suong-blouse/0-0.svg",
          in_stock: true,
          try_on_enabled: true,
        },
        {
          variant_id: SKIRT_S,
          product_slug: "mai-pleated-skirt",
          name: "Mai Pleated Skirt",
          color: "Đen",
          price: 595_000,
          image_url: "http://media.test/mai-pleated-skirt/0-0.svg",
          in_stock: true,
          try_on_enabled: false,
        },
      ],
    });

  it("adds the whole set in the chosen sizes", async () => {
    const api = fakeUserAi();
    api.send.mockResolvedValueOnce(answer([outfit(), ...says("Set này hợp đi làm.")]));
    const set = new Map<string, number>();
    const { core } = show(api, {
      "GET /products/suong-blouse": () => json(200, blouse),
      "GET /products/mai-pleated-skirt": () => json(200, skirt),
      "GET /cart": () => json(200, { items: [], subtotal: 0 }),
      ...Object.fromEntries(
        [BLOUSE_M, SKIRT_S, blouse.variants[0].id].map((id) => [
          `PUT /cart/items/${id}`,
          (call: { body: unknown }) => {
            set.set(id, (call.body as { quantity: number }).quantity);
            return json(200, { items: [], subtotal: 0 });
          },
        ]),
      ),
    });
    fireEvent.click(await launcher());
    await waitFor(() => expect(field()).toBeEnabled());
    ask("Phối đồ đi làm giúp mình");

    const card = within(await panel().findByRole("region", { name: "Set phối đồ 1/1" }));
    expect(card.getByText("Set 1/1")).toBeInTheDocument();
    expect(card.getByText("Suong Blouse · Kem")).toBeInTheDocument();
    expect(card.getByText("Cả set: 1.040.000đ")).toBeInTheDocument();
    expect(card.queryByRole("button", { name: /Thử/ })).not.toBeInTheDocument();
    fireEvent.click(card.getByRole("button", { name: "Thêm cả set" }));

    const top = await card.findByRole("combobox", { name: "Size Suong Blouse" });
    expect(top).toHaveValue(BLOUSE_M); // the assistant's choice
    fireEvent.change(top, { target: { value: blouse.variants[0].id } });
    fireEvent.click(card.getByRole("button", { name: "Thêm vào giỏ" }));

    expect(await card.findByText("Đã thêm cả set vào giỏ.")).toBeInTheDocument();
    expect(Object.fromEntries(set)).toEqual({ [blouse.variants[0].id]: 1, [SKIRT_S]: 1 });
    expect(core.count(`PUT /cart/items/${BLOUSE_M}`)).toBe(0);
  });

  it("cannot add a set with an item sold out in its colour", async () => {
    const api = fakeUserAi();
    const soldOut = {
      ...skirt,
      variants: skirt.variants.map((variant) => ({ ...variant, in_stock: false })),
    };
    api.send.mockResolvedValueOnce(answer([outfit(), ...says("Set này nhé.")]));
    show(api, {
      "GET /products/suong-blouse": () => json(200, blouse),
      "GET /products/mai-pleated-skirt": () => json(200, soldOut),
    });
    fireEvent.click(await launcher());
    await waitFor(() => expect(field()).toBeEnabled());
    ask("Phối đồ");

    const card = within(await panel().findByRole("region", { name: "Set phối đồ 1/1" }));
    fireEvent.click(card.getByRole("button", { name: "Thêm cả set" }));

    expect(await card.findByText("Một món trong set đã hết hàng.")).toBeInTheDocument();
    expect(card.getByRole("button", { name: "Thêm vào giỏ" })).toBeDisabled();
  });
});

describe("the lookups before a confirmation", () => {
  const PRODUCTS = [
    {},
    { slug: "linh-lan-dress", name: "Linh Lan Dress", price: 995_000 },
    { slug: "suong-blouse", name: "Suong Blouse", price: 445_000 },
    { slug: "mai-pleated-skirt", name: "Mai Pleated Skirt", price: 595_000 },
  ];
  const suggestions = () => panel().queryAllByRole("region", { name: "Gợi ý từ Mirra" });
  const toggle = () => panel().queryByRole("button", { name: /Đã tra cứu/ });
  const confirmation = () => panel().findByRole("region", { name: "Cần bạn xác nhận" });

  it("folds the products cards of the turn into one line, which shows and hides them", async () => {
    const decide = vi.fn(async () => answer([result("CONFIRMED", true), ...says("Đã thêm.")]));
    const api = fakeUserAi({ decide });
    api.send.mockResolvedValueOnce(
      answer([
        productCard(...PRODUCTS), // search_products
        productCard({ slug: "linh-lan-dress", name: "Linh Lan Dress" }), // get_product
        ...says("Thêm nhé?").slice(0, 2),
        pending(),
      ]),
    );
    await open(api);
    ask("Thêm Linh Lan Dress màu Kem size S vào giỏ");
    await confirmation();

    const button = panel().getByRole("button", { name: "Đã tra cứu 5 sản phẩm · Xem" });
    expect(button).toHaveAttribute("aria-expanded", "false");
    expect(suggestions()).toHaveLength(0);
    const folded = document.getElementById(button.getAttribute("aria-controls")!);
    expect(folded).not.toBeNull();
    expect(folded).not.toBeVisible();

    fireEvent.click(button);

    expect(button).toHaveAttribute("aria-expanded", "true");
    expect(button).toHaveAccessibleName("Đã tra cứu 5 sản phẩm · Ẩn");
    expect(within(folded!).getAllByRole("region", { name: "Gợi ý từ Mirra" })).toHaveLength(2);
    expect(within(folded!).getAllByRole("link", { name: "Xem Linh Lan Dress" })).toHaveLength(2);
    // Both cards stand between the words and the confirmation card, where they were.
    const log = panel().getByRole("log", { name: "Nội dung trò chuyện" });
    const order = [...log.querySelectorAll("section, button[aria-expanded]")].map(
      (node) => node.getAttribute("aria-label") ?? node.tagName.toLowerCase(),
    );
    expect(order).toEqual(["button", "Gợi ý từ Mirra", "Gợi ý từ Mirra", "Cần bạn xác nhận"]);

    fireEvent.click(button);

    expect(button).toHaveAttribute("aria-expanded", "false");
    expect(suggestions()).toHaveLength(0);

    // Decided, the lookup still was only a step: the line stays as it was.
    fireEvent.click(confirmCard().getByRole("button", { name: "Xác nhận" }));
    expect(await confirmCard().findByText("Đã xác nhận.")).toBeInTheDocument();
    expect(await panel().findByText("Đã thêm.")).toBeInTheDocument();
    expect(panel().getByRole("button", { name: "Đã tra cứu 5 sản phẩm · Xem" })).toHaveAttribute(
      "aria-expanded",
      "false",
    );
    expect(suggestions()).toHaveLength(0);
  });

  it("never folds an outfit card, only the products beside it", async () => {
    const api = fakeUserAi();
    api.send.mockResolvedValueOnce(
      answer([outfitCard({}), productCard({}), ...says("Thêm set nhé?").slice(0, 2), pending()]),
    );
    await open(api);
    ask("Phối đồ rồi thêm vào giỏ");
    await confirmation();

    expect(panel().getByRole("region", { name: "Set phối đồ 1/1" })).toBeVisible();
    expect(panel().getByRole("button", { name: "Đã tra cứu 1 sản phẩm · Xem" })).toBeInTheDocument();
    expect(suggestions()).toHaveLength(0);
  });

  it("leaves the cards of a turn without a confirmation, and of earlier turns, as they are", async () => {
    const api = fakeUserAi();
    api.send
      .mockResolvedValueOnce(answer([productCard(...PRODUCTS), ...says("Mirra gợi ý vài mẫu.")]))
      .mockResolvedValueOnce(answer([...says("Thêm nhé?").slice(0, 2), pending()]));
    await open(api);
    ask("Tìm đầm");
    await panel().findByText("Mirra gợi ý vài mẫu.");

    expect(suggestions()).toHaveLength(1);
    expect(suggestions()[0]).toBeVisible();
    expect(toggle()).not.toBeInTheDocument();

    ask("Thêm cái đầu tiên vào giỏ");
    await confirmation();

    expect(suggestions()).toHaveLength(1);
    expect(suggestions()[0]).toBeVisible();
    expect(toggle()).not.toBeInTheDocument();
  });

  it("folds them the same way once the messages are read back after a reload", async () => {
    const api = fakeUserAi();
    const [, card] = productCard(...PRODUCTS);
    api.send.mockResolvedValueOnce(
      answer([productCard(...PRODUCTS), ...says("Thêm nhé?").slice(0, 2), pending()]),
    );
    const { storage, unmount } = await open(api);
    ask("Thêm Linh Lan Dress size S vào giỏ");
    await confirmation();
    unmount();
    // What ai-service saved of the turn: the cards on the message, the action in the browser.
    api.listMessages.mockResolvedValue([
      { id: MESSAGE(5), role: "USER", content: "Thêm Linh Lan Dress size S vào giỏ", cards: null },
      { id: MESSAGE(6), role: "ASSISTANT", content: "Thêm nhé?", cards: [card as { type: string }] },
    ]);

    await open(api, {}, storage);
    await confirmation();

    expect(api.listMessages).toHaveBeenCalled();
    expect(panel().getByText("Thêm nhé?")).toBeInTheDocument();
    expect(panel().getByRole("button", { name: "Đã tra cứu 4 sản phẩm · Xem" })).toHaveAttribute(
      "aria-expanded",
      "false",
    );
    expect(suggestions()).toHaveLength(0);
  });
});
