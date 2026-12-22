// The texts of the try-on terms (S20, UC12.1; plan C10 section 4, ADR 0029 D1). They live in
// the messages under `tryon.terms.<version>`; a version the web has no text for cannot be
// accepted, so a customer never agrees to words she was not shown.
import type { TryOnSettings } from "@/lib/catalog/settings";

/** The points of each version, in the order they are shown. */
export const TERMS: Readonly<Record<string, readonly string[]>> = {
  "2026-11": ["purpose", "retention", "ownPhoto"],
  "2026-12": [
    "purpose",
    "moderation",
    "photos",
    "webcam",
    "retention",
    "limits",
    "delete",
    "request",
    "ownPhoto",
  ],
  // As 2026-12, the webcam point naming Modal: in force while the webcam runs on Mirra's own
  // GPU service (ADR 0040, REALTIME_PROVIDER=selfhost); the owner moves tryon.terms_version.
  "2026-12-modal": [
    "purpose",
    "moderation",
    "photos",
    "webcam",
    "retention",
    "limits",
    "delete",
    "request",
    "ownPhoto",
  ],
  // As 2026-12-modal, photos made by OpenAI and no videos: in force with TRYON_PROVIDER=openai
  // (ADR 0041); the owner moves tryon.terms_version.
  "2026-12-openai": [
    "purpose",
    "moderation",
    "photos",
    "webcam",
    "retention",
    "limits",
    "delete",
    "request",
    "ownPhoto",
  ],
};

export function hasTerms(version: string | null | undefined): version is string {
  return typeof version === "string" && Object.hasOwn(TERMS, version);
}

/** The numbers a text quotes (D12: the retention days are interpolated). */
export function termsValues(settings: TryOnSettings) {
  return {
    days: settings.retentionDays,
    images: settings.dailyImageQuota,
    videos: settings.dailyVideoQuota,
    sessions: settings.webcamDailySessions,
    seconds: settings.webcamSessionSeconds,
  };
}
