// The try-on and webcam answers of ai-service (B5 4-1, 5-3, 5-4; plan C10 section 2). They
// mirror `ai_service/schemas/tryon.py` and `schemas/webcam.py`.
import { z } from "zod";

export const consentSchema = z.object({
  /** The version in force (setting `tryon.terms_version`). */
  terms_version: z.string(),
  accepted: z.boolean(),
  accepted_at: z.string().nullish(),
});

export const photoSchema = z.object({
  id: z.string(),
  /** Signed for 15 minutes (B5 1-2). */
  url: z.string(),
  created_at: z.string(),
});
export const photoListSchema = z.array(photoSchema);

export const quotaSchema = z.object({
  image_remaining: z.int(),
  video_remaining: z.int(),
  reset_at: z.string(),
  // ADR 0041: false when the provider makes no videos (photo try-on with OpenAI).
  video_available: z.boolean().default(true),
});

export const jobKindSchema = z.enum(["IMAGE", "SET_IMAGE", "VIDEO", "WEBCAM_SNAPSHOT"]);
export const jobStatusSchema = z.enum(["PENDING", "PROCESSING", "COMPLETED", "FAILED"]);

export const jobItemSchema = z.object({
  variant_id: z.string(),
  product_name: z.string(),
  color: z.string(),
  /** For "Thêm vào giỏ" from the history (ADR 0029 D6); null when core forgot the variant. */
  product_id: z.string().nullish(),
  size: z.string().nullish(),
});

export const jobSchema = z.object({
  id: z.string(),
  kind: jobKindSchema,
  status: jobStatusSchema,
  items: z.array(jobItemSchema),
  photo_id: z.string().nullish(),
  source_job_id: z.string().nullish(),
  /** Signed, once COMPLETED. */
  result_url: z.string().nullish(),
  /** PROVIDER_ERROR, TIMEOUT or INVALID_RESULT. */
  error_code: z.string().nullish(),
  created_at: z.string(),
  completed_at: z.string().nullish(),
});

export const historyPageSchema = z.object({
  items: z.array(jobSchema),
  page: z.int(),
  page_size: z.int(),
  total: z.int(),
});

export const availabilitySchema = z.object({
  available: z.boolean(),
  has_session_today: z.boolean(),
  has_budget: z.boolean(),
  session_seconds: z.int(),
  /**
   * "ikawn", "decart", "selfhost" or "fake": whose client to load early, whether the start is
   * slow, and whether to warm the provider when the box opens (ADR 0040).
   */
  provider: z.string().nullish(),
});

/**
 * What the browser connects with, by the provider ai-service picked: iKawn Mirror's scoped session
 * (ADR 0033), Decart's client token, Mirra's own WearAct stream (ADR 0040), or the fake of the
 * development app (`provider: "fake"`, plan C10 section 6). `image_url` is the garment picture,
 * signed on our media host.
 */
export const providerSessionSchema = z.object({
  provider: z.enum(["ikawn", "decart", "selfhost", "fake"]),
  model: z.string(),
  token: z.string(),
  expires_at: z.string().nullish(),
  image_url: z.string().nullish(),
  prompt: z.string().nullish(),
  /** iKawn only: its complete create-session answer, handed to its SDK unchanged. */
  session: z.record(z.string(), z.unknown()).nullish(),
  /** Self-hosted only: the session's WebSocket (its token in the query) and the frames to send. */
  ws_url: z.string().nullish(),
  fps: z.int().positive().nullish(),
  width: z.int().positive().nullish(),
  height: z.int().positive().nullish(),
});

export const webcamSessionSchema = z.object({
  id: z.string(),
  status: z.string(),
  max_seconds: z.int().positive(),
  used_seconds: z.int().nullish(),
  started_at: z.string(),
  provider_session: providerSessionSchema.nullish(),
});

/** One frame of `GET /tryon/jobs/{id}/stream` (B5 6-1). */
export type JobEvent =
  | { type: "status"; status: z.infer<typeof jobStatusSchema> }
  | { type: "completed"; job: TryOnJob }
  | { type: "failed"; errorCode: string | null };

const statusData = z.object({ status: jobStatusSchema });
const completedData = z.object({ job: jobSchema });
const failedData = z.object({ error_code: z.string().nullish() });

/** The event of a frame; `null` for pings, other events and odd data. */
export function readJobEvent({ event, data }: { event: string; data: string }): JobEvent | null {
  let body: unknown;
  try {
    body = JSON.parse(data);
  } catch {
    return null;
  }
  switch (event) {
    case "job.status": {
      const read = statusData.safeParse(body);
      return read.success ? { type: "status", status: read.data.status } : null;
    }
    case "job.completed": {
      const read = completedData.safeParse(body);
      return read.success ? { type: "completed", job: read.data.job } : null;
    }
    case "job.failed": {
      const read = failedData.safeParse(body);
      return read.success ? { type: "failed", errorCode: read.data.error_code ?? null } : null;
    }
    default:
      return null;
  }
}

/** The event a job read with `GET /tryon/jobs/{id}` stands for. */
export function jobToEvent(job: TryOnJob): JobEvent {
  if (job.status === "COMPLETED") return { type: "completed", job };
  if (job.status === "FAILED") return { type: "failed", errorCode: job.error_code ?? null };
  return { type: "status", status: job.status };
}

export const isFinalJobEvent = (event: JobEvent) => event.type !== "status";

export type Consent = z.infer<typeof consentSchema>;
export type TryOnPhoto = z.infer<typeof photoSchema>;
export type Quota = z.infer<typeof quotaSchema>;
export type JobKind = z.infer<typeof jobKindSchema>;
export type TryOnJob = z.infer<typeof jobSchema>;
export type HistoryPage = z.infer<typeof historyPageSchema>;
export type Availability = z.infer<typeof availabilitySchema>;
export type ProviderSession = z.infer<typeof providerSessionSchema>;
export type WebcamSession = z.infer<typeof webcamSessionSchema>;
