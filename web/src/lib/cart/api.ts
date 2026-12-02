// The cart routes of core-api (B5 3-2, plan C4 section 2), for a signed-in Customer.
import type { ApiClient } from "@/lib/api/client";

import type { GuestLine } from "./guest";
import { cartSchema, mergeSchema, type Cart, type MergeAnswer } from "./schemas";

const TIMEOUT_MS = 15_000;

export type CartApi = {
  get(): Promise<Cart>;
  /** Sets the quantity of a line, never adds to it (B7 4-6). */
  set(variant: string, quantity: number): Promise<Cart>;
  /** Answers the cart, also when the line was not there. */
  remove(variant: string): Promise<Cart>;
  /** The guest's lines into the account's cart (UC06.3); the key makes a retry safe. */
  merge(lines: GuestLine[], key: string): Promise<MergeAnswer>;
};

/** @param client core-api with the session's access token. */
export function createCartApi(client: ApiClient): CartApi {
  const item = (variant: string) => `/cart/items/${encodeURIComponent(variant)}`;
  const signal = () => AbortSignal.timeout(TIMEOUT_MS);
  return {
    get: () => client.request("/cart", { schema: cartSchema, signal: signal() }),
    set: (variant, quantity) =>
      client.request(item(variant), {
        method: "PUT",
        body: { quantity },
        schema: cartSchema,
        signal: signal(),
      }),
    remove: (variant) =>
      client.request(item(variant), { method: "DELETE", schema: cartSchema, signal: signal() }),
    merge: (lines, key) =>
      client.request("/cart/merge", {
        method: "POST",
        body: {
          lines: lines.map(({ variant_id, quantity }) => ({ variant_id, quantity })),
        },
        headers: { "Idempotency-Key": key },
        schema: mergeSchema,
        signal: signal(),
      }),
  };
}
