// WTRY-E2E (S22): the webcam try-on with the development fake (`provider: "fake"`, plan C10
// section 6) and Chrome's fake camera, desktop and 390 px: the camera, the session, the live
// timer, a snapshot and the end the page sends at `max_seconds`. Its own file: the fake camera
// needs browser flags, and those force a worker of their own.
import { expect, test } from "@playwright/test";

import vi from "../messages/vi.json";
import { buildCatalog } from "../src/test/catalog-data.mjs";
import { mockAi, mockTryOn, WEBCAM } from "./ai-mock";
import { collectErrors, mockCore, sidewaysOverflow, USER } from "./core-mock";

const PORT = Number(process.env.E2E_PORT ?? 3100);
const STUB = `http://127.0.0.1:${process.env.E2E_STUB_PORT ?? PORT + 100}`;
const MEDIA = `${STUB}/media`;
const linhLan = buildCatalog(MEDIA).find((product) => product.slug === "linh-lan-dress")!;
const KEM_S = linhLan.variants.find((v) => v.color === "Kem" && v.size === "S")!.id;
const t = vi.tryon;

test.use({
  permissions: ["camera"],
  launchOptions: { args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"] },
});

test("camera, session, live timer, snapshot and the end", async ({ page }) => {
  const core = await mockCore(page, true);
  core.user = { ...USER, email_verified: true };
  core.routes["GET /products/linh-lan-dress"] = () => ({ status: 200, body: linhLan });
  const ai = await mockAi(page);
  const tryOn = mockTryOn(ai, MEDIA, {
    variant_id: KEM_S,
    product_name: "Linh Lan Dress",
    color: "Kem",
    product_id: linhLan.id,
    size: "S",
  });
  tryOn.state.accepted = true;
  const errors = collectErrors(page);

  await page.goto("/products/linh-lan-dress");
  await page
    .getByRole("region", { name: t.entry.title })
    .getByRole("button", { name: t.entry.webcam })
    .click();
  const webcam = page.getByRole("dialog", { name: t.box.webcamTitle });
  await webcam.getByRole("button", { name: t.webcam.start }).click();

  await expect(webcam.getByRole("timer")).toBeVisible();
  await webcam.getByRole("button", { name: t.webcam.snapshot }).click();
  await expect(webcam.getByText("Đã lưu 1 khung hình vào lịch sử.")).toBeVisible();
  // max_seconds is 5 here: the page ends the session by itself.
  await expect(webcam.getByText(t.webcam.ended)).toBeVisible({ timeout: 10_000 });
  await expect.poll(() => ai.count(`POST /webcam/sessions/${WEBCAM}/end`)).toBe(1);
  expect((tryOn.state.ended[0] as { used_seconds: number }).used_seconds).toBeGreaterThanOrEqual(5);
  await expect(webcam.getByRole("button", { name: t.webcam.photo })).toBeVisible();
  expect(await sidewaysOverflow(page)).toBe(0);
  expect(errors).toEqual([]);
  expect(ai.unexpected).toEqual([]);
});
