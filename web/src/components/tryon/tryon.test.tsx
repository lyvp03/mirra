// WTRY-02 (S20, B9 F5), WTRY-03 (S21, B9 F1–F4) and WTRY-04 (the S04 entry, B9 UC12 R1–R5):
// the try-on box opened from the product page, against a fake ai-service (plan C10 section 2).
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { ProductView } from "@/components/shop/product-view";
import { productBySlug } from "@/test/catalog";
import { CUSTOMER, fakeCore, GUEST_ROUTES, json, problem, signedInRoutes } from "@/test/core";
import { renderApp } from "@/test/render";
import {
  doneJob,
  job,
  JOB_ID,
  jobStream,
  LINH_LAN_KEM,
  PHOTO_ID,
  photo,
  quota,
  route,
  tryOnRoutes,
  VERIFIED,
  VIDEO_ID,
  withTryOn,
} from "@/test/tryon";

import vi_ from "../../../messages/vi.json";

vi.mock("next/navigation", () => ({
  usePathname: () => "/products/linh-lan-dress",
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
}));

const t = vi_.tryon;

type Routes = Parameters<typeof fakeCore>[0];

function show(routes: Routes, options: Parameters<typeof withTryOn>[1] = {}, slug = "linh-lan-dress") {
  const core = fakeCore(routes);
  const view = renderApp(
    withTryOn(
      <ProductView product={productBySlug(slug)} breadcrumb={null} freeRules={[]} />,
      options,
    ),
    core,
  );
  return { core, view };
}

const entry = () => screen.findByRole("region", { name: t.entry.title });
const box = () => screen.findByRole("dialog", { name: t.box.photoTitle });

async function openBox() {
  fireEvent.click(await within(await entry()).findByRole("button", { name: t.entry.photo }));
  return within(await box());
}

describe("the try-on entry of S04 (WTRY-04, UC12 R1–R5)", () => {
  it("R1: a guest gets a sign-in link that comes back here", async () => {
    show(GUEST_ROUTES);
    const link = within(await entry()).getByRole("link", { name: t.entry.signIn });
    expect(link.getAttribute("href")).toContain("/login?next=");
    expect(link.getAttribute("href")).toContain(encodeURIComponent("/products/linh-lan-dress"));
  });

  it("R2: an unverified Customer sees the button locked with the reason", async () => {
    show(signedInRoutes(CUSTOMER));
    const button = await within(await entry()).findByRole("button", { name: t.entry.photo });
    expect(button).toBeDisabled();
    expect(button).toHaveAccessibleDescription(t.entry.unverified);
  });

  it("R3: no photo try-on left today locks the button and says when", async () => {
    const { core } = show(tryOnRoutes({ [route("GET", "/tryon/quota")]: () => json(200, quota(0)) }));
    const block = within(await entry());
    await waitFor(() => expect(block.getByRole("button", { name: t.entry.photo })).toBeDisabled());
    expect(block.getByText(/Bạn đã dùng hết 5 lượt thử ảnh hôm nay/)).toBeInTheDocument();
    expect(core.count(route("POST", "/tryon/jobs"))).toBe(0);
  });

  it("R5: a verified Customer with quota left may try on, by webcam too when one is free", async () => {
    show(tryOnRoutes());
    const block = within(await entry());
    expect(await block.findByText("Hôm nay còn 4/5 lượt thử ảnh")).toBeInTheDocument();
    expect(block.getByRole("button", { name: t.entry.photo })).toBeEnabled();
    expect(await block.findByRole("button", { name: t.entry.webcam })).toBeEnabled();
  });

  it("offers no webcam when none is available today", async () => {
    show(
      tryOnRoutes({
        [route("GET", "/webcam/availability")]: () =>
          json(200, { available: false, has_session_today: false, has_budget: true, session_seconds: 20 }),
      }),
    );
    const block = within(await entry());
    await block.findByText("Hôm nay còn 4/5 lượt thử ảnh");
    expect(block.queryByRole("button", { name: t.entry.webcam })).not.toBeInTheDocument();
  });

  it("is hidden when try-on is off, for a product without it, and for Staff", async () => {
    show(tryOnRoutes(), { enabled: false });
    await screen.findByRole("heading", { level: 1 });
    expect(screen.queryByRole("region", { name: t.entry.title })).not.toBeInTheDocument();

    const tryOff = { ...productBySlug("linh-lan-dress"), try_on_enabled: false };
    renderApp(
      withTryOn(<ProductView product={tryOff} breadcrumb={null} freeRules={[]} />),
      fakeCore(tryOnRoutes()),
    );
    await waitFor(() => expect(screen.getAllByRole("heading", { level: 1 })).toHaveLength(2));
    expect(screen.queryByRole("region", { name: t.entry.title })).not.toBeInTheDocument();
  });

  it("is hidden for Staff", async () => {
    show(signedInRoutes({ ...VERIFIED, role: "STAFF" }));
    await screen.findByRole("heading", { level: 1 });
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(screen.queryByRole("region", { name: t.entry.title })).not.toBeInTheDocument();
  });

  it("R4: after AI_BUDGET_EXCEEDED the photo try-on locks as paused", async () => {
    show(tryOnRoutes({ [route("POST", "/tryon/jobs")]: () => problem(503, "AI_BUDGET_EXCEEDED") }));
    const dialog = await openBox();
    fireEvent.click(await dialog.findByRole("radio", { name: "Chọn ảnh 1" }));
    fireEvent.click(dialog.getByRole("button", { name: t.run.start }));
    expect(await dialog.findByText(vi_.errors.AI_BUDGET_EXCEEDED)).toBeInTheDocument();
    expect(dialog.getByRole("button", { name: t.entry.paused })).toBeDisabled();
    fireEvent.click(dialog.getByRole("button", { name: t.box.close }));
    const block = within(await entry());
    expect(await block.findByRole("button", { name: t.entry.paused })).toBeDisabled();
    expect(block.getByText(t.entry.pausedText)).toBeInTheDocument();
  });
});

describe("the consent S20 (WTRY-02, B9 F5)", () => {
  const notYet = (version = "2026-12") => ({
    [route("GET", "/tryon/consent")]: () =>
      json(200, { terms_version: version, accepted: false, accepted_at: null }),
  });

  it("comes before anything is uploaded, naming every processor and the kept days", async () => {
    const { core } = show(tryOnRoutes({ ...notYet(), [route("POST", "/tryon/consent")]: () => json(204) }), {
      settings: { retentionDays: 14 },
    });
    fireEvent.click(await within(await entry()).findByRole("button", { name: t.entry.photo }));

    const consentDialog = await screen.findByRole("dialog", { name: t.consent.title });
    // S20 lies over the box (z-40), its dimmed overlay too, or nothing in it can be clicked.
    expect(consentDialog).toHaveClass("z-50");
    expect(document.querySelectorAll(".fixed.inset-0.z-50")).toHaveLength(1);
    const consent = within(consentDialog);
    expect(consent.getByText(/OpenAI/)).toBeInTheDocument();
    expect(consent.getByText(/FASHN.*3 ngày/)).toBeInTheDocument();
    expect(consent.getByText(/iKawn.*không ghi lại/)).toBeInTheDocument();
    expect(consent.getByText(/sau 14 ngày/)).toBeInTheDocument();
    expect(consent.getByText(/“Ảnh của tôi”/)).toBeInTheDocument();
    expect(consent.getByText(/gửi email/)).toBeInTheDocument();
    expect(core.count(route("GET", "/tryon/photos"))).toBe(0);

    // The box is not ticked: nothing is sent.
    fireEvent.click(consent.getByRole("button", { name: t.consent.accept }));
    expect(await consent.findByText(t.consent.required)).toBeInTheDocument();
    expect(core.count(route("POST", "/tryon/consent"))).toBe(0);

    fireEvent.click(consent.getByRole("checkbox", { name: t.consent.check }));
    fireEvent.click(consent.getByRole("button", { name: t.consent.accept }));
    await waitFor(() => expect(core.count(route("POST", "/tryon/consent"))).toBe(1));
    expect(core.calls.find((call) => call.route === route("POST", "/tryon/consent"))!.body).toEqual({
      terms_version: "2026-12",
    });
    expect(await within(await box()).findByRole("radio", { name: "Chọn ảnh 1" })).toBeInTheDocument();
  });

  it("'Để sau' closes the box without a word to ai-service", async () => {
    const { core } = show(tryOnRoutes(notYet()));
    fireEvent.click(await within(await entry()).findByRole("button", { name: t.entry.photo }));
    const consent = within(await screen.findByRole("dialog", { name: t.consent.title }));
    fireEvent.click(consent.getByRole("button", { name: t.consent.later }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(core.count(route("POST", "/tryon/consent"))).toBe(0);
  });

  it("cannot be accepted for a version the web has no text for", async () => {
    show(tryOnRoutes(notYet("2027-01")));
    fireEvent.click(await within(await entry()).findByRole("button", { name: t.entry.photo }));
    const consent = within(await screen.findByRole("dialog", { name: t.consent.title }));
    expect(consent.getByText(t.consent.unknown)).toBeInTheDocument();
    expect(consent.queryByRole("button", { name: t.consent.accept })).not.toBeInTheDocument();
  });

  it("shows the 2026-11 wording while that version is in force", async () => {
    show(tryOnRoutes(notYet("2026-11")));
    fireEvent.click(await within(await entry()).findByRole("button", { name: t.entry.photo }));
    const consent = within(await screen.findByRole("dialog", { name: t.consent.title }));
    expect(consent.getByText(/Lịch sử thử đồ/)).toBeInTheDocument();
    expect(consent.queryByText(/FASHN/)).not.toBeInTheDocument();
  });

  it("comes back when a later call needs it, then retries that call once", async () => {
    let jobs = 0;
    const { core } = show(
      tryOnRoutes({
        [route("POST", "/tryon/jobs")]: () =>
          ++jobs === 1 ? problem(403, "CONSENT_REQUIRED") : json(200, doneJob()),
        [route("POST", "/tryon/consent")]: () => json(204),
      }),
    );
    const dialog = await openBox();
    fireEvent.click(await dialog.findByRole("radio", { name: "Chọn ảnh 1" }));
    fireEvent.click(dialog.getByRole("button", { name: t.run.start }));

    const consent = within(await screen.findByRole("dialog", { name: t.consent.title }));
    fireEvent.click(consent.getByRole("checkbox", { name: t.consent.check }));
    fireEvent.click(consent.getByRole("button", { name: t.consent.accept }));

    expect(await dialog.findByText(t.result.cached)).toBeInTheDocument();
    expect(core.count(route("POST", "/tryon/jobs"))).toBe(2);
  });
});

describe("the photo try-on S21 (WTRY-03)", () => {
  it("F1: runs on a saved photo, follows the stream and shows the result with its actions", async () => {
    const { core } = show(
      tryOnRoutes({
        [route("POST", "/tryon/jobs")]: () => json(202, job()),
        [route("GET", `/tryon/jobs/${JOB_ID}/stream`)]: () =>
          jobStream([
            ["job.status", { status: "PENDING" }],
            ["job.status", { status: "PROCESSING" }],
            ["job.completed", { job: doneJob() }],
          ]),
      }),
    );
    const dialog = await openBox();
    expect(await dialog.findByText("Hôm nay còn 4/5 lượt ảnh · 2/2 video")).toBeInTheDocument();
    expect(dialog.getByRole("button", { name: t.run.start })).toBeDisabled();
    expect(dialog.getByText(t.run.noPhoto)).toBeInTheDocument();

    fireEvent.click(await dialog.findByRole("radio", { name: "Chọn ảnh 1" }));
    fireEvent.click(dialog.getByRole("button", { name: t.run.start }));

    const result = within(await dialog.findByRole("region", { name: t.result.title }));
    expect(result.getByRole("img", { name: "Ảnh thử đồ Linh Lan Dress" })).toHaveAttribute(
      "src",
      `http://media.test/results/${JOB_ID}.jpg`,
    );
    expect(result.getByText(t.result.saved)).toBeInTheDocument();
    expect(result.getByRole("link", { name: t.result.download })).toHaveAttribute(
      "href",
      `http://media.test/results/${JOB_ID}.jpg`,
    );
    expect(result.queryByText(t.result.cached)).not.toBeInTheDocument();
    const sent = core.calls.find((call) => call.route === route("POST", "/tryon/jobs"))!;
    expect(sent.body).toEqual({ kind: "IMAGE", photo_id: PHOTO_ID, variant_ids: [LINH_LAN_KEM] });
    expect((sent.init.headers as Record<string, string>)["Idempotency-Key"]).toMatch(/^[0-9a-f-]{36}$/);

    // The size is asked only now (rule 2, 10).
    fireEvent.click(result.getByRole("button", { name: t.result.addToCart }));
    const size = await result.findByRole("combobox", { name: "Size Linh Lan Dress" });
    expect(size).toHaveValue("");
    expect(within(size).getAllByRole("option").map((option) => option.textContent)).toEqual([
      "Chọn size",
      "S",
      "M",
    ]);
  });

  it("tries on the colour chosen in the box, with that colour's first size", async () => {
    const { core } = show(tryOnRoutes({ [route("POST", "/tryon/jobs")]: () => json(200, doneJob()) }));
    const dialog = await openBox();
    fireEvent.change(await dialog.findByRole("combobox", { name: "Màu thử của Linh Lan Dress" }), {
      target: { value: "Đen" },
    });
    fireEvent.click(await dialog.findByRole("radio", { name: "Chọn ảnh 1" }));
    fireEvent.click(dialog.getByRole("button", { name: t.run.start }));
    expect(await dialog.findByText(t.result.cached)).toBeInTheDocument();
    const black = productBySlug("linh-lan-dress").variants.find((v) => v.color === "Đen" && v.size === "S")!.id;
    expect(core.calls.find((call) => call.route === route("POST", "/tryon/jobs"))!.body).toMatchObject({
      variant_ids: [black],
    });
  });

  it("says a failed job gave the try-on back", async () => {
    show(
      tryOnRoutes({
        [route("POST", "/tryon/jobs")]: () => json(202, job()),
        [route("GET", `/tryon/jobs/${JOB_ID}/stream`)]: () =>
          jobStream([["job.failed", { status: "FAILED", error_code: "PROVIDER_ERROR" }]]),
      }),
    );
    const dialog = await openBox();
    fireEvent.click(await dialog.findByRole("radio", { name: "Chọn ảnh 1" }));
    fireEvent.click(dialog.getByRole("button", { name: t.run.start }));
    expect(await dialog.findByText(/Dịch vụ thử đồ gặp lỗi.*Lượt đã được hoàn/)).toBeInTheDocument();
    expect(dialog.getByRole("button", { name: t.failed.retry })).toBeInTheDocument();
  });

  it("F3: QUOTA_EXCEEDED says until when", async () => {
    show(
      tryOnRoutes({
        [route("POST", "/tryon/jobs")]: () =>
          problem(429, "QUOTA_EXCEEDED", { reset_at: "2026-12-05T17:00:00Z" }),
      }),
    );
    const dialog = await openBox();
    fireEvent.click(await dialog.findByRole("radio", { name: "Chọn ảnh 1" }));
    fireEvent.click(dialog.getByRole("button", { name: t.run.start }));
    expect(await dialog.findByText(/Bạn đã hết lượt thử hôm nay\. Lượt mới từ/)).toBeInTheDocument();
  });

  it("F2: checks the size and type before sending, and shows why ai-service refused a photo", async () => {
    const { core } = show(
      tryOnRoutes({
        [route("POST", "/tryon/photos")]: () =>
          problem(422, "INVALID_PERSON_PHOTO", { detail: "Ảnh có nhiều người." }),
      }),
    );
    const dialog = await openBox();
    const input = (await dialog.findByLabelText(t.photos.uploadHint)) as HTMLInputElement;

    const big = new File([new Uint8Array(5 * 1024 * 1024 + 1)], "big.jpg", { type: "image/jpeg" });
    fireEvent.change(input, { target: { files: [big] } });
    expect(await dialog.findByText(vi_.errors.FILE_TOO_LARGE)).toBeInTheDocument();
    fireEvent.change(input, { target: { files: [new File(["x"], "a.gif", { type: "image/gif" })] } });
    expect(await dialog.findByText(vi_.errors.UNSUPPORTED_FILE_TYPE)).toBeInTheDocument();
    expect(core.count(route("POST", "/tryon/photos"))).toBe(0);

    fireEvent.change(input, { target: { files: [new File(["x"], "me.jpg", { type: "image/jpeg" })] } });
    expect(await dialog.findByText(/Ảnh có nhiều người\./)).toBeInTheDocument();
    expect(core.count(route("POST", "/tryon/photos"))).toBe(1);
  });

  it("lists the photos to delete when three are saved", async () => {
    const third = "00000000-0000-4000-8000-0000000000a3";
    const { core } = show(
      tryOnRoutes({
        [route("GET", "/tryon/photos")]: () =>
          json(200, [photo(), photo("00000000-0000-4000-8000-0000000000a2"), photo(third)]),
        [route("DELETE", `/tryon/photos/${third}`)]: () => json(204),
      }),
    );
    const dialog = await openBox();
    expect(dialog.queryByRole("button", { name: t.photos.upload })).not.toBeInTheDocument();
    fireEvent.click(await dialog.findByRole("button", { name: "Xóa ảnh 3" }));
    const confirmDialog = await screen.findByRole("dialog", { name: t.photos.deleteTitle });
    expect(confirmDialog).toHaveClass("z-50"); // over the box
    const confirm = within(confirmDialog);
    fireEvent.click(confirm.getByRole("button", { name: t.photos.deleteConfirm }));
    await waitFor(() => expect(core.count(route("DELETE", `/tryon/photos/${third}`))).toBe(1));
    expect(await dialog.findByRole("button", { name: t.photos.upload })).toBeInTheDocument();
  });

  it("ADR 0041: no video part and no video count when the provider makes no videos", async () => {
    show(
      tryOnRoutes({
        [route("GET", "/tryon/quota")]: () => json(200, { ...quota(), video_available: false }),
        [route("POST", "/tryon/jobs")]: () => json(200, doneJob()),
      }),
    );
    const dialog = await openBox();
    expect(await dialog.findByText("Hôm nay còn 4/5 lượt ảnh")).toBeInTheDocument();
    fireEvent.click(await dialog.findByRole("radio", { name: "Chọn ảnh 1" }));
    fireEvent.click(dialog.getByRole("button", { name: t.run.start }));
    expect(await dialog.findByRole("button", { name: t.result.again })).toBeInTheDocument();
    expect(dialog.queryByRole("button", { name: t.result.video })).not.toBeInTheDocument();
  });

  it("UC13: makes a video of the result on the same stream", async () => {
    show(
      tryOnRoutes({
        [route("POST", "/tryon/jobs")]: () => json(200, doneJob()),
        [route("POST", `/tryon/jobs/${JOB_ID}/video`)]: () =>
          json(202, job({ id: VIDEO_ID, kind: "VIDEO", source_job_id: JOB_ID })),
        [route("GET", `/tryon/jobs/${VIDEO_ID}/stream`)]: () =>
          jobStream([
            [
              "job.completed",
              { job: doneJob({ id: VIDEO_ID, kind: "VIDEO", result_url: "http://media.test/v.mp4" }) },
            ],
          ]),
      }),
    );
    const dialog = await openBox();
    fireEvent.click(await dialog.findByRole("radio", { name: "Chọn ảnh 1" }));
    fireEvent.click(dialog.getByRole("button", { name: t.run.start }));
    fireEvent.click(await dialog.findByRole("button", { name: t.result.video }));
    const video = await dialog.findByLabelText("Video thử đồ Linh Lan Dress");
    expect(video).toHaveAttribute("src", "http://media.test/v.mp4");
  });
});
