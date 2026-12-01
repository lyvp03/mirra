import { z } from "zod";

/** The problem+json body both APIs answer errors with (B5 1-4). */
export const problemSchema = z.looseObject({
  code: z.string(),
  status: z.number(),
  detail: z.string().optional(),
  errors: z.array(z.object({ field: z.string(), message: z.string() })).optional(),
});

export type FieldError = { field: string; message: string };

export class ApiError extends Error {
  constructor(
    readonly code: string,
    readonly status: number,
    readonly fieldErrors: FieldError[] = [],
    /** Extra members of the problem, e.g. `reset_at`. */
    readonly problem: Record<string, unknown> = {},
  ) {
    super(code);
    this.name = "ApiError";
  }
}

/** Not a server code: the request never got an answer. */
export const NETWORK_ERROR = "NETWORK_ERROR";

// Generic over the key type: next-intl's translator only accepts the keys of its messages.
type Translate<Key extends string> = ((key: Key) => string) & { has: (key: Key) => boolean };

/** The text for a person, by code; `detail` is for developers only. */
export function errorMessage<Key extends string>(t: Translate<Key>, error: unknown): string {
  const code = (error instanceof ApiError ? error.code : "INTERNAL_ERROR") as Key;
  return t.has(code) ? t(code) : t("INTERNAL_ERROR" as Key);
}
