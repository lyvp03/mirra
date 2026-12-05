"use client";

// What a refused try-on call does beyond showing its text (plan C10 rule 4, ADR 0029 D9).
import { createContext, useCallback, useContext } from "react";

import { ApiError } from "@/lib/api";
import { useTryOn } from "@/lib/tryon/context";

/** Shows S20 again, then runs `retry` once the customer agreed. */
export type RequireConsent = (retry: () => void) => void;

export const ConsentContext = createContext<RequireConsent>(() => {});

export const useRequireConsent = () => useContext(ConsentContext);

/** The codes after which the photo try-on locks (ADR 0029 D9). */
export const PAUSING_CODES = new Set(["AI_BUDGET_EXCEEDED", "FEATURE_DISABLED"]);

/**
 * What a refused try-on call does beyond showing its text: S20 for a missing consent (once),
 * the lock for a budget or a missing provider.
 */
export function useRefusal() {
  const requireConsent = useRequireConsent();
  const pause = useTryOn()?.pause;
  return useCallback(
    (error: unknown, retry: (() => void) | null): boolean => {
      if (!(error instanceof ApiError)) return false;
      if (error.code === "CONSENT_REQUIRED" && retry) {
        requireConsent(retry);
        return true;
      }
      if (PAUSING_CODES.has(error.code)) pause?.();
      return false;
    },
    [requireConsent, pause],
  );
}
