// WCAT-02: the filters go into the address and come back from it.
import { describe, expect, it } from "vitest";

import { CATEGORIES as categories } from "@/test/catalog";

import {
  apiQuery,
  listHref,
  NO_FILTERS,
  parseFilters,
  type CatalogFilters,
} from "./filters";
import { categoryMenu, isMenuPage, listSubject } from "./menu";
import { announcedRule, readSettings, UNKNOWN_SETTINGS } from "./settings";

const TOPS = ["ao-so-mi-ao-kieu", "ao-thun-croptop", "ao-len-cardigan"];

const EVERYTHING: CatalogFilters = {
  q: "đầm lụa",
  categories: ["dam-vay-lien", "chan-vay"],
  color: "Xanh navy",
  size: "S",
  priceMin: 200_000,
  priceMax: 1_200_000,
  inStock: true,
  onSale: true,
  tryOn: true,
  sort: "-price",
  page: 3,
};

const fromAddress = (href: string) =>
  parseFilters(Object.fromEntries(new URL(href, "http://shop.test").searchParams));

describe("the list address", () => {
  it("keeps every filter, the order and the pages shown", () => {
    expect(fromAddress(listHref(EVERYTHING))).toEqual(EVERYTHING);
  });

  it("writes no defaults", () => {
    expect(listHref()).toBe("/products");
    expect(listHref(NO_FILTERS)).toBe("/products");
    expect(listHref({ categories: TOPS })).toBe(`/products?category=${TOPS.join(",")}`);
  });

  it("leaves out what the API would refuse", () => {
    const filters = parseFilters({
      category: "quan,  ../etc, QUAN,quan",
      price_min: "-5",
      price_max: "abc",
      sort: "rating",
      page: "0",
      in_stock: "yes",
      q: "x".repeat(300),
      color: "   ",
    });

    expect(filters).toEqual({ ...NO_FILTERS, categories: ["quan"], q: "x".repeat(100) });
  });

  it("keeps within the lengths the API reads", () => {
    const filters = parseFilters({
      q: "a\u0000b",
      size: "S".repeat(30),
      color: "K".repeat(80),
      category: Array.from({ length: 40 }, (_, index) => `${"x".repeat(30)}-${index}`).join(","),
    });

    expect(filters.q).toBe("ab");
    expect(filters.size).toHaveLength(10);
    expect(filters.color).toHaveLength(50);
    expect(filters.categories.length).toBeGreaterThan(10);
    expect(filters.categories.join(",").length).toBeLessThanOrEqual(500);
  });

  it("drops an upper price below the lower one, and reads the first of repeats", () => {
    expect(parseFilters({ price_min: "500000", price_max: "100000" })).toMatchObject({
      priceMin: 500_000,
      priceMax: null,
    });
    expect(parseFilters({ size: ["M", "L"], page: "9999999" })).toMatchObject({
      size: "M",
      page: 1,
    });
    expect(parseFilters({ page: "5000" }).page).toBe(100);
  });

  it("asks the API with its own parameter names", () => {
    const query = new URLSearchParams(apiQuery(EVERYTHING, 2, 96));

    expect(Object.fromEntries(query)).toEqual({
      q: "đầm lụa",
      category: "dam-vay-lien,chan-vay",
      color: "Xanh navy",
      size: "S",
      price_min: "200000",
      price_max: "1200000",
      in_stock: "true",
      on_sale: "true",
      try_on: "true",
      sort: "-price",
      page: "2",
      page_size: "96",
    });
  });
});

describe("the category menu", () => {
  it("puts the tops under one entry, where the first of them was", () => {
    const menu = categoryMenu(categories);

    expect(menu[0]).toMatchObject({ kind: "tops", slugs: TOPS });
    expect(menu).toHaveLength(categories.length - 2);
    expect(menu.slice(1).every((entry) => entry.kind === "category")).toBe(true);
  });

  it.each([
    [{ q: "lụa" }, { kind: "search", q: "lụa" }],
    [{ categories: ["quan"] }, { kind: "category", name: "Quần" }],
    [{ categories: [...TOPS].reverse() }, { kind: "tops" }],
    [{ onSale: true }, { kind: "sale" }],
    [{ categories: ["quan", "chan-vay"] }, { kind: "all" }],
    [{ categories: ["no-such"] }, { kind: "all" }],
    [{}, { kind: "all" }],
  ])("names the list of %o", (filters, subject) => {
    expect(listSubject({ ...NO_FILTERS, ...filters }, categories)).toEqual(subject);
  });

  it("treats one category, or all the tops, as a page of the menu", () => {
    const of = (slugs: string[]) =>
      isMenuPage({ ...NO_FILTERS, categories: slugs }, categories);

    expect([of(["quan"]), of(TOPS), of(TOPS.slice(0, 2)), of([])]).toEqual([
      true,
      true,
      false,
      false,
    ]);
  });
});

describe("public settings", () => {
  it("announces the rule that is reached first", () => {
    const settings = readSettings({
      "shipping.free_rules": [
        { min_subtotal: 900_000, max_km: null },
        { min_subtotal: 300_000, max_km: 10 },
      ],
    });

    expect(announcedRule(settings)).toEqual({ minSubtotal: 300_000, maxKm: 10 });
    expect(settings.tryOnEnabled).toBe(true);
  });

  it("falls back to the default rule only when the rules are unknown", () => {
    expect(announcedRule(UNKNOWN_SETTINGS)).toEqual({ minSubtotal: 499_000, maxKm: 30 });
    expect(announcedRule(readSettings({ "shipping.free_rules": "soon" }))).not.toBeNull();
    expect(announcedRule(readSettings({ "shipping.free_rules": [] }))).toBeNull();
    expect(readSettings({ "tryon.enabled": false }).tryOnEnabled).toBe(false);
    expect(readSettings({}).paymentTimeoutMinutes).toBe(15);
    expect(readSettings({ "order.payment_timeout_minutes": 20 }).paymentTimeoutMinutes).toBe(20);
    expect(readSettings({ "order.payment_timeout_minutes": "20" }).paymentTimeoutMinutes).toBe(15);
  });
});
