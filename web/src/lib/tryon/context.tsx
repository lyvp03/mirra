"use client";

// The try-on box as one dialog over whatever page asked for it (plan C10 rule 1): the product
// page, the chat cards and S23 call `useTryOn().open(...)`. Closing it never cancels a job.
import {
  createContext,
  lazy,
  Suspense,
  useCallback,
  useContext,
  useMemo,
  useState,
  type ReactNode,
} from "react";

import { useSession } from "@/lib/auth/context";
import type { Category } from "@/lib/catalog/schemas";
import {
  DEFAULT_TRYON_SETTINGS,
  type ShopSettings,
  type TryOnSettings,
} from "@/lib/catalog/settings";

/** One garment: a product, and the colour (or the very variant) to open on. */
export type TryOnItem = { slug: string; color?: string | null; variantId?: string | null };

/** The part of the body each category dresses, by category slug (core's `categories.slot`). */
export type CategorySlots = Record<string, Category["slot"]>;

export type TryOnMode = "photo" | "webcam";

export type TryOnRequest = {
  /** One product, or a set of two (UC32). */
  items: TryOnItem[];
  mode: TryOnMode;
};

type TryOnContextValue = {
  /** `tryon.enabled` (B5 7-2). */
  enabled: boolean;
  settings: TryOnSettings;
  /** Empty when the shop could not read its categories: nothing is then known about a garment. */
  slots: CategorySlots;
  open(request: TryOnRequest): void;
  /**
   * The photo try-on stopped after `AI_BUDGET_EXCEEDED` or `FEATURE_DISABLED` (ADR 0029 D9):
   * the buttons lock until the page is loaded again.
   */
  paused: boolean;
  pause(): void;
};

const TryOnContext = createContext<TryOnContextValue | null>(null);

// The box and the webcam code load when first opened, not with every shop page.
const TryOnDialog = lazy(() =>
  import("@/components/tryon/tryon-dialog").then((module) => ({ default: module.TryOnDialog })),
);

const NO_SLOTS: CategorySlots = {};

export function TryOnProvider({
  settings,
  slots = NO_SLOTS,
  children,
}: {
  settings?: Pick<ShopSettings, "tryOnEnabled" | "tryOn">;
  slots?: CategorySlots;
  children: ReactNode;
}) {
  const [request, setRequest] = useState<TryOnRequest | null>(null);
  const [paused, setPaused] = useState(false);
  const enabled = settings?.tryOnEnabled ?? true;
  const tryOn = settings?.tryOn ?? DEFAULT_TRYON_SETTINGS;
  const open = useCallback((next: TryOnRequest) => {
    if (next.items.length) setRequest({ ...next, items: next.items.slice(0, 2) });
  }, []);
  const pause = useCallback(() => setPaused(true), []);
  const value = useMemo(
    () => ({ enabled, settings: tryOn, slots, open, paused, pause }),
    [enabled, tryOn, slots, open, paused, pause],
  );
  return (
    <TryOnContext value={value}>
      {children}
      {request ? (
        <Suspense fallback={null}>
          <TryOnDialog
            // Another request starts the box afresh.
            key={JSON.stringify(request)}
            request={request}
            onClose={() => setRequest(null)}
            onMode={(mode) => setRequest({ ...request, mode })}
          />
        </Suspense>
      ) : null}
    </TryOnContext>
  );
}

/** The box, or `null` outside the shop (no provider): then nothing offers a try-on. */
export function useTryOn(): TryOnContextValue | null {
  return useContext(TryOnContext);
}

/**
 * What a try-on button is for this viewer (plan C10 rule 3, B9 UC12 R1–R5):
 * - `hidden`: try-on is off, the session is not known yet, or Staff and Admin;
 * - `guest`: a link to the sign-in screen (R1);
 * - `unverified`: locked with the reason (R2);
 * - `paused`: locked, "Thử đồ tạm ngưng" (R4, D9);
 * - `ready`: the quota (R3) is checked by the entry and the box.
 */
export type TryOnAccess = "hidden" | "guest" | "unverified" | "paused" | "ready";

export function useTryOnAccess(productEnabled = true): TryOnAccess {
  const tryOn = useTryOn();
  const { status, user } = useSession();
  if (!tryOn?.enabled || !productEnabled || status === "restoring") return "hidden";
  if (!user) return "guest";
  if (user.role !== "CUSTOMER") return "hidden";
  if (!user.email_verified) return "unverified";
  if (tryOn.paused) return "paused";
  return "ready";
}
