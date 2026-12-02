// WAOC-04: the guest chat (S24, M-Chat) and the FAQ page (S25) in the browser, desktop and
// 390 px. Pages rendered on the server read e2e/stub-core.mjs; the browser's own requests, the
// AI service included, are mocked. Nothing here calls a model.
import { expect, test, type Page } from "@playwright/test";

import vi from "../messages/vi.json";
import { BROKEN_VISITOR, FAQS } from "../src/test/catalog-data.mjs";
import { mockAi, problem, says } from "./ai-mock";
import { collectErrors, mockCore, sidewaysOverflow } from "./core-mock";

const PORT = Number(process.env.E2E_PORT ?? 3100);
const STUB = `http://127.0.0.1:${process.env.E2E_STUB_PORT ?? PORT + 100}`;
const CONVERSATION = "00000000-0000-4000-8000-000000000001";
const SEND = `POST /chat/conversations/${CONVERSATION}/messages`;

let errors: string[];

test.beforeEach(async ({ page }) => {
  await mockCore(page); // a guest
  errors = collectErrors(page);
});

const launcher = (page: Page) => page.getByRole("button", { name: vi.chat.launch, exact: true });
const chat = (page: Page) => page.getByRole("dialog", { name: vi.chat.title });
const field = (page: Page) => chat(page).getByRole("textbox", { name: vi.chat.field });

async function openChat(page: Page) {
  await launcher(page).click();
  await expect(field(page)).toBeEnabled();
}

function card(slug: string, name: string, extra: object = {}) {
  return {
    product_id: "00000000-0000-4000-8000-000000000042",
    slug,
    name,
    thumbnail_url: `${STUB}/media/${slug}/0-0.svg`,
    price: 995_000,
    sale_price: null,
    in_stock: true,
    try_on_enabled: true,
    ...extra,
  };
}

test("a guest asks, reads a streamed answer with product cards, and opens a product", async ({
  page,
  isMobile,
}) => {
  const ai = await mockAi(page);
  ai.routes[SEND] = () => ({
    status: 200,
    events: [
      ["message.start", { message_id: "m-1" }],
      ["tool.start", { tool: "search_products", label: "Đang tìm sản phẩm" }],
      ["tool.end", { tool: "search_products", ok: true }],
      [
        "card.products",
        {
          type: "products",
          action: "view",
          items: [
            card("linh-lan-dress", "Linh Lan Dress", {
              price: 649_000,
              sale_price: 649_000,
              original_price: 995_000,
            }),
          ],
        },
      ],
      ["token", { text: "Mirra gợi ý " }],
      ["token", { text: "<b>một mẫu</b> nhé." }],
      ["message.end", { message_id: "m-1" }],
    ],
  });
  await page.goto("/");
  expect(ai.calls).toEqual([]); // nothing is asked of the assistant before the chat is opened

  await openChat(page);
  await chat(page).getByRole("button", { name: "Tìm đầm đi tiệc cưới" }).click();

  const log = chat(page).getByRole("log", { name: vi.chat.transcript });
  await expect(log.getByText("Mirra gợi ý <b>một mẫu</b> nhé.")).toBeVisible();
  await expect(log.getByText("Tìm đầm đi tiệc cưới")).toBeVisible();
  const cards = chat(page).getByRole("region", { name: vi.chat.card.title });
  await expect(cards.getByText("Linh Lan Dress")).toBeVisible();
  // As on the list's cards (mockup S24): the price paid, the earlier one struck through.
  await expect(cards.locator(".text-sale")).toContainText("649.000đ");
  await expect(cards.locator("s")).toHaveText("995.000đ");
  await expect(log.locator("b")).toHaveCount(0); // the model's text is never HTML
  expect(ai.count("POST /chat/guest-sessions")).toBe(1);
  expect(ai.calls.find((call) => call.route === SEND)).toMatchObject({
    session: "session-1",
    body: { content: "Tìm đầm đi tiệc cưới" },
  });
  expect(await sidewaysOverflow(page)).toBeLessThanOrEqual(0);

  // The photo of the card arrives.
  await expect
    .poll(() => cards.locator("img").evaluate((image: HTMLImageElement) => image.naturalWidth))
    .toBeGreaterThan(0);

  await cards.getByRole("link", { name: "Xem Linh Lan Dress" }).click();

  await expect(page).toHaveURL(/\/products\/linh-lan-dress$/);
  // On a phone the chat gives way to the page; on a desktop it stays beside it.
  await expect(chat(page)).toBeVisible({ visible: !isMobile });
  expect(errors).toEqual([]);
});

test("the conversation comes back after a reload, from the saved messages", async ({ page }) => {
  const ai = await mockAi(page);
  await page.goto("/");
  await openChat(page);
  await field(page).fill("Chào Mirra");
  await field(page).press("Enter");
  await expect(chat(page).getByText("Mirra chào bạn.")).toBeVisible();
  ai.history = [
    { id: "u-1", role: "USER", content: "Chào Mirra", cards: null },
    { id: "a-1", role: "ASSISTANT", content: "Mirra chào bạn.", cards: null },
  ];

  await page.reload();
  await openChat(page);

  await expect(chat(page).getByText("Mirra chào bạn.")).toBeVisible();
  await expect(chat(page).getByText(/Bạn: Chào Mirra$/)).toBeVisible();
  expect(ai.count("POST /chat/guest-sessions")).toBe(1); // the session of this tab is kept
  expect(errors).toEqual([]);
});

test("two tabs share one guest session, and only one answers at a time", async ({ context }) => {
  const ai = await mockAi(context);
  await mockCore(context);
  let release!: () => void;
  const gate = new Promise<void>((resolve) => (release = resolve));
  ai.routes[SEND] = async () => {
    await gate; // the answer is not in yet
    return { status: 200, events: says("Mirra chào bạn.") };
  };
  const first = await context.newPage();
  const second = await context.newPage();
  await first.goto("/");
  await second.goto("/");

  await openChat(first);
  await field(first).fill("Xin chào");
  await field(first).press("Enter");
  await launcher(second).click(); // its input stays locked, so not openChat

  // The second tab joined the session of the first and cannot send while it waits.
  expect(ai.count("POST /chat/guest-sessions")).toBe(1);
  await expect(chat(second).getByText(vi.chat.elsewhere)).toBeVisible();
  await expect(field(second)).toBeDisabled();

  ai.history = [
    { id: "u-1", role: "USER", content: "Xin chào", cards: null },
    { id: "a-1", role: "ASSISTANT", content: "Mirra chào bạn.", cards: null },
  ];
  release();

  await expect(chat(first).getByText("Mirra chào bạn.")).toBeVisible();
  await expect(field(second)).toBeEnabled();
  await expect(chat(second).getByText("Mirra chào bạn.")).toBeVisible();
  await expect(chat(second).getByText(vi.chat.elsewhere)).toBeHidden();
  expect(ai.count("POST /chat/guest-sessions")).toBe(1);
});

test("two tabs on two products do not replace each other's conversation", async ({ context }) => {
  const ai = await mockAi(context);
  await mockCore(context);
  // As the real service: every new conversation has an id of its own.
  let made = 0;
  ai.routes["POST /chat/conversations"] = (body) => {
    const id = `00000000-0000-4000-8000-${String(++made).padStart(12, "0")}`;
    ai.routes[`GET /chat/conversations/${id}/messages`] = () => ({ status: 200, body: [] });
    const slug = (body as { context?: { product_slug?: string } }).context?.product_slug;
    return {
      status: 201,
      body: {
        id,
        created_at: "2026-12-02T00:00:00Z",
        page_context: slug ? { product_slug: slug, product_name: slug } : null,
      },
    };
  };
  const first = await context.newPage();
  const second = await context.newPage();
  await first.goto("/products/linh-lan-dress");
  await second.goto("/products/may-silk-dress");

  await openChat(first);
  await openChat(second);
  await first.waitForTimeout(3000); // long enough for a loop to show itself

  expect(ai.count("POST /chat/conversations")).toBeLessThanOrEqual(2);
  expect(ai.unexpected).toEqual([]);
});

test("the size chart says when it replaces a conversation that had messages", async ({ page }) => {
  await mockAi(page);
  await page.goto("/");
  await openChat(page);
  await field(page).fill("Xin chào");
  await field(page).press("Enter");
  await expect(chat(page).getByText("Mirra chào bạn.")).toBeVisible();
  await page.keyboard.press("Escape");

  await page.goto("/products/linh-lan-dress");
  await page.getByRole("button", { name: vi.sizeGuide.open }).click();
  await page
    .getByRole("dialog", { name: vi.sizeGuide.title })
    .getByRole("button", { name: vi.sizeGuide.ask })
    .click();

  await expect(chat(page).getByText("Đã mở cuộc trò chuyện mới về Linh Lan Dress")).toBeVisible();
  await expect(chat(page).getByText("Mirra chào bạn.")).toBeHidden();
});

test("the chat opens on the product page, and the size chart asks about the size", async ({
  page,
}) => {
  const ai = await mockAi(page);
  await page.goto("/products/linh-lan-dress");

  await page.getByRole("button", { name: vi.sizeGuide.open }).click();
  await page
    .getByRole("dialog", { name: vi.sizeGuide.title })
    .getByRole("button", { name: vi.sizeGuide.ask })
    .click();

  await expect(page.getByRole("dialog", { name: vi.sizeGuide.title })).toBeHidden();
  await expect(chat(page)).toBeVisible();
  await expect(chat(page).getByText(vi.chat.sizeHint)).toBeVisible();
  await expect(field(page)).toBeEnabled();
  expect(ai.calls.find((call) => call.route === "POST /chat/conversations")?.body).toEqual({
    context: { product_slug: "linh-lan-dress" },
  });
  await expect(chat(page).getByRole("link", { name: "Linh Lan Dress" })).toBeVisible();
  expect(errors).toEqual([]);
});

test("the limit locks the input", async ({ page }) => {
  const ai = await mockAi(page);
  ai.routes[SEND] = () => problem(429, "CHAT_LIMIT_REACHED", { reset_at: "2999-01-01T00:00:00Z" });
  await page.goto("/");
  await openChat(page);

  await field(page).fill("Tin thứ 21");
  await field(page).press("Enter");

  await expect(chat(page).getByRole("status")).toContainText("Bạn đã hết lượt nhắn");
  await expect(field(page)).toBeDisabled();
  await expect(field(page)).toHaveValue("Tin thứ 21");
});

test("a switched-off assistant says so, and an expired session starts again", async ({ page }) => {
  const ai = await mockAi(page);
  ai.routes["POST /chat/guest-sessions"] = () => problem(503, "FEATURE_DISABLED");
  await page.goto("/");

  await launcher(page).click();

  await expect(chat(page).getByText(vi.chat.disabled)).toBeVisible();
  await expect(field(page)).toBeDisabled();
  await expect(chat(page).getByRole("link", { name: vi.chat.faq })).toHaveAttribute("href", "/faq");

  ai.routes["POST /chat/guest-sessions"] = () => ({ status: 201, body: { guest_session_id: "s2" } });
  ai.routes[SEND] = () => problem(401, "GUEST_SESSION_INVALID");
  await chat(page).getByRole("button", { name: vi.chat.retry }).click();
  await expect(field(page)).toBeEnabled();
  await field(page).fill("Xin chào");
  await field(page).press("Enter");

  await expect(chat(page).getByText(vi.errors.GUEST_SESSION_INVALID)).toBeVisible();
  await expect(field(page)).toBeDisabled();
  ai.routes["POST /chat/guest-sessions"] = () => ({ status: 201, body: { guest_session_id: "s3" } });
  await chat(page).getByRole("button", { name: vi.chat.restart }).click();
  await expect(field(page)).toBeEnabled();
  await expect(field(page)).toBeFocused();
});

test("the chat fits the screen and closes with Escape", async ({ page }) => {
  await mockAi(page);
  await page.goto("/");
  await openChat(page);

  const box = await chat(page).boundingBox();
  const viewport = page.viewportSize()!;
  expect(box!.x + box!.width).toBeLessThanOrEqual(viewport.width + 1);
  expect(box!.height).toBeLessThanOrEqual(viewport.height + 1);
  expect(await sidewaysOverflow(page)).toBeLessThanOrEqual(0);

  await page.keyboard.press("Escape");

  await expect(chat(page)).toBeHidden();
  await expect(launcher(page)).toBeFocused();
});

/** The size S of the product page, as it is pressed. */
const sizeS = (page: Page) =>
  page.getByRole("group", { name: vi.product.size, exact: true }).getByText("S", { exact: true });

type Box = { x: number; y: number; width: number; height: number };
/** How much of two boxes lies one over the other, in px². */
const overlap = (a: Box | null, b: Box | null) =>
  a && b
    ? Math.max(0, Math.min(a.x + a.width, b.x + b.width) - Math.max(a.x, b.x)) *
      Math.max(0, Math.min(a.y + a.height, b.y + b.height) - Math.max(a.y, b.y))
    : 0;

test("from 1280 px the page makes room for the chat and stays usable beside it", async ({
  page,
  isMobile,
}) => {
  test.skip(isMobile, "the desktop widths");
  await mockAi(page);
  for (const width of [1366, 1440]) {
    await page.setViewportSize({ width, height: 800 });
    await page.goto("/products/linh-lan-dress");
    await openChat(page);

    const panel = (await chat(page).boundingBox())!;
    expect(panel.x).toBeGreaterThanOrEqual(width - 440 - 1);
    const header = page.getByRole("banner");
    // What the test at 1366 px found under the panel: the header's right end and the product.
    for (const control of [
      header.getByRole("button", { name: vi.search.open }),
      header.getByRole("link", { name: vi.account.signIn }),
      header.getByRole("button", { name: vi.shop.nav.open }),
      page.getByRole("heading", { level: 1, name: "Linh Lan Dress" }),
      page.getByRole("main").getByText("995.000đ", { exact: true }).first(),
      page.getByRole("button", { name: vi.sizeGuide.open }),
      sizeS(page),
    ]) {
      await expect(control).toBeVisible();
      expect(overlap(await control.boundingBox(), panel)).toBe(0);
    }
    expect(await sidewaysOverflow(page)).toBeLessThanOrEqual(0);
    // The page is usable while the chat stays open.
    await sizeS(page).click();
    await expect(page.getByRole("radio", { name: "S", exact: true })).toBeChecked();
    await expect(chat(page)).toBeVisible();

    await chat(page).getByRole("button", { name: vi.chat.close }).click();
    // Closed, the page has its whole width back, and the menu at 1440 px.
    if (width === 1440) {
      await expect(header.getByRole("navigation", { name: vi.shop.nav.label })).toBeVisible();
    }
  }
  expect(errors).toEqual([]);
});

test("below 1280 px the chat is a modal over the page, closed by a press beside it", async ({
  page,
  isMobile,
}) => {
  test.skip(isMobile, "a tablet width");
  await mockAi(page);
  await page.setViewportSize({ width: 1024, height: 768 });
  await page.goto("/products/linh-lan-dress");
  await openChat(page);

  const panel = (await chat(page).boundingBox())!;
  expect(panel.x).toBeGreaterThanOrEqual(1024 - 440 - 1);
  // The page under the dimmed layer cannot be used while the chat is open.
  await expect(page.getByRole("heading", { level: 1 })).toBeHidden();
  await page.mouse.click(100, 400);

  await expect(chat(page)).toBeHidden();
  await expect(page.getByRole("heading", { level: 1, name: "Linh Lan Dress" })).toBeVisible();
  expect(errors).toEqual([]);
});

test("the chat button never lies over a control of the page", async ({ page, isMobile }) => {
  test.skip(!isMobile, "the phone, where the page reaches the button's corner");
  await mockAi(page);
  await page.goto("/products/linh-lan-dress");
  const guide = page.getByRole("button", { name: vi.sizeGuide.open });
  await expect(guide).toBeVisible();

  // The test at 390 x 844 px found it over "Hướng dẫn chọn size" when the page opens.
  await expect
    .poll(async () => overlap(await launcher(page).boundingBox(), await guide.boundingBox()))
    .toBe(0);

  // Back at the end of the page, where room is kept for it.
  await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight));
  await expect(launcher(page)).toBeInViewport();
  for (const link of await page.getByRole("contentinfo").getByRole("link").all()) {
    expect(overlap(await launcher(page).boundingBox(), await link.boundingBox())).toBe(0);
  }
  await launcher(page).click();
  await expect(field(page)).toBeEnabled();
  expect(errors).toEqual([]);
});

test("the footer leads to the questions and the policies", async ({ page }) => {
  await page.goto("/");

  await page
    .getByRole("contentinfo")
    .getByRole("link", { name: vi.shop.faqLink, exact: true })
    .click();

  await expect(page).toHaveURL(/\/faq$/);
  // As in the mockup: "Hỗ trợ & chính sách" is the page, the questions its heading and title.
  await expect(page.getByRole("heading", { level: 1, name: vi.faq.title })).toBeVisible();
  await expect(page.getByRole("navigation", { name: vi.catalog.breadcrumb })).toContainText(
    vi.faq.crumb,
  );
  await expect(page).toHaveTitle(`${vi.faq.title} · Mirra`);
  const questions = page.getByRole("region", { name: vi.faq.kinds.FAQ });
  await expect(questions.locator("details")).toHaveCount(2);
  await expect(questions.locator("details").first()).toHaveJSProperty("open", true);
  const policies = page.getByRole("region", { name: vi.faq.kinds.POLICY });
  await policies.getByText(FAQS[2].question).click();
  await expect(policies.getByText(/Sản phẩm cần còn nguyên tem mác/)).toBeVisible();
  expect(await sidewaysOverflow(page)).toBeLessThanOrEqual(0);

  await page
    .getByRole("contentinfo")
    .getByRole("link", { name: vi.shop.policiesLink, exact: true })
    .click();
  await expect(page).toHaveURL(/\/faq#policies$/);
  await expect(policies).toBeInViewport();
  expect(errors).toEqual([]);
});

test.describe("when core-api cannot answer for the visitor", () => {
  test.use({ extraHTTPHeaders: { "x-forwarded-for": BROKEN_VISITOR } });

  test("the FAQ page shows the error, with a way to try again", async ({ page }) => {
    await page.goto("/faq");

    await expect(page.getByRole("heading", { name: vi.catalog.errorTitle })).toBeVisible();
    await expect(page.getByRole("alert").filter({ hasText: vi.errors.INTERNAL_ERROR })).toBeVisible();
    await expect(page.getByRole("button", { name: vi.catalog.retry })).toBeVisible();
    // The shop around it still works.
    await expect(page.getByRole("contentinfo")).toBeVisible();
    expect(errors).toEqual([]);
  });
});
