// The favicon of the app router: `app/icon.svg` becomes the page's <link rel="icon">.
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

describe("icon", () => {
  it("is a small, self-contained square drawing in the brand colours", () => {
    const svg = readFileSync(resolve("src/app/icon.svg"), "utf-8");
    const root = new DOMParser().parseFromString(svg, "image/svg+xml").documentElement;

    expect(root.nodeName).toBe("svg");
    expect(root.getAttribute("viewBox")).toBe("0 0 32 32");
    // The lilac of Mirra AI and the wine of the logo (B8).
    expect(svg).toContain("#d7a5da");
    expect(svg).toContain("#840725");
    expect(svg).not.toMatch(/<script|href=|url\(/);
    expect(svg.length).toBeLessThan(2000);
  });
});
