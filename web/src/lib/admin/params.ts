// The search parameters of the admin addresses, read on the server and handed to the screens.
type Param = string | string[] | undefined;

/** A positive whole page number; the first page otherwise. */
export function pageNumber(value: Param): number {
  const number = typeof value === "string" ? Number.parseInt(value, 10) : 1;
  return Number.isInteger(number) && number > 0 ? number : 1;
}

/** A single non-empty text, trimmed and no longer than a search needs. */
export function text(value: Param): string | undefined {
  if (typeof value !== "string") return undefined;
  const trimmed = value.trim().slice(0, 200);
  return trimmed || undefined;
}

/** A date as `<input type="date">` writes it. */
export function isoDate(value: Param): string | undefined {
  return typeof value === "string" && /^\d{4}-\d{2}-\d{2}$/.test(value) ? value : undefined;
}

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

/** Whether `value` is a UUID (an id of either API). Kept out of the "use client" modules, so a
 * server page can call it: a client module's exports are references on the server. */
export function isUuid(value: string): boolean {
  return UUID.test(value);
}
