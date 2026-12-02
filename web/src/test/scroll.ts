// jsdom has no layout, so no `scrollIntoView`: this stands in for it and says what was scrolled to.
import { afterEach, beforeEach } from "vitest";

/** Call at the top of a test file; the result lists the elements scrolled to, in order. */
export function watchScrolling(): () => Element[] {
  let seen: Element[] = [];
  const original = Element.prototype.scrollIntoView;
  beforeEach(() => {
    seen = [];
    Element.prototype.scrollIntoView = function scrollIntoView(this: Element) {
      seen.push(this);
    };
  });
  afterEach(() => {
    Element.prototype.scrollIntoView = original;
  });
  return () => seen;
}
