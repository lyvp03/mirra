// @vitest-environment node
// Server rendering reads the catalog for a visitor, never as a user.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { NO_FILTERS } from "./filters";
import { getCategories, getFrameData, getListedProducts } from "./server";

import {
  buildCatalog,
  CATEGORIES,
  queryProducts,
  SETTINGS,
} from "@/test/catalog-data.mjs";

const visitor = vi.hoisted(() => ({ headers: new Headers() }));
vi.mock("next/headers", () => ({ headers: async () => visitor.headers }));

const products = buildCatalog("http://media.test");
const asked: { url: URL; init: RequestInit }[] = [];

const core = vi.fn<typeof fetch>(async (input, init = {}) => {
  const url = new URL(String(input));
  asked.push({ url, init });
  const body = url.pathname.endsWith("/categories")
    ? { items: CATEGORIES }
    : url.pathname.endsWith("/settings/public")
      ? { settings: SETTINGS }
      : queryProducts(products, url.searchParams);
  return new Response(JSON.stringify(body));
});

beforeEach(() => {
  asked.length = 0;
  visitor.headers = new Headers();
  vi.stubGlobal("fetch", core);
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("catalog on the server", () => {
  it("passes the visitor's address on, with no session", async () => {
    visitor.headers = new Headers({
      "x-forwarded-for": "203.0.113.7",
      authorization: "Bearer from-the-browser",
      cookie: "refresh=secret",
    });

    await getCategories();

    expect(asked).toHaveLength(1);
    expect(asked[0].url.pathname).toBe("/api/v1/categories");
    expect(asked[0].init.headers).toEqual({
      Accept: "application/json",
      "X-Forwarded-For": "203.0.113.7",
    });
    expect(asked[0].init.signal).toBeInstanceOf(AbortSignal);
  });

  it("sends no address of its own when there is none", async () => {
    await getCategories();

    expect(asked[0].init.headers).toEqual({ Accept: "application/json" });
  });

  it("reads the pages shown in one request while the API allows it", async () => {
    const list = await getListedProducts({ ...NO_FILTERS, page: 2 });

    expect(asked.map(({ url }) => url.search)).toEqual(["?page=1&page_size=48"]);
    expect(list.items).toHaveLength(products.length);
    expect(list.total).toBe(products.length);
  });

  it("reads a long list in blocks of the same size, and only those that exist", async () => {
    const many = Array.from({ length: 200 }, (_, index) => ({
      ...products[0],
      id: `id-${index}`,
      slug: `item-${index}`,
    }));
    core.mockImplementation(async (input, init = {}) => {
      const url = new URL(String(input));
      asked.push({ url, init });
      return new Response(JSON.stringify(queryProducts(many, url.searchParams)));
    });

    const first = await getListedProducts({ ...NO_FILTERS, page: 5 });
    expect(first.items).toHaveLength(120);
    expect(asked.map(({ url }) => url.search)).toEqual([
      "?page=1&page_size=96",
      "?page=2&page_size=96",
    ]);

    asked.length = 0;
    const all = await getListedProducts({ ...NO_FILTERS, page: 100 });
    expect(all.items.map((item) => item.id)).toEqual(many.map((item) => item.id));
    expect(asked).toHaveLength(3);
  });

  it("reports an unreachable core, and frames the page without it", async () => {
    const logged = vi.spyOn(console, "error").mockImplementation(() => {});
    core.mockImplementation(async () => {
      throw new TypeError("fetch failed");
    });

    await expect(getCategories()).rejects.toMatchObject({ code: "NETWORK_ERROR" });
    await expect(getFrameData()).resolves.toEqual({
      categories: [],
      settings: { freeRules: null, tryOnEnabled: true, paymentTimeoutMinutes: 15 },
    });
    expect(logged).toHaveBeenCalled();
  });
});
