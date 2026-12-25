// WTRY-E2E (S22): the webcam try-on with the development fake (`provider: "fake"`, plan C10
// section 6) and Chrome's fake camera, desktop and 390 px: the camera, the session, the live
// timer, a snapshot and the end the page sends at `max_seconds`; and which way round customers
// see themselves on Mirra's own GPU (ADR 0040). Its own file: the fake camera needs browser
// flags, and those force a worker of their own.
import { renameSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

import { expect, test, type Locator, type Page } from "@playwright/test";

import vi from "../messages/vi.json";
import { buildCatalog } from "../src/test/catalog-data.mjs";
import { mockAi, mockTryOn, WEBCAM, type Ai } from "./ai-mock";
import { collectErrors, mockCore, sidewaysOverflow, USER } from "./core-mock";

const PORT = Number(process.env.E2E_PORT ?? 3100);
const STUB = `http://127.0.0.1:${process.env.E2E_STUB_PORT ?? PORT + 100}`;
const MEDIA = `${STUB}/media`;
const linhLan = buildCatalog(MEDIA).find((product) => product.slug === "linh-lan-dress")!;
const KEM_S = linhLan.variants.find((v) => v.color === "Kem" && v.size === "S")!.id;
const t = vi.tryon;

/**
 * A camera that sees red on its left and blue on its right: one Y4M frame, which Chrome plays
 * over and over. Every worker writes the same file, so it is put in place whole.
 */
function twoSidedCamera(): string {
  const [width, height] = [640, 360];
  const plane = (w: number, h: number, left: number, right: number) =>
    Buffer.from(Array.from({ length: w * h }, (_, i) => (i % w < w / 2 ? left : right)));
  const path = join(tmpdir(), "mirra-two-sided-camera.y4m");
  const draft = `${path}.${process.pid}`;
  writeFileSync(
    draft,
    Buffer.concat([
      Buffer.from(`YUV4MPEG2 W${width} H${height} F24:1 Ip A1:1 C420\nFRAME\n`),
      plane(width, height, 81, 41), // Y, then Cb and Cr at half the size
      plane(width / 2, height / 2, 90, 240),
      plane(width / 2, height / 2, 240, 110),
    ]),
  );
  try {
    renameSync(draft, path);
  } catch {
    return draft; // another worker's Chrome is reading the file: this worker keeps its own
  }
  return path;
}

test.use({
  permissions: ["camera"],
  launchOptions: {
    args: [
      "--use-fake-ui-for-media-stream",
      "--use-fake-device-for-media-stream",
      `--use-file-for-fake-video-capture=${twoSidedCamera()}`,
    ],
  },
});

/** The colours the customer sees in the left and in the right half of `shown`. */
async function sides(shown: Locator): Promise<string[]> {
  const png = (await shown.screenshot()).toString("base64");
  return shown.page().evaluate(async (data) => {
    const image = new Image();
    image.src = `data:image/png;base64,${data}`;
    await image.decode();
    const canvas = document.createElement("canvas");
    canvas.width = image.width;
    canvas.height = image.height;
    const pen = canvas.getContext("2d")!;
    pen.drawImage(image, 0, 0);
    return [0.25, 0.75].map((x) => {
      const [red, , blue] = pen.getImageData(image.width * x, image.height / 2, 1, 1).data;
      return Math.abs(red - blue) < 60 ? "neither" : red > blue ? "red" : "blue";
    });
  }, png);
}

/** What a mirror shows of a camera that sees red on its left and blue on its right. */
const MIRRORED = ["blue", "red"];

/** The webcam box of a dress, opened by a customer who may try it on; `change` its answers first. */
async function openBox(
  page: Page,
  change: (ai: Ai, state: ReturnType<typeof mockTryOn>["state"]) => void = () => {},
) {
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
  change(ai, tryOn.state);
  const errors = collectErrors(page);

  await page.goto("/products/linh-lan-dress");
  await page
    .getByRole("region", { name: t.entry.title })
    .getByRole("button", { name: t.entry.webcam })
    .click();
  const webcam = page.getByRole("dialog", { name: t.box.webcamTitle });
  return { ai, tryOn, errors, webcam };
}

test("camera, session, live timer, snapshot and the end", async ({ page }) => {
  const { ai, tryOn, errors, webcam } = await openBox(page);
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

test("customers see themselves as in a mirror from the camera to the last frame", async ({ page }) => {
  // The GPU, played by the test: it returns the camera frames as they come, so the box shows the
  // picture the garment would have been drawn on.
  let dressing = false;
  await page.routeWebSocket(/\/v1\/stream/, (gpu) => {
    gpu.onMessage((frame) => {
      if (dressing && typeof frame !== "string") gpu.send(frame);
    });
  });
  const { ai, errors, webcam } = await openBox(page, (ai, state) => {
    Object.assign(state.webcam, { provider: "selfhost" });
    ai.routes["POST /webcam/warm"] = () => ({ status: 204 });
    ai.routes["POST /webcam/sessions"] = () => ({
      status: 201,
      body: {
        id: WEBCAM,
        status: "OPEN",
        max_seconds: 20,
        used_seconds: null,
        started_at: new Date().toISOString(),
        provider_session: {
          provider: "selfhost",
          model: "wearact-h100",
          token: "token-gpu",
          ws_url: "wss://gpu.test/v1/stream?token=token-gpu",
          fps: 20,
          width: 832,
          height: 480,
        },
      },
    });
  });
  await webcam.getByRole("button", { name: t.webcam.start }).click();

  // The GPU is still starting: the box shows the camera itself.
  const preview = webcam.locator("video[data-preview]");
  await expect.poll(() => sides(preview)).toEqual(MIRRORED);

  dressing = true;
  await expect(webcam.getByRole("timer")).toBeVisible({ timeout: 10_000 });
  await expect(preview).toBeHidden();
  expect(await sides(webcam.getByLabel(t.webcam.videoLabel))).toEqual(MIRRORED);

  // The still is copied from the stream, as a snapshot is: both are what was on screen.
  await webcam.getByRole("button", { name: t.webcam.end }).click();
  expect(await sides(webcam.getByRole("img", { name: t.webcam.lastFrame }))).toEqual(MIRRORED);
  expect(errors).toEqual([]);
  expect(ai.unexpected).toEqual([]);
});
