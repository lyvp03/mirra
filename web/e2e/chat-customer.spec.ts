// WPAC-07 (chat): a signed-in Customer's chat in the browser, desktop and 390 px: the conversation
// it carries on with, the confirmation card and the outfit card (S24, M-Chat, plan C4). The
// browser's requests to both APIs are mocked; nothing here calls a model.
import { expect, test, type Page } from "@playwright/test";

import vi from "../messages/vi.json";
import { buildCatalog } from "../src/test/catalog-data.mjs";
import { ACTION, CONVERSATION, mockAi, says } from "./ai-mock";
import { collectErrors, mockCore, sidewaysOverflow, USER } from "./core-mock";

const PORT = Number(process.env.E2E_PORT ?? 3100);
const STUB = `http://127.0.0.1:${process.env.E2E_STUB_PORT ?? PORT + 100}`;
const SEND = `POST /chat/conversations/${CONVERSATION}/messages`;
const PRODUCTS = buildCatalog(`${STUB}/media`);
const product = (slug: string) => PRODUCTS.find((item) => item.slug === slug)!;
const variant = (slug: string, size: string) =>
  product(slug).variants.find((item) => item.size === size)!.id;

let errors: string[];

const launcher = (page: Page) => page.getByRole("button", { name: vi.chat.launch, exact: true });
const chat = (page: Page) => page.getByRole("dialog", { name: vi.chat.title });
const field = (page: Page) => chat(page).getByRole("textbox", { name: vi.chat.field });
const confirmCard = (page: Page) => chat(page).getByRole("region", { name: vi.chat.action.title });

async function signedIn(page: Page) {
  const core = await mockCore(page, true);
  core.routes["GET /cart"] = () => ({ status: 200, body: { items: [], subtotal: 0 } });
  const ai = await mockAi(page);
  errors = collectErrors(page);
  return { core, ai };
}

async function openChat(page: Page) {
  await launcher(page).click();
  await expect(field(page)).toBeEnabled();
}

const pendingAction = (minutes = 10): [string, unknown] => [
  "action.pending",
  {
    action_id: ACTION,
    tool: "add_to_cart",
    summary: "Thêm Linh Lan Dress (Kem, S) x1 vào giỏ",
    expires_at: new Date(Date.now() + minutes * 60_000).toISOString(),
  },
];

test("a Customer carries on with the newest conversation, with the access token", async ({
  page,
}) => {
  const { ai } = await signedIn(page);
  ai.routes["GET /chat/conversations"] = () => ({
    status: 200,
    body: [{ id: CONVERSATION, created_at: "2026-12-02T00:00:00Z" }],
  });
  ai.history = [
    { id: "u-1", role: "USER", content: "Hôm qua mình hỏi về đầm", cards: null },
    { id: "a-1", role: "ASSISTANT", content: "Mirra gợi ý đầm lụa.", cards: null },
  ];
  await page.goto("/");

  await openChat(page);

  await expect(chat(page).getByText("Mirra gợi ý đầm lụa.")).toBeVisible();
  expect(ai.count("POST /chat/guest-sessions")).toBe(0);
  expect(ai.count("POST /chat/conversations")).toBe(0);
  for (const call of ai.calls) {
    expect(call).toMatchObject({ session: null, token: expect.stringMatching(/^access-/) });
  }
  expect(await sidewaysOverflow(page)).toBeLessThanOrEqual(0);
  expect(errors).toEqual([]);
});

test("Staff see no chat until their own tools arrive", async ({ page }) => {
  const { core } = await signedIn(page);
  core.user = { ...USER, role: "STAFF" };
  await page.goto("/");

  await expect(page.getByRole("button", { name: USER.full_name })).toBeVisible();
  await expect(launcher(page)).toHaveCount(0);
});

test("the assistant asks to confirm, the Customer confirms, and the card says so", async ({
  page,
}) => {
  const { ai } = await signedIn(page);
  ai.routes[SEND] = () => ({
    status: 200,
    events: [...says("Mirra thêm đầm này vào giỏ nhé?").slice(0, 2), pendingAction()],
  });
  await page.goto("/");
  await openChat(page);

  await field(page).fill("Thêm đầm Linh Lan size S vào giỏ");
  await field(page).press("Enter");

  await expect(confirmCard(page).getByText("Thêm Linh Lan Dress (Kem, S) x1 vào giỏ")).toBeVisible();
  await expect(confirmCard(page).getByText(/hết hạn sau (10|9) phút/)).toBeVisible();
  expect(await sidewaysOverflow(page)).toBeLessThanOrEqual(0);

  await confirmCard(page).getByRole("button", { name: vi.chat.action.confirm }).click();

  await expect(confirmCard(page).getByText(vi.chat.action.confirmed)).toBeVisible();
  await expect(chat(page).getByText("Mirra đã thêm vào giỏ.")).toBeVisible();
  await expect(confirmCard(page).getByRole("button")).toHaveCount(0);
  expect(ai.count(`POST /chat/actions/${ACTION}/confirm`)).toBe(1);

  // The card is not kept once decided: a reload shows the saved messages only.
  await page.reload();
  await openChat(page);
  await expect(confirmCard(page)).toHaveCount(0);
  expect(errors).toEqual([]);
});

test("a waiting card comes back after a reload, and can be rejected", async ({ page }) => {
  const { ai } = await signedIn(page);
  ai.routes[SEND] = () => ({ status: 200, events: [...says("Thêm nhé?").slice(0, 2), pendingAction()] });
  await page.goto("/");
  await openChat(page);
  await field(page).fill("Thêm vào giỏ giúp mình");
  await field(page).press("Enter");
  await expect(confirmCard(page)).toBeVisible();
  ai.history = [
    { id: "u-1", role: "USER", content: "Thêm vào giỏ giúp mình", cards: null },
    { id: "a-1", role: "ASSISTANT", content: "Thêm nhé?", cards: null },
  ];

  await page.reload();
  await openChat(page);
  await confirmCard(page).getByRole("button", { name: vi.chat.action.reject }).click();

  await expect(confirmCard(page).getByText(vi.chat.action.rejected)).toBeVisible();
  expect(errors).toEqual([]);
});

// NOT YET RUN: written on 2026-12-03 without a browser at hand (the dev server was in use); the
// main session builds the app and runs it with the rest of the suite.
test("the products looked up on the way to a confirmation fold into one line, also after a reload", async ({
  page,
}) => {
  const { ai } = await signedIn(page);
  const card = {
    type: "products",
    items: ["linh-lan-dress", "suong-blouse", "mai-pleated-skirt", "may-silk-dress"].map((slug) => ({
      product_id: product(slug).id,
      slug,
      name: product(slug).name,
      thumbnail_url: `${STUB}/media/${slug}/0-0.svg`,
      price: product(slug).sale_price ?? product(slug).price,
      sale_price: product(slug).sale_price,
      in_stock: true,
    })),
  };
  ai.routes[SEND] = () => ({
    status: 200,
    events: [["card.products", card], ...says("Thêm nhé?").slice(0, 2), pendingAction()],
  });
  await page.goto("/");
  await openChat(page);
  await field(page).fill("Thêm Linh Lan Dress màu Kem size S vào giỏ");
  await field(page).press("Enter");
  await expect(confirmCard(page)).toBeVisible();

  const suggestions = chat(page).getByRole("region", { name: vi.chat.card.title });
  const folded = chat(page).getByRole("button", { name: "Đã tra cứu 4 sản phẩm · Xem" });
  await expect(folded).toHaveAttribute("aria-expanded", "false");
  await expect(suggestions).toHaveCount(0);

  await folded.click();

  const open = chat(page).getByRole("button", { name: "Đã tra cứu 4 sản phẩm · Ẩn" });
  await expect(open).toHaveAttribute("aria-expanded", "true");
  await expect(suggestions).toBeVisible();
  await expect(suggestions.getByRole("link", { name: "Xem Linh Lan Dress" })).toBeVisible();
  expect(await sidewaysOverflow(page)).toBeLessThanOrEqual(0);

  await open.click();
  await expect(suggestions).toHaveCount(0);

  // Read back from the saved messages, the same turn folds the same way.
  ai.history = [
    { id: "u-1", role: "USER", content: "Thêm Linh Lan Dress màu Kem size S vào giỏ", cards: null },
    { id: "a-1", role: "ASSISTANT", content: "Thêm nhé?", cards: [card] },
  ];
  await page.reload();
  await openChat(page);

  await expect(confirmCard(page)).toBeVisible();
  await expect(folded).toHaveAttribute("aria-expanded", "false");
  await expect(suggestions).toHaveCount(0);
  expect(errors).toEqual([]);
});

test("a card that has run out cannot be used", async ({ page }) => {
  const { ai } = await signedIn(page);
  ai.routes[SEND] = () => ({ status: 200, events: [pendingAction(-1)] });
  await page.goto("/");
  await openChat(page);
  await field(page).fill("Thêm vào giỏ");
  await field(page).press("Enter");

  await expect(confirmCard(page).getByText(vi.errors.ACTION_EXPIRED)).toBeVisible();
  await expect(confirmCard(page).getByRole("button")).toHaveCount(0);
});

test("an outfit set goes into the cart in the chosen sizes", async ({ page }) => {
  const { core, ai } = await signedIn(page);
  for (const slug of ["suong-blouse", "mai-pleated-skirt"]) {
    core.routes[`GET /products/${slug}`] = () => ({ status: 200, body: product(slug) });
  }
  const put: Record<string, unknown> = {};
  for (const id of [variant("suong-blouse", "S"), variant("suong-blouse", "M"), variant("mai-pleated-skirt", "M")]) {
    core.routes[`PUT /cart/items/${id}`] = (body) => {
      put[id] = body;
      return { status: 200, body: { items: [], subtotal: 0 } };
    };
  }
  const item = (slug: string, name: string, color: string, size: string, price: number) => ({
    variant_id: variant(slug, size),
    product_slug: slug,
    name,
    color,
    price,
    image_url: `${STUB}/media/${slug}/0-0.svg`,
    in_stock: true,
    try_on_enabled: true,
  });
  ai.routes[SEND] = () => ({
    status: 200,
    events: [
      [
        "card.outfit",
        {
          type: "outfit",
          outfit_id: "00000000-0000-4000-8000-000000000088",
          sets: [
            {
              index: 1,
              reason: "Áo kem sáng cân với chân váy đen, hợp đi làm.",
              items: [
                item("suong-blouse", "Suong Blouse", "Kem", "S", 445_000),
                item("mai-pleated-skirt", "Mai Pleated Skirt", "Đen", "M", 595_000),
              ],
            },
          ],
        },
      ],
      ...says("Set này hợp đi làm."),
    ],
  });
  await page.goto("/");
  await openChat(page);
  await field(page).fill("Phối đồ đi làm giúp mình");
  await field(page).press("Enter");

  const set = chat(page).getByRole("region", { name: "Set phối đồ 1/1" });
  await expect(set.getByText("Cả set: 1.040.000đ")).toBeVisible();
  await expect(set.getByRole("button", { name: /Thử/ })).toHaveCount(0); // with try-on (C10)
  await set.getByRole("button", { name: vi.chat.outfit.addAll }).click();
  await set.getByRole("combobox", { name: "Size Suong Blouse" }).selectOption({ label: "M" });
  await set.getByRole("button", { name: vi.chat.outfit.confirm }).click();

  await expect(set.getByText(vi.chat.outfit.added)).toBeVisible();
  expect(put).toEqual({
    [variant("suong-blouse", "M")]: { quantity: 1 },
    [variant("mai-pleated-skirt", "M")]: { quantity: 1 },
  });
  expect(await sidewaysOverflow(page)).toBeLessThanOrEqual(0);
  expect(errors).toEqual([]);
});
