// The cart of a guest, kept in the browser (plan C4 rule 6): lines only, never prices, which are
// read again from the catalog. Shared by the tabs through the storage event. Storage may be
// blocked or hold anything; the cart then lives in memory, per tab.
import { z } from "zod";

import { LINE_MAX, LINES_MAX } from "./schemas";

const KEY = "mirra.cart";

const lineSchema = z.object({
  variant_id: z.string().min(1),
  product_slug: z.string().min(1),
  quantity: z.int().min(1).max(LINE_MAX),
});

const savedSchema = z.object({
  lines: z.array(lineSchema).max(LINES_MAX),
  /**
   * The `Idempotency-Key` of the merge of exactly these lines, kept until it succeeds (plan C4
   * rule 7). Any change to the lines drops it: a new set of lines is a new merge.
   */
  merge_key: z.string().nullable(),
});

export type GuestLine = z.infer<typeof lineSchema>;
export type GuestCart = z.infer<typeof savedSchema>;

export type GuestStorage = {
  read(): GuestCart;
  write(cart: GuestCart): void;
  /** Tells when ANOTHER tab changed the cart. Returns what stops listening. */
  watch(listener: () => void): () => void;
};

export const EMPTY_GUEST_CART: GuestCart = { lines: [], merge_key: null };

export function memoryGuestStorage(initial: GuestCart = EMPTY_GUEST_CART) {
  const listeners = new Set<() => void>();
  const storage = {
    value: initial,
    read: () => storage.value,
    write(cart: GuestCart) {
      storage.value = cart;
    },
    watch(listener: () => void) {
      listeners.add(listener);
      return () => {
        listeners.delete(listener);
      };
    },
    /** Another tab writes the cart. */
    change(cart: GuestCart) {
      storage.value = cart;
      listeners.forEach((listener) => listener());
    },
  };
  return storage;
}

function createBrowserGuestStorage(): GuestStorage {
  let fallback: GuestCart = EMPTY_GUEST_CART; // when the storage refuses
  return {
    read() {
      try {
        const text = window.localStorage.getItem(KEY);
        if (text === null) return EMPTY_GUEST_CART;
        return savedSchema.safeParse(JSON.parse(text)).data ?? EMPTY_GUEST_CART;
      } catch {
        return fallback;
      }
    },
    write(cart) {
      fallback = cart;
      try {
        if (cart.lines.length) window.localStorage.setItem(KEY, JSON.stringify(cart));
        else window.localStorage.removeItem(KEY);
      } catch {
        // Kept in memory for this tab.
      }
    },
    watch(listener) {
      if (typeof window === "undefined") return () => {};
      const onStorage = (event: StorageEvent) => {
        if (event.key === KEY || event.key === null) listener();
      };
      window.addEventListener("storage", onStorage);
      return () => window.removeEventListener("storage", onStorage);
    },
  };
}

export const browserGuestStorage = createBrowserGuestStorage();

/** Not a server code: the browser's cart holds `LINES_MAX` lines already. */
export const CART_FULL = "CART_FULL";
/** Not a server code: a line would pass `LINE_MAX`. */
export const LINE_LIMIT = "LINE_LIMIT";

/** The lines with `quantity` of a variant set; 0 removes it. */
export function setGuestLine(
  cart: GuestCart,
  line: { variant_id: string; product_slug: string },
  quantity: number,
): GuestCart {
  const rest = cart.lines.filter((item) => item.variant_id !== line.variant_id);
  if (quantity <= 0) return { lines: rest, merge_key: null };
  const index = cart.lines.findIndex((item) => item.variant_id === line.variant_id);
  const next = { variant_id: line.variant_id, product_slug: line.product_slug, quantity };
  const lines =
    index < 0
      ? [...cart.lines, next]
      : cart.lines.map((item, at) => (at === index ? next : item));
  return { lines, merge_key: null };
}
