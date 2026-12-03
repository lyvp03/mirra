// What the checkout keeps in this tab (`sessionStorage`): the lines chosen for checkout, the
// answer of a placed order for the success screen's reload, and a guest's order token per code.
// Storage may be blocked: a read then answers nothing, and the screens say what they can.
import { useSyncExternalStore } from "react";
import { z } from "zod";

import { placedOrderSchema, type PlacedOrder } from "./schemas";

/** The lines chosen on S06, or the one of "Mua ngay" (plan C5 section 5). */
export const CHECKOUT_KEY = "mirra.checkout";
/** `PlacedOrder` by code, for S09. */
export const placedKey = (code: string) => `mirra.order.${code}`;
/** A guest's `order_token` by code, for S09 and S10 (B5 2-3). */
export const tokenKey = (code: string) => `mirra.order_token.${code}`;

const listeners = new Set<() => void>();

function readItem(key: string): string | null {
  try {
    return window.sessionStorage.getItem(key);
  } catch {
    return null;
  }
}

function writeItem(key: string, value: string | null): void {
  try {
    if (value === null) window.sessionStorage.removeItem(key);
    else window.sessionStorage.setItem(key, value);
  } catch {
    // Blocked storage: the screens cope with a missing value.
  }
  listeners.forEach((listener) => listener());
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

/** The raw value under `key`, read after hydration; `null` on the server and when missing. */
export function useSessionItem(key: string): string | null {
  return useSyncExternalStore(
    subscribe,
    () => readItem(key),
    () => null,
  );
}

const selectionSchema = z.object({ variants: z.array(z.string().min(1)).max(50) });

/** The variants chosen for checkout; empty when nothing was chosen in this tab. */
export function parseSelection(raw: string | null): string[] {
  if (raw === null) return [];
  try {
    return selectionSchema.safeParse(JSON.parse(raw)).data?.variants ?? [];
  } catch {
    return [];
  }
}

export const readSelection = (): string[] => parseSelection(readItem(CHECKOUT_KEY));
export const writeSelection = (variants: string[]): void =>
  writeItem(CHECKOUT_KEY, JSON.stringify({ variants }));
export const clearSelection = (): void => writeItem(CHECKOUT_KEY, null);

export function parsePlaced(raw: string | null): PlacedOrder | null {
  if (raw === null) return null;
  try {
    return placedOrderSchema.safeParse(JSON.parse(raw)).data ?? null;
  } catch {
    return null;
  }
}

/** Keeps the answer for S09, and the guest's token beside it (never inside the answer twice). */
export function rememberPlaced(placed: PlacedOrder): void {
  const { order_token, ...rest } = placed;
  writeItem(placedKey(placed.order.code), JSON.stringify({ ...rest, order_token: null }));
  if (order_token) writeItem(tokenKey(placed.order.code), order_token);
}

export const readToken = (code: string): string | null => readItem(tokenKey(code));
export const rememberToken = (code: string, token: string): void =>
  writeItem(tokenKey(code), token);
