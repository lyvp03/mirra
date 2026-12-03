import { useEffect, type RefObject } from "react";

import { useWideScreen } from "./use-wide-screen";

/** The CSS variable on `<html>` that holds the height of a bar fixed to the bottom of a phone. */
export const BOTTOM_BAR = "--bottom-bar";

/**
 * Says how tall a bar fixed to the bottom of a phone screen is (the cart's summary, M-Cart; the
 * checkout's bar of C5), so that what floats above the bottom edge (the chat button) stands
 * clear of it and the bar's amount stays readable. Only below 768 px, where such bars are fixed;
 * the variable goes when the bar does, or while `active` is false.
 */
export function useBottomBar(bar: RefObject<HTMLElement | null>, active = true): void {
  const wide = useWideScreen();
  useEffect(() => {
    const element = bar.current;
    if (!element || !active || wide) return;
    const root = document.documentElement;
    const measure = () => root.style.setProperty(BOTTOM_BAR, `${element.offsetHeight}px`);
    measure();
    const observer = typeof ResizeObserver === "function" ? new ResizeObserver(measure) : null;
    observer?.observe(element);
    return () => {
      observer?.disconnect();
      root.style.removeProperty(BOTTOM_BAR);
    };
  }, [active, bar, wide]);
}
