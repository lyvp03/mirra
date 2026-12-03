import { useEffect, useState, type RefObject } from "react";

/** What a press would miss if a floating button lay over it. */
const CONTROL = [
  "a[href]",
  "button",
  "input",
  "select",
  "textarea",
  "summary",
  "label",
  '[role="button"]',
  '[role="link"]',
  '[role="radio"]',
  '[role="checkbox"]',
  '[role="switch"]',
  '[role="tab"]',
].join(",");

/**
 * The share of a control under the button from which it counts as covered. A product card,
 * whose link covers the whole card, loses only a corner and stays easy to press.
 */
const COVERED = 0.1;

/** A field one types in: the button over its edge hides what is typed, however little of it. */
const FIELD = [
  'input:not([type="checkbox"]):not([type="radio"]):not([type="button"]):not([type="submit"])',
  "textarea",
  "select",
].join(",");

type Box = { left: number; top: number; right: number; bottom: number };

const area = (box: Box) =>
  Math.max(0, box.right - box.left) * Math.max(0, box.bottom - box.top);

const overlap = (a: Box, b: Box): Box => ({
  left: Math.max(a.left, b.left),
  top: Math.max(a.top, b.top),
  right: Math.min(a.right, b.right),
  bottom: Math.min(a.bottom, b.bottom),
});

/** Whether a fixed button, where it rests, lies over a control of the page. */
export function coversControl(button: HTMLElement): boolean {
  if (typeof document.elementsFromPoint !== "function") return false;
  // Where it rests: the offsets of a fixed element ignore the transform that moves it away.
  const rest: Box = {
    left: button.offsetLeft,
    top: button.offsetTop,
    right: button.offsetLeft + button.offsetWidth,
    bottom: button.offsetTop + button.offsetHeight,
  };
  const screen: Box = { left: 0, top: 0, right: window.innerWidth, bottom: window.innerHeight };
  const seen = new Set<Element>();
  for (const x of [0.1, 0.5, 0.9]) {
    for (const y of [0.1, 0.5, 0.9]) {
      const stack = document.elementsFromPoint(
        rest.left + (rest.right - rest.left) * x,
        rest.top + (rest.bottom - rest.top) * y,
      );
      const control = stack.find((element) => !button.contains(element))?.closest(CONTROL);
      if (!control || seen.has(control)) continue;
      seen.add(control);
      const box = overlap(control.getBoundingClientRect(), screen);
      const under = area(overlap(box, rest));
      if (area(box) > 0 && under >= (control.matches(FIELD) ? 1 : COVERED * area(box))) return true;
    }
  }
  return false;
}

/**
 * True while the floating button lies over a control of the page, so it can step aside; checked
 * again when the page scrolls, resizes or changes (`watch`). Always false unless `enabled`.
 */
export function useKeepClear(
  button: RefObject<HTMLElement | null>,
  watch: unknown,
  enabled: boolean,
): boolean {
  const [covering, setCovering] = useState(false);
  useEffect(() => {
    const element = button.current;
    if (!element || !enabled) return;
    let frame = 0;
    const check = () => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => setCovering(coversControl(element)));
    };
    check();
    window.addEventListener("scroll", check, { passive: true });
    window.addEventListener("resize", check);
    // Photos that load, a section that opens: the page moves under the button.
    const observer = typeof ResizeObserver === "function" ? new ResizeObserver(check) : null;
    observer?.observe(document.body);
    return () => {
      cancelAnimationFrame(frame);
      window.removeEventListener("scroll", check);
      window.removeEventListener("resize", check);
      observer?.disconnect();
    };
  }, [button, watch, enabled]);
  return enabled && covering;
}
