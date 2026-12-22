// The design tokens of `globals.css` (Tailwind 4 `@theme`).
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

const css = readFileSync(resolve("src/app/globals.css"), "utf-8");
const names = (prefix: string) =>
  new Set([...css.matchAll(new RegExp(`--${prefix}-([a-z0-9-]+?)(?:--[a-z-]+)?:`, "g"))].map((m) => m[1]));

describe("theme tokens", () => {
  it("never give a colour the name of a text size, which would turn `text-<name>` into a colour", () => {
    // `--color-hero` next to `--text-hero` made the hero's title pink on pink (ADR 0044).
    const sizes = names("text");
    const clashes = [...names("color")].filter((name) => sizes.has(name));

    expect(sizes.size).toBeGreaterThan(0);
    expect(clashes).toEqual([]);
  });
});
