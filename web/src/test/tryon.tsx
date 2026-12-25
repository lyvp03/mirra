// ai-service's try-on, webcam and trace answers for the component tests (plan C10 section 2).
import type { ReactNode } from "react";

import { DEFAULT_TRYON_SETTINGS, type TryOnSettings } from "@/lib/catalog/settings";
import { TryOnProvider, type CategorySlots } from "@/lib/tryon/context";

import { CATEGORIES, productBySlug } from "./catalog";

/** The slots of the test catalog's categories, as the shop frame hands them to the box. */
export const SLOTS: CategorySlots = Object.fromEntries(
  CATEGORIES.map((category) => [category.slug, category.slot]),
);
import { CUSTOMER, json, problem, signedInRoutes, type Call } from "./core";

export const VERIFIED = { ...CUSTOMER, email_verified: true };

export const PHOTO_ID = "00000000-0000-4000-8000-0000000000a1";
export const JOB_ID = "00000000-0000-4000-8000-0000000000b1";
export const VIDEO_ID = "00000000-0000-4000-8000-0000000000b2";
export const SESSION_ID = "00000000-0000-4000-8000-0000000000c1";

const AI = "/ai/v1";
export const route = (method: string, path: string) => `${method} ${AI}${path}`;

export const photo = (id = PHOTO_ID, url = `http://media.test/photos/${id}.jpg`) => ({
  id,
  url,
  created_at: "2026-12-04T03:00:00Z",
});

export const quota = (image = 4, video = 2, reset_at = "2026-12-05T17:00:00Z") => ({
  image_remaining: image,
  video_remaining: video,
  reset_at,
});

const linhLan = productBySlug("linh-lan-dress");
/** The first size of Kem: the variant a photo try-on of Kem uses (plan C10 rule 2). */
export const LINH_LAN_KEM = linhLan.variants.find((v) => v.color === "Kem" && v.size === "S")!.id;

export const job = (change: Record<string, unknown> = {}) => ({
  id: JOB_ID,
  kind: "IMAGE",
  status: "PENDING",
  items: [
    {
      variant_id: LINH_LAN_KEM,
      product_name: "Linh Lan Dress",
      color: "Kem",
      product_id: linhLan.id,
      size: "S",
    },
  ],
  photo_id: PHOTO_ID,
  source_job_id: null,
  result_url: null,
  error_code: null,
  created_at: "2026-12-05T03:00:00Z",
  completed_at: null,
  ...change,
});

export const doneJob = (change: Record<string, unknown> = {}) =>
  job({
    status: "COMPLETED",
    result_url: `http://media.test/results/${JOB_ID}.jpg`,
    completed_at: "2026-12-05T03:00:20Z",
    ...change,
  });

const encoder = new TextEncoder();

/** A `text/event-stream` answer of the job stream, ended after its frames. */
export function jobStream(frames: [string, unknown][], { hang = false } = {}): Response {
  const text = frames.map(([event, data]) => `event: ${event}\ndata: ${JSON.stringify(data)}\n\n`).join("");
  const body = new ReadableStream<Uint8Array>({
    start(controller) {
      controller.enqueue(encoder.encode(`: ping\n\n${text}`));
      if (!hang) controller.close();
    },
  });
  return new Response(body, { status: 200, headers: { "Content-Type": "text/event-stream" } });
}

/** A verified Customer who agreed to the terms, with one saved photo and quota left. */
export function tryOnRoutes(change: Record<string, (call: Call) => Response | Promise<Response>> = {}) {
  return {
    ...signedInRoutes(VERIFIED),
    "GET /cart": () => json(200, { items: [], subtotal: 0 }),
    "GET /products/linh-lan-dress": () => json(200, linhLan),
    "GET /products/suong-blouse": () => json(200, productBySlug("suong-blouse")),
    "GET /products/mai-pleated-skirt": () => json(200, productBySlug("mai-pleated-skirt")),
    [route("GET", "/tryon/consent")]: () =>
      json(200, { terms_version: "2026-12", accepted: true, accepted_at: "2026-12-01T00:00:00Z" }),
    [route("GET", "/tryon/photos")]: () => json(200, [photo()]),
    [route("GET", "/tryon/quota")]: () => json(200, quota()),
    [route("GET", "/webcam/availability")]: () =>
      json(200, { available: true, has_session_today: true, has_budget: true, session_seconds: 20 }),
    ...change,
  };
}

export { problem };

/** The shop's try-on box around `ui`, with the settings of B5 7-2 unless told otherwise. */
export function withTryOn(
  ui: ReactNode,
  {
    enabled = true,
    settings = {},
    slots = SLOTS,
  }: { enabled?: boolean; settings?: Partial<TryOnSettings>; slots?: CategorySlots } = {},
) {
  return (
    <TryOnProvider
      settings={{ tryOnEnabled: enabled, tryOn: { ...DEFAULT_TRYON_SETTINGS, ...settings } }}
      slots={slots}
    >
      {ui}
    </TryOnProvider>
  );
}
