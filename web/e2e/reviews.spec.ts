// C9 WREV-E1..E2: reviews in the browser (UC11; plan C9 section 5), on both projects (desktop
// 1440 px and mobile 390 px). S04 reads its first page of reviews on the server (e2e/stub-core.mjs)
// and the next ones in the browser (e2e/core-mock.ts); S19 is written from S18 against the mocked
// core.
import { expect, test } from "@playwright/test";

import vi from "../messages/vi.json";
import { lineReview } from "../src/test/administration-data.mjs";
import { reviewPage } from "../src/test/catalog-data.mjs";
import { KEM_M, ORDER_CODE, orderDetail } from "../src/test/orders-data.mjs";
import { collectErrors, mockCore, problem, sidewaysOverflow } from "./core-mock";

const PORT = Number(process.env.E2E_PORT ?? 3100);
const MEDIA = `http://127.0.0.1:${process.env.E2E_STUB_PORT ?? PORT + 100}/media`;
const t = vi.reviews;
const SLUG = "may-silk-dress";

test("C9 WREV-E1: S04 shows the rating by the name and the reviews, the first page from the server", async ({
  page,
  request,
}) => {
  // The first page is in the HTML the server sent.
  const html = await (await request.get(`/products/${SLUG}`)).text();
  expect(html).toContain("Vải lụa mềm, mặc mát.");

  const core = await mockCore(page);
  core.routes[`GET /products/${SLUG}/reviews`] = (_body, url) => ({
    status: 200,
    body: reviewPage(SLUG, Number(url?.searchParams.get("page")), Number(url?.searchParams.get("page_size"))),
  });
  const errors = collectErrors(page);

  await page.goto(`/products/${SLUG}`);
  // 5, 4, 5, 5, 4, 5, 4: 4.6 with one decimal (D15).
  const rating = page.getByRole("link", { name: /Đánh giá 4,6 trên 5 sao, 7 đánh giá/ });
  await expect(rating).toBeVisible();
  await rating.click();
  await expect(page).toHaveURL(new RegExp(`/products/${SLUG}#danh-gia$`));

  const block = page.getByRole("region", { name: t.title });
  await expect(block).toBeInViewport();
  await expect(block.getByText("4,6 / 5")).toBeVisible();
  await expect(block.getByRole("article")).toHaveCount(5);
  await expect(block.getByRole("article").first()).toContainText("Thu H.");
  await block.getByRole("button", { name: t.more }).click();
  await expect(block.getByRole("article")).toHaveCount(7);
  await expect(block.getByRole("button", { name: t.more })).toHaveCount(0);
  expect(core.calls.find((call) => call.route === `GET /products/${SLUG}/reviews`)?.query).toBe("?page=2&page_size=5");
  expect(await sidewaysOverflow(page)).toBe(0);
  expect(errors).toEqual([]);
});

test("C9 WREV-E2: a Customer reviews a delivered line with S19, then sees her stars", async ({ page }) => {
  const core = await mockCore(page, true);
  /** The detail as the mock changes it: the data file infers `review: null` too narrowly. */
  type Detail = Record<string, unknown> & { items: Record<string, unknown>[] };
  let detail = orderDetail(MEDIA, { status: "DELIVERED", can_cancel: false }) as unknown as Detail;
  core.routes[`GET /orders/${ORDER_CODE}`] = () => ({ status: 200, body: detail });
  let first = true;
  core.routes[`POST /orders/${ORDER_CODE}/reviews`] = (body) => {
    if (first) {
      first = false;
      return problem(422, "REVIEW_NOT_ALLOWED");
    }
    const sent = body as { rating: number; content?: string };
    detail = { ...detail, items: [{ ...detail.items[0], review: lineReview({ rating: sent.rating, content: sent.content ?? null }) }] };
    return {
      status: 201,
      body: { rating: sent.rating, content: sent.content ?? null, created_at: new Date().toISOString(), author: "Thu H.", color: "Kem", size: "M" },
    };
  };
  const errors = collectErrors(page, [`/orders/${ORDER_CODE}/reviews`]);

  await page.goto(`/account/orders/${ORDER_CODE}`);
  await page.getByRole("button", { name: t.write.openOf.replace("{name}", "Linh Lan Dress") }).click();
  const dialog = page.getByRole("dialog", { name: t.write.title });
  await expect(dialog).toBeVisible();
  // The dialog fits the screen at 390 px too.
  const box = await dialog.boundingBox();
  expect(box!.x).toBeGreaterThanOrEqual(0);
  expect(box!.x + box!.width).toBeLessThanOrEqual(page.viewportSize()!.width);
  expect(await sidewaysOverflow(page)).toBe(0);

  await dialog.getByRole("button", { name: t.write.submit }).click();
  await expect(dialog.getByText(t.write.ratingRequired)).toBeVisible();
  // The stars are a radio group: the keyboard moves between them.
  await dialog.getByRole("radio", { name: "3 sao" }).focus();
  await page.keyboard.press("ArrowRight");
  await expect(dialog.getByRole("radio", { name: "4 sao" })).toBeChecked();
  await expect(dialog.getByText("Bạn chọn 4 / 5 sao")).toBeVisible();
  await dialog.getByLabel(t.write.content).fill("Vải đẹp, đúng size.");
  await expect(dialog.getByText("19/2000")).toBeVisible();

  await dialog.getByRole("button", { name: t.write.submit }).click();
  await expect(dialog.getByRole("alert")).toHaveText(t.write.errors.REVIEW_NOT_ALLOWED);
  await dialog.getByRole("button", { name: t.write.submit }).click();
  await expect(dialog).toBeHidden();
  await expect(page.getByText(t.yours.replace("{rating}", "4"))).toBeVisible();
  expect(core.calls.filter((call) => call.route === `POST /orders/${ORDER_CODE}/reviews`).at(-1)?.body).toEqual({
    variant_id: KEM_M,
    rating: 4,
    content: "Vải đẹp, đúng size.",
  });
  expect(errors).toEqual([]);
});
