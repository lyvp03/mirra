// The rules the product editor checks before asking core (plan C8 D7, D9, D10, D15).
import { describe, expect, it } from "vitest";

import { check } from "@/lib/auth/forms";

import {
  defaultWeight,
  IMAGE_BYTES_MAX,
  imageGroups,
  imageProblems,
  priceSchema,
  promotionFormSchema,
  utcToVietnamInput,
  variantSchema,
  vietnamInputToUtc,
} from "./catalog-forms";

const png = (size = 1000) => ({ type: "image/png", size });

describe("the photo checks (D9)", () => {
  it("takes 4:5 within 1 % from 480×600 up, at most 5 MB, JPEG/PNG/WebP", () => {
    expect(imageProblems(png(), { width: 720, height: 900 })).toEqual([]);
    expect(imageProblems({ type: "image/webp", size: IMAGE_BYTES_MAX }, { width: 480, height: 600 })).toEqual([]);
    expect(imageProblems(png(), { width: 727, height: 900 })).toEqual([]); // 0.81: inside 1 %
    expect(imageProblems(png(), { width: 720, height: 960 })).toEqual(["ratio"]);
    expect(imageProblems(png(), { width: 400, height: 500 })).toEqual(["small"]);
    expect(imageProblems(png(IMAGE_BYTES_MAX + 1), { width: 720, height: 900 })).toEqual(["size"]);
    expect(imageProblems({ type: "image/gif", size: 10 }, { width: 720, height: 900 })).toEqual(["type"]);
    expect(imageProblems(png(), null)).toEqual(["unreadable"]);
  });
});

describe("Vietnam time (D15)", () => {
  it("turns a datetime-local value in UTC+7 into UTC and back", () => {
    expect(vietnamInputToUtc("2026-12-10T09:00")).toBe("2026-12-10T02:00:00.000Z");
    expect(vietnamInputToUtc("2026-12-01T03:00")).toBe("2026-11-30T20:00:00.000Z");
    expect(utcToVietnamInput("2026-12-10T17:00:00Z")).toBe("2026-12-11T00:00");
    expect(() => vietnamInputToUtc("10/12/2026")).toThrow(RangeError);
  });
});

describe("the forms", () => {
  it("reads a price with or without dots, within 1–100,000,000", () => {
    expect(check(priceSchema, { price: "690.000" }).data).toEqual({ price: 690_000 });
    for (const written of ["12.5", "12,50", "649.00", "6.49.000", "1 2"]) {
      expect(check(priceSchema, { price: written }).errors, written).toEqual({ price: "priceInvalid" });
    }
    expect(check(priceSchema, { price: "12.500.000" }).data).toEqual({ price: 12_500_000 });
    expect(check(priceSchema, { price: "0" }).errors).toEqual({ price: "priceInvalid" });
    expect(check(priceSchema, { price: "100000001" }).errors).toEqual({ price: "priceInvalid" });
  });

  it("generates the SKU of several sizes, and takes a typed one for a single size (D7)", () => {
    const base = { color: "Kem", color_hex: "#f3e9d2", sku: "", weight_gram: "350", stock: "0" };
    expect(check(variantSchema(), { ...base, sizes: ["S", "M"] }).data?.sizes).toEqual(["S", "M"]);
    expect(check(variantSchema(), { ...base, sizes: ["S", "M"], sku: "MR-1" }).errors).toEqual({ sku: "skuOneSize" });
    expect(check(variantSchema(), { ...base, sizes: ["S"], sku: "mr-kem-s" }).data?.sku).toBe("MR-KEM-S");
    expect(check(variantSchema(), { ...base, sizes: ["S"], sku: "a b" }).errors).toEqual({ sku: "skuInvalid" });
    expect(check(variantSchema(), { ...base, sizes: [] }).errors).toEqual({ sizes: "sizesRequired" });
    expect(check(variantSchema(), { ...base, sizes: ["S"], weight_gram: "0" }).errors).toEqual({
      weight_gram: "weightInvalid",
    });
  });

  it("wants a sale price under the price and an end after the start (D15)", () => {
    const schema = promotionFormSchema(690_000);
    expect(
      check(schema, { sale_price: "590000", starts_at: "2026-12-01T00:00", ends_at: "2026-12-02T00:00" }).data,
    ).toEqual({ sale_price: 590_000, starts_at: "2026-12-01T00:00", ends_at: "2026-12-02T00:00" });
    expect(
      check(schema, { sale_price: "690000", starts_at: "2026-12-02T00:00", ends_at: "2026-12-02T00:00" }).errors,
    ).toEqual({ sale_price: "salePriceNotLower", ends_at: "endBeforeStart" });
  });

  it("starts the weight from the category (ADR 0003 item 10)", () => {
    expect(defaultWeight("ao-khoac")).toBe(600);
    expect(defaultWeight("giay-dep")).toBe(700);
    expect(defaultWeight("khong-co")).toBeUndefined();
  });
});

describe("the photo groups", () => {
  it("puts the variant colours first, then colours only photos name, then every colour", () => {
    const image = (id: string, color: string | null, position: number) => ({
      id,
      url: `${id}.webp`,
      color,
      kind: "MODEL" as const,
      position,
      is_tryon_reference: false,
    });
    const groups = imageGroups({
      colours: [
        { color: "Kem", color_hex: "#f3e9d2", has_reference: true },
        { color: "Đen", color_hex: "#000000", has_reference: false },
      ],
      images: [image("b", "Kem", 1), image("a", "Kem", 0), image("c", null, 0), image("d", "Hồng", 0)],
    });
    expect(groups.map((group) => [group.color, group.missingReference, group.images.map((i) => i.id)])).toEqual([
      ["Kem", false, ["a", "b"]],
      ["Đen", true, []],
      ["Hồng", false, ["d"]],
      [null, false, ["c"]],
    ]);
  });
});
