// WF-02: both languages say the same things, and every error code of both APIs has a text.
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

import en from "../../messages/en.json";
import vi from "../../messages/vi.json";
import { toLocale } from "./config";

function keys(value: object, prefix = ""): string[] {
  return Object.entries(value).flatMap(([key, inner]) =>
    typeof inner === "object" ? keys(inner, `${prefix}${key}.`) : [`${prefix}${key}`],
  );
}

describe("messages", () => {
  it("have the same keys in both languages", () => {
    expect(keys(en).sort()).toEqual(keys(vi).sort());
  });

  it.each(["core_api/src/core_api", "ai_service/src/ai_service"])(
    "cover every error code of %s",
    (service) => {
      const catalog = readFileSync(resolve("..", service, "core/errors.py"), "utf-8");
      const codes = [...catalog.matchAll(/^\s+"([A-Z_]+)": \(\d{3},/gm)].map((m) => m[1]);

      expect(codes.length).toBeGreaterThan(20);
      expect(codes.filter((code) => !(code in vi.errors))).toEqual([]);
    },
  );

  it("fall back to Vietnamese for an unknown language", () => {
    expect([toLocale("en"), toLocale("fr"), toLocale(undefined)]).toEqual(["en", "vi", "vi"]);
  });
});
