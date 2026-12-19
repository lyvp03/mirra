"use client";

// A message the shop shows after another part of the site sent the user there. It lives in the
// tab only: the move is a client navigation, and a reload has nothing left to explain.
import { useSyncExternalStore } from "react";

export type ShopNotice = "staffOnly";

let current: ShopNotice | null = null;
const listeners = new Set<() => void>();

export function setShopNotice(notice: ShopNotice | null) {
  if (notice === current) return;
  current = notice;
  listeners.forEach((listener) => listener());
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => void listeners.delete(listener);
}

export function useShopNotice(): ShopNotice | null {
  return useSyncExternalStore(
    subscribe,
    () => current,
    () => null,
  );
}
