// WTRY-E2E: the AI screens of plan C10 in the browser, desktop and 390 px: the consent (S20),
// a photo try-on from the product page to the cart (S21), the quota and a failed job, "Thử cả
// set" from the chat, the video, the history with a photo deleted (S23), and the trace viewer
// (A12). The webcam (S22) is in tryon-webcam.spec.ts: it needs a browser with a fake camera.
// Both APIs are mocked (e2e/core-mock.ts, e2e/ai-mock.ts); nothing here calls a model or a
// provider. The job stream is answered as a body that ends after its frames (as in
// payment.spec.ts): a later state comes with the next opening or the re-read of the job.
import { expect, test, type Page } from "@playwright/test";

import vi from "../messages/vi.json";
import { buildCatalog } from "../src/test/catalog-data.mjs";
import { CONVERSATION, JOB, mockAi, mockTraces, mockTryOn, PHOTO, says, } from "./ai-mock";
import { collectErrors, mockCore, sidewaysOverflow, USER } from "./core-mock";

const PORT = Number(process.env.E2E_PORT ?? 3100);
const STUB = `http://127.0.0.1:${process.env.E2E_STUB_PORT ?? PORT + 100}`;
const MEDIA = `${STUB}/media`;
const PRODUCTS = buildCatalog(MEDIA);
const product = (slug: string) => PRODUCTS.find((item) => item.slug === slug)!;
const linhLan = product("linh-lan-dress");
const KEM_S = linhLan.variants.find((v) => v.color === "Kem" && v.size === "S")!.id;
const KEM_M = linhLan.variants.find((v) => v.color === "Kem" && v.size === "M")!.id;
const SEND = `POST /chat/conversations/${CONVERSATION}/messages`;

const t = vi.tryon;
let errors: string[];

/** A verified Customer on the product page, with both APIs mocked. */
async function customer(page: Page, { verified = true, role = "CUSTOMER" } = {}) {
  const core = await mockCore(page, true);
  core.user = { ...USER, email_verified: verified, role };
  for (const slug of ["linh-lan-dress", "suong-blouse", "mai-pleated-skirt"]) {
    core.routes[`GET /products/${slug}`] = () => ({ status: 200, body: product(slug) });
  }
  const ai = await mockAi(page);
  const tryOn = mockTryOn(ai, MEDIA, {
    variant_id: KEM_S,
    product_name: "Linh Lan Dress",
    color: "Kem",
    product_id: linhLan.id,
    size: "S",
  });
  errors = collectErrors(page);
  return { core, ai, tryOn };
}

const entry = (page: Page) => page.getByRole("region", { name: t.entry.title });
const box = (page: Page) => page.getByRole("dialog", { name: t.box.photoTitle });
const consent = (page: Page) => page.getByRole("dialog", { name: t.consent.title });

async function acceptTerms(page: Page) {
  await expect(consent(page).getByText(/OpenAI/)).toBeVisible();
  await consent(page).getByRole("checkbox", { name: t.consent.check }).check();
  await consent(page).getByRole("button", { name: t.consent.accept }).click();
  await expect(consent(page)).toBeHidden();
}

async function uploadPhoto(page: Page) {
  await box(page)
    .locator('input[type="file"]')
    .setInputFiles({ name: "me.jpg", mimeType: "image/jpeg", buffer: Buffer.from([0xff, 0xd8, 0xff, 0xd9]) });
  await expect(box(page).getByRole("radio", { name: "Chọn ảnh 1" })).toHaveAttribute("aria-checked", "true");
}

test.afterEach(() => {
  expect(errors).toEqual([]);
});

test("consent, upload, try-on, result and cart from the product page", async ({ page }) => {
  const { core, ai, tryOn } = await customer(page);
  let put: unknown = null;
  core.routes[`PUT /cart/items/${KEM_M}`] = (body) => {
    put = body;
    return { status: 200, body: { items: [], subtotal: 0 } };
  };
  await page.goto("/products/linh-lan-dress");
  await entry(page).getByRole("button", { name: t.entry.photo }).click();

  // S20 before anything is uploaded (B9 F5).
  await expect(consent(page).getByText(/FASHN/)).toBeVisible();
  expect(ai.count("GET /tryon/photos")).toBe(0);
  await acceptTerms(page);
  expect(ai.calls.find((call) => call.route === "POST /tryon/consent")?.body).toEqual({ terms_version: "2026-12" });

  await uploadPhoto(page);
  await box(page).getByRole("button", { name: t.run.start }).click();
  const result = box(page).getByRole("region", { name: t.result.title });
  await expect(result.getByRole("img", { name: "Ảnh thử đồ Linh Lan Dress" })).toBeVisible();
  await expect(result.getByText(t.result.saved)).toBeVisible();
  const sent = ai.calls.find((call) => call.route === "POST /tryon/jobs")!;
  expect(sent.body).toEqual({ kind: "IMAGE", photo_id: PHOTO, variant_ids: [KEM_S] });
  expect(sent.key).toMatch(/^[0-9a-f-]{36}$/);
  expect(tryOn.state.quota.image_remaining).toBe(4);

  // The size is asked only now (plan C10 rule 2).
  await result.getByRole("button", { name: t.result.addToCart }).click();
  await result.getByRole("combobox", { name: "Size Linh Lan Dress" }).selectOption({ label: "M" });
  await result.getByRole("button", { name: vi.sizeChoice.confirm }).click();
  await expect(result.getByText(vi.sizeChoice.addedOne)).toBeVisible();
  expect(put).toMatchObject({ quantity: 1 });

  expect(await sidewaysOverflow(page)).toBe(0);
  await box(page).getByRole("button", { name: t.box.close }).click();
  await expect(box(page)).toBeHidden();
});

test("a cached result uses no quota; no quota left locks the button", async ({ page }) => {
  const { tryOn } = await customer(page);
  tryOn.state.accepted = true;
  tryOn.state.photos = [{ id: PHOTO, url: `${MEDIA}/photos/me.svg`, created_at: "2026-12-05T00:00:00Z" }];
  tryOn.state.cached = true;
  await page.goto("/products/linh-lan-dress");
  await entry(page).getByRole("button", { name: t.entry.photo }).click();
  await box(page).getByRole("radio", { name: "Chọn ảnh 1" }).click();
  await box(page).getByRole("button", { name: t.run.start }).click();
  await expect(box(page).getByText(t.result.cached)).toBeVisible();
  await box(page).getByRole("button", { name: t.box.close }).click();

  tryOn.state.quota = { ...tryOn.state.quota, image_remaining: 0 };
  await page.reload();
  await expect(entry(page).getByRole("button", { name: t.entry.photo })).toBeDisabled();
  await expect(entry(page).getByText(/Bạn đã dùng hết 5 lượt thử ảnh hôm nay/)).toBeVisible();
});

test("a failed job says the try-on was given back", async ({ page }) => {
  const { tryOn } = await customer(page);
  tryOn.state.accepted = true;
  tryOn.state.photos = [{ id: PHOTO, url: `${MEDIA}/photos/me.svg`, created_at: "2026-12-05T00:00:00Z" }];
  tryOn.state.jobFrames = [["job.failed", { status: "FAILED", error_code: "TIMEOUT" }]];
  await page.goto("/products/linh-lan-dress");
  await entry(page).getByRole("button", { name: t.entry.photo }).click();
  await box(page).getByRole("radio", { name: "Chọn ảnh 1" }).click();
  await box(page).getByRole("button", { name: t.run.start }).click();
  await expect(box(page).getByText(/Thử đồ quá lâu.*Lượt đã được hoàn/)).toBeVisible();
});

test("'Thử cả set' from the chat sends both variants, and makes a video", async ({ page }) => {
  const { ai, tryOn } = await customer(page);
  tryOn.state.accepted = true;
  tryOn.state.photos = [{ id: PHOTO, url: `${MEDIA}/photos/me.svg`, created_at: "2026-12-05T00:00:00Z" }];
  const item = (slug: string, name: string, color: string) => ({
    variant_id: product(slug).variants.find((v) => v.color === color)!.id,
    product_slug: slug,
    name,
    color,
    price: 445_000,
    image_url: `${MEDIA}/${slug}/0-0.svg`,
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
              reason: "Hợp đi làm.",
              items: [
                item("suong-blouse", "Suong Blouse", "Kem"),
                item("mai-pleated-skirt", "Mai Pleated Skirt", product("mai-pleated-skirt").variants[0].color),
              ],
            },
          ],
        },
      ],
      ...says("Set này hợp đi làm."),
    ],
  });
  await page.goto("/");
  await page.getByRole("button", { name: vi.chat.launch, exact: true }).click();
  const chat = page.getByRole("dialog", { name: vi.chat.title });
  await chat.getByRole("textbox", { name: vi.chat.field }).fill("Phối đồ đi làm");
  await chat.getByRole("textbox", { name: vi.chat.field }).press("Enter");
  await chat.getByRole("button", { name: vi.chat.outfit.tryAll }).click();

  await box(page).getByRole("radio", { name: "Chọn ảnh 1" }).click();
  await box(page).getByRole("button", { name: t.run.startSet }).click();
  await expect(box(page).getByRole("region", { name: t.result.title })).toBeVisible();
  const sent = ai.calls.find((call) => call.route === "POST /tryon/jobs")!.body as { kind: string; variant_ids: string[] };
  expect(sent.kind).toBe("SET_IMAGE");
  expect(sent.variant_ids).toHaveLength(2);

  await box(page).getByRole("button", { name: t.result.video }).click();
  await expect(box(page).getByLabel(/Video thử đồ/)).toBeVisible();
  expect(ai.count(`POST /tryon/jobs/${JOB}/video`)).toBe(1);
});

test("S23 lists the history and deletes a photo after the confirmation", async ({ page }) => {
  const { core, ai, tryOn } = await customer(page);
  core.routes["GET /products"] = () => ({ status: 200, body: { items: [linhLan], page: 1, page_size: 30, total: 1 } });
  tryOn.state.accepted = true;
  tryOn.state.photos = [{ id: PHOTO, url: `${MEDIA}/photos/me.svg`, created_at: "2026-12-05T00:00:00Z" }];
  tryOn.state.history = [tryOn.done({ completed_at: new Date().toISOString() })];
  await page.goto("/account/try-on");

  await expect(page.getByRole("heading", { level: 1, name: t.history.title })).toBeVisible();
  await expect(page.getByText(/còn 30 ngày/)).toBeVisible();
  await page.getByRole("button", { name: "Xóa ảnh 1" }).click();
  const confirm = page.getByRole("dialog", { name: t.photos.deleteTitle });
  await confirm.getByRole("button", { name: t.photos.deleteConfirm }).click();
  await expect(page.getByText(t.history.noPhotos)).toBeVisible();
  await expect(page.getByText(t.history.empty)).toBeVisible();
  expect(ai.count(`DELETE /tryon/photos/${PHOTO}`)).toBe(1);

  // The account menu leads here.
  await page.goto("/account/profile");
  await page.getByRole("navigation", { name: vi.account.menu }).getByRole("link", { name: vi.account.tryOn }).click();
  await expect(page).toHaveURL(/\/account\/try-on$/);
});

test("A12 shows an Admin the conversations and one trace", async ({ page, isMobile }) => {
  test.skip(isMobile, "The back office is desktop only (B8)");
  const id = "00000000-0000-4000-8000-0000000000d1";
  const { ai } = await customer(page, { role: "ADMIN" });
  const row = {
    id,
    actor_role: "CUSTOMER",
    user_id: USER.id,
    created_at: "2026-12-05T02:00:00Z",
    last_message_at: "2026-12-05T02:05:00Z",
    message_count: 2,
    cost_usd: 0.0123,
    guardrail_flags: ["INPUT_INJECTION"],
  };
  mockTraces(ai, id, {
    conversation: row,
    messages: [{ id: "m1", role: "USER", content: "Tìm đầm", guardrail_flag: null, trace_id: "tr-1", cards: null, created_at: row.created_at }],
    actions: [],
    costs: [{ feature: "chat", units: 1, cost_usd: 0.0123 }],
    traces: [
      {
        trace_id: "tr-1",
        url: "https://langfuse.test/trace/tr-1",
        spans: [{ id: "s1", parent_id: null, type: "GENERATION", name: "agent", started_at: row.created_at, latency_ms: 900 }],
      },
    ],
    traces_available: true,
  }, row);
  await page.goto("/admin/traces");
  await page.getByRole("navigation", { name: vi.admin.nav }).getByRole("link", { name: vi.admin.tracesNav }).waitFor();
  const table = page.getByRole("table", { name: vi.admin.traces.table });
  await expect(table.getByText("INPUT_INJECTION")).toBeVisible();
  await table.getByRole("link", { name: /Xem hội thoại/ }).click();
  await expect(page.getByText("Tìm đầm")).toBeVisible();
  await expect(page.getByRole("link", { name: vi.admin.traces.langfuse })).toHaveAttribute(
    "href",
    "https://langfuse.test/trace/tr-1",
  );
});
