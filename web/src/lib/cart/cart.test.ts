// WPAC-01: the browser's cart, how it is priced, and how it joins the account's after a sign-in.
import { describe, expect, it, vi } from "vitest";

import { ApiError } from "@/lib/api/errors";
import { productBySlug } from "@/test/catalog";

import type { CartApi } from "./api";
import { memoryGuestStorage, setGuestLine, type GuestCart } from "./guest";
import { mergeGuestCart } from "./merge";
import { EMPTY_CART } from "./schemas";
import { freeShipping } from "./shipping";
import { guestCartView } from "./view";

const dress = productBySlug("linh-lan-dress");
const blouse = productBySlug("suong-blouse");
const variant = (product: typeof dress, color: string, size: string) => {
  const found = product.variants.find((item) => item.color === color && item.size === size);
  if (!found) throw new Error("no such variant");
  return found.id;
};
const KEM_S = variant(dress, "Kem", "S"); // 2 left
const KEM_M = variant(dress, "Kem", "M"); // plenty
const KEM_L = variant(dress, "Kem", "L"); // sold out
const BLOUSE_S = variant(blouse, "Kem", "S"); // on sale

const line = (variant_id: string, quantity: number, product_slug = "linh-lan-dress") => ({
  variant_id,
  product_slug,
  quantity,
});

describe("setGuestLine", () => {
  it("adds, replaces and removes a line, and forgets a merge key", () => {
    let cart: GuestCart = { lines: [line(KEM_M, 1)], merge_key: "k" };
    cart = setGuestLine(cart, line(KEM_S, 0), 2);
    expect(cart).toEqual({ lines: [line(KEM_M, 1), line(KEM_S, 2)], merge_key: null });
    cart = setGuestLine(cart, line(KEM_M, 0), 3);
    expect(cart.lines).toEqual([line(KEM_M, 3), line(KEM_S, 2)]);
    cart = setGuestLine(cart, line(KEM_M, 0), 0);
    expect(cart.lines).toEqual([line(KEM_S, 2)]);
  });
});

describe("guestCartView", () => {
  const products = new Map([
    ["linh-lan-dress", dress],
    ["suong-blouse", blouse],
    ["gone-dress", null],
  ]);

  it("prices the lines now, with the sale price and the colour's photo", () => {
    const { cart, dropped } = guestCartView(
      [line(KEM_M, 2), line(BLOUSE_S, 1, "suong-blouse")],
      products,
    );

    expect(dropped).toEqual([]);
    expect(cart.subtotal).toBe(2 * 995_000 + 445_000);
    expect(cart.items[0]).toMatchObject({
      product_name: "Linh Lan Dress",
      color: "Kem",
      size: "M",
      unit_price: 995_000,
      in_stock: true,
      available: null,
      purchasable: true,
      thumbnail_url: "http://media.test/linh-lan-dress/0-0.svg",
    });
    expect(cart.items[1]).toMatchObject({ unit_price: 445_000, original_price: 645_000 });
  });

  it("says how many are left when the stock is below the quantity", () => {
    const { cart } = guestCartView([line(KEM_S, 3), line(KEM_S, 2), line(KEM_L, 1)], products);

    expect(cart.items.map(({ in_stock, available }) => ({ in_stock, available }))).toEqual([
      { in_stock: false, available: 2 },
      { in_stock: true, available: null },
      { in_stock: false, available: 0 },
    ]);
  });

  it("drops the lines whose product or variant is gone", () => {
    const { cart, dropped } = guestCartView(
      [line("unknown", 1), line(KEM_M, 1, "gone-dress"), line(KEM_M, 1)],
      products,
    );

    expect(cart.items).toHaveLength(1);
    expect(dropped).toEqual([line("unknown", 1), line(KEM_M, 1, "gone-dress")]);
  });
});

describe("freeShipping", () => {
  const near = { minSubtotal: 499_000, maxKm: 30 };
  const anywhere = { minSubtotal: 799_000, maxKm: null };

  it("shows the progress towards the rule at any distance and names the nearer one", () => {
    expect(freeShipping(200_000, [anywhere, near])).toEqual({
      kind: "toAnywhere",
      missing: 599_000,
      percent: 25,
      within: null,
    });
    expect(freeShipping(500_000, [near, anywhere])).toMatchObject({
      kind: "toAnywhere",
      missing: 299_000,
      within: 30,
    });
    expect(freeShipping(799_000, [near, anywhere])).toEqual({
      kind: "anywhereReached",
      amount: 799_000,
      percent: 100,
    });
  });

  it("works towards a rule with a distance when it is the only one", () => {
    expect(freeShipping(0, [near])).toMatchObject({ kind: "toWithin", km: 30, percent: 0 });
    expect(freeShipping(499_000, [near])).toMatchObject({ kind: "withinReached", km: 30 });
  });

  it("says nothing when the rules are unknown or nothing ships free", () => {
    expect(freeShipping(100, null)).toBeNull();
    expect(freeShipping(100, [])).toBeNull();
  });
});

describe("mergeGuestCart", () => {
  const merged = { ...EMPTY_CART, skipped: [] };
  const fakeApi = (merge: CartApi["merge"]): CartApi => ({
    get: vi.fn(),
    set: vi.fn(),
    remove: vi.fn(),
    merge: vi.fn(merge),
  });
  const noLock = <T,>(task: () => Promise<T>) => task();

  it("sends the lines once with a key, then empties the browser's cart", async () => {
    const storage = memoryGuestStorage({ lines: [line(KEM_M, 2)], merge_key: null });
    const api = fakeApi(async () => merged);

    await expect(
      mergeGuestCart(api, storage, { lock: noLock, newKey: () => "key-1" }),
    ).resolves.toBe(merged);

    expect(api.merge).toHaveBeenCalledWith([line(KEM_M, 2)], "key-1");
    expect(storage.value).toEqual({ lines: [], merge_key: null });
  });

  it("keeps the lines and the key after a failure, and sends the same key again", async () => {
    const storage = memoryGuestStorage({ lines: [line(KEM_M, 2)], merge_key: null });
    const keys = ["key-1", "key-2"];
    const failing = fakeApi(async () => {
      throw new ApiError("NETWORK_ERROR", 0);
    });
    const options = { lock: noLock, newKey: () => keys.shift() ?? "" };

    await expect(mergeGuestCart(failing, storage, options)).rejects.toMatchObject({
      code: "NETWORK_ERROR",
    });
    expect(storage.value).toEqual({ lines: [line(KEM_M, 2)], merge_key: "key-1" });

    const working = fakeApi(async () => merged);
    await mergeGuestCart(working, storage, options);
    expect(working.merge).toHaveBeenCalledWith([line(KEM_M, 2)], "key-1");
  });

  it("asks nothing when there is nothing to merge, as in a tab that came second", async () => {
    const storage = memoryGuestStorage();
    const api = fakeApi(async () => merged);

    await expect(mergeGuestCart(api, storage, { lock: noLock })).resolves.toBeNull();
    expect(api.merge).not.toHaveBeenCalled();
  });

  it("runs in one tab at a time", async () => {
    const storage = memoryGuestStorage({ lines: [line(KEM_M, 1)], merge_key: null });
    let queue = Promise.resolve();
    const lock = <T,>(task: () => Promise<T>) => {
      const run = queue.then(task);
      queue = run.then(
        () => undefined,
        () => undefined,
      );
      return run;
    };
    const api = fakeApi(async () => merged);

    const answers = await Promise.all([
      mergeGuestCart(api, storage, { lock }),
      mergeGuestCart(api, storage, { lock }),
    ]);

    expect(api.merge).toHaveBeenCalledTimes(1);
    expect(answers).toEqual([merged, null]);
  });

  it("keeps a line a guest tab added while the merge was on its way", async () => {
    const storage = memoryGuestStorage({ lines: [line(KEM_M, 1)], merge_key: null });
    const api = fakeApi(async () => {
      storage.value = { lines: [line(KEM_M, 1), line(KEM_S, 1)], merge_key: null };
      return merged;
    });

    await mergeGuestCart(api, storage, { lock: noLock });

    expect(storage.value.lines).toEqual([line(KEM_S, 1)]);
  });
});
