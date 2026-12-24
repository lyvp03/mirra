// The support code of a conversation (ADR 0046): eight characters of Crockford base32, digits and
// A-Z without I, L, O and U, shown as `XXXX-XXXX`. ai-service makes it and checks it again; the
// web only refuses what can never be a code, before asking.

/** One character of a code. */
const CHARACTER = "[0-9A-HJKMNP-TV-Z]";

/** A code as ai-service answers it. */
export const SUPPORT_CODE = new RegExp(`^${CHARACTER}{4}-${CHARACTER}{4}$`);

const BARE = new RegExp(`^${CHARACTER}{8}$`);

/**
 * What was typed as a code, formatted `XXXX-XXXX`; `null` when it cannot be one. Case, spaces and
 * dashes do not count, as ai-service ignores them too.
 */
export function normaliseSupportCode(typed: string): string | null {
  const bare = typed.trim().toUpperCase().replace(/[\s-]/g, "");
  return BARE.test(bare) ? `${bare.slice(0, 4)}-${bare.slice(4)}` : null;
}
