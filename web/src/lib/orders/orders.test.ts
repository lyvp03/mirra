// WORD-02 (unit part): the idempotency key per body, the refused lines of an answer and what the
// checkout keeps in the tab.
import { afterEach, describe, expect, it } from "vitest";

import { placedOrder } from "@/test/orders";

import { createKeyKeeper, refusedLineIndexes } from "./forms";
import {
  clearSelection,
  parsePlaced,
  parseSelection,
  readSelection,
  readToken,
  rememberPlaced,
  writeSelection,
} from "./storage";

afterEach(() => sessionStorage.clear());

describe("createKeyKeeper", () => {
  it("keeps one key for one body, whatever the number of attempts", () => {
    let issued = 0;
    const keeper = createKeyKeeper(() => `key-${++issued}`);
    const body = { lines: [{ variant_id: "v", quantity: 1 }], expected_total: 100 };

    expect(keeper.for(body)).toBe("key-1");
    expect(keeper.for({ ...body })).toBe("key-1");
    expect(keeper.for({ ...body, expected_total: 200 })).toBe("key-2");
    // Back to the first body: a new attempt, a new key (the first may have been used up).
    expect(keeper.for(body)).toBe("key-3");
  });

  it("mints UUIDs by default", () => {
    expect(createKeyKeeper().for({ a: 1 })).toMatch(/^[0-9a-f-]{36}$/);
  });
});

describe("refusedLineIndexes", () => {
  it("reads `lines.{i}` and ignores other fields", () => {
    expect(
      refusedLineIndexes([
        { field: "lines.2", message: "x" },
        { field: "lines.0.quantity", message: "x" },
        { field: "address.ward_code", message: "x" },
      ]),
    ).toEqual([2, 0]);
  });
});

describe("the tab's storage", () => {
  it("keeps the chosen variants until the order is placed", () => {
    writeSelection(["a", "b"]);
    expect(readSelection()).toEqual(["a", "b"]);
    expect(sessionStorage.getItem("mirra.checkout")).toBe('{"variants":["a","b"]}');

    clearSelection();
    expect(readSelection()).toEqual([]);
  });

  it("reads nothing from a broken value", () => {
    expect(parseSelection("{oops")).toEqual([]);
    expect(parseSelection('{"variants":[1]}')).toEqual([]);
    expect(parsePlaced("[]")).toBeNull();
  });

  it("keeps the answer for S09 and the guest's token apart", () => {
    const placed = placedOrder({ order_token: "secret-token" });

    rememberPlaced(placed);

    const kept = parsePlaced(sessionStorage.getItem("mirra.order.2612030007"));
    expect(kept?.order.code).toBe("2612030007");
    expect(kept?.order_token).toBeNull();
    expect(readToken("2612030007")).toBe("secret-token");
    expect(readToken("other")).toBeNull();
  });
});
