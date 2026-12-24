// SC-06/SC-07 (logic; ADR 0046): the support code checked before asking, the answers of both
// routes checked against the contract, the contact channels the chat lists, the e-mail with the
// code, and the chat calls for a guest and for a signed-in Customer.
import { describe, expect, it, vi } from "vitest";

import { createApiClient } from "@/lib/api/client";
import { readSettings } from "@/lib/catalog/settings";
import { createChatApi, createUserChatApi } from "@/lib/chat/api";

import { contactChannels, supportMailto } from "./channels";
import { normaliseSupportCode } from "./code";
import { cardNames, noFacts, supportCodeSchema, supportLookupSchema } from "./schemas";

const lookup = (change: Record<string, unknown> = {}) => ({
  code: "ABCD-2345",
  conversation: {
    actor_role: "CUSTOMER",
    user_id: "5f0c1f0e-0000-4000-8000-000000000001",
    created_at: "2026-12-24T02:00:00Z",
    last_message_at: "2026-12-24T02:05:00Z",
    message_count: 2,
  },
  facts: { products: [], outfits: [], cart_actions: [], order_codes: [] },
  messages: [],
  ...change,
});

describe("the support code (ADR 0046)", () => {
  it("ignores case, spaces and dashes, and refuses what cannot be a code", () => {
    expect(normaliseSupportCode("ABCD-2345")).toBe("ABCD-2345");
    expect(normaliseSupportCode(" abcd2345 ")).toBe("ABCD-2345");
    expect(normaliseSupportCode("ab cd-23 45")).toBe("ABCD-2345");
    expect(normaliseSupportCode("abcd--2345")).toBe("ABCD-2345");
    // I, L, O and U are not in Crockford's alphabet.
    for (const letter of ["I", "L", "O", "U", "i", "o"]) {
      expect(normaliseSupportCode(`ABC${letter}-2345`)).toBeNull();
    }
    expect(normaliseSupportCode("")).toBeNull();
    expect(normaliseSupportCode("ABCD-234")).toBeNull();
    expect(normaliseSupportCode("ABCD-23456")).toBeNull();
    expect(normaliseSupportCode("ABCD_2345")).toBeNull();
    expect(normaliseSupportCode("ABCD/2345")).toBeNull();
  });

  it("accepts only a formatted code from ai-service", () => {
    expect(supportCodeSchema.parse({ code: "ZZ09-AB7K" })).toEqual({ code: "ZZ09-AB7K" });
    for (const code of ["abcd-2345", "ABCD2345", "ABCO-2345", "ABCD-2345 ", ""]) {
      expect(supportCodeSchema.safeParse({ code }).success).toBe(false);
    }
    expect(supportCodeSchema.safeParse({}).success).toBe(false);
  });

  it("rejects a lookup that does not fit the contract", () => {
    expect(supportLookupSchema.safeParse(lookup()).success).toBe(true);
    const wrong = [
      lookup({ code: "abcd-2345" }),
      lookup({ conversation: { ...lookup().conversation, actor_role: "STAFF" } }),
      lookup({ conversation: { ...lookup().conversation, message_count: -1 } }),
      lookup({ facts: { ...lookup().facts, order_codes: ["26110300011"] } }),
      lookup({
        facts: {
          ...lookup().facts,
          cart_actions: [{ slug: "a", name: null, color: "Kem", size: "M", quantity: 1, status: "DONE" }],
        },
      }),
      lookup({ facts: undefined }),
      lookup({ messages: [{ id: "m", role: "SYSTEM", content: "", cards: null, created_at: "x" }] }),
    ];
    for (const body of wrong) expect(supportLookupSchema.safeParse(body).success).toBe(false);
  });

  it("lists the names a message's cards showed, and knows when there are no facts", () => {
    expect(
      cardNames([
        { type: "products", items: [{ name: "Lily Mini Dress" }, { name: "May Silk Dress" }] },
        { type: "outfit", sets: [{ items: [{ name: "Suong Blouse" }, { name: "Mai Pleated Skirt" }] }] },
        { type: "orders", items: [{ code: "2611030001" }] },
        { type: "products", items: [] },
      ]),
    ).toEqual([["Lily Mini Dress", "May Silk Dress"], ["Suong Blouse", "Mai Pleated Skirt"]]);
    expect(cardNames(null)).toEqual([]);
    expect(noFacts(supportLookupSchema.parse(lookup()).facts)).toBe(true);
    expect(
      noFacts(supportLookupSchema.parse(lookup({ facts: { ...lookup().facts, order_codes: ["2611030001"] } })).facts),
    ).toBe(false);
  });
});

describe("the shop's contact channels (ADR 0046)", () => {
  it("reads them from the public settings; a missing or odd one is not set", () => {
    expect(readSettings({}).support).toEqual({ phone: "", zalo: "", email: "", hours: "" });
    expect(
      readSettings({
        "support.phone": " 0912 345 678 ",
        "support.zalo": 912345678,
        "support.email": "cskh@mirra.vn",
        "support.hours": null,
      }).support,
    ).toEqual({ phone: "0912 345 678", zalo: "", email: "cskh@mirra.vn", hours: "" });
  });

  it("lists only the channels that are set, each with its link", () => {
    expect(contactChannels({ phone: "", zalo: "", email: "", hours: "" })).toEqual([]);
    expect(
      contactChannels({
        phone: "+84 912.345.678",
        zalo: "0912 345 678",
        email: "cskh@mirra.vn",
        hours: "8:00–21:00 hằng ngày",
      }),
    ).toEqual([
      { kind: "phone", text: "+84 912.345.678", href: "tel:+84912345678" },
      { kind: "zalo", text: "0912 345 678", href: "https://zalo.me/0912345678" },
      { kind: "email", text: "cskh@mirra.vn", href: "mailto:cskh@mirra.vn" },
      { kind: "hours", text: "8:00–21:00 hằng ngày", href: null },
    ]);
    expect(contactChannels({ phone: "", zalo: "https://zalo.me/mirra", email: "", hours: "" })).toEqual([
      { kind: "zalo", text: "https://zalo.me/mirra", href: "https://zalo.me/mirra" },
    ]);
  });

  it("never makes a link of a value that does not fit one", () => {
    const odd = contactChannels({
      phone: "gọi cửa hàng",
      zalo: "javascript:alert(1)",
      email: "a@b.vn?bcc=x@y.vn",
      hours: "",
    });
    expect(odd.map((channel) => channel.href)).toEqual([null, null, null]);
  });

  it("puts the code in the subject of the e-mail", () => {
    expect(supportMailto("cskh@mirra.vn", "Mirra – mã hỗ trợ ABCD-2345")).toBe(
      "mailto:cskh@mirra.vn?subject=Mirra%20%E2%80%93%20m%C3%A3%20h%E1%BB%97%20tr%E1%BB%A3%20ABCD-2345",
    );
    expect(supportMailto("", "x")).toBeNull();
    expect(supportMailto("not an address", "x")).toBeNull();
  });
});

describe("the chat's support-code call (ADR 0046)", () => {
  const CONVERSATION = "00000000-0000-4000-8000-000000000001";
  const answering = (body: unknown) =>
    vi.fn<typeof fetch>(async () => new Response(JSON.stringify(body), { status: 200 }));

  it("asks as the guest session that owns the conversation", async () => {
    const fetcher = answering({ code: "ABCD-2345" });
    const api = createChatApi(createApiClient("/ai/v1", fetcher));

    await expect(api.supportCode("guest-1", CONVERSATION)).resolves.toBe("ABCD-2345");
    const [url, init] = fetcher.mock.calls[0];
    expect(url).toBe(`/ai/v1/chat/conversations/${CONVERSATION}/support-code`);
    expect(init?.method).toBe("POST");
    expect((init?.headers as Record<string, string>)["X-Guest-Session"]).toBe("guest-1");
  });

  it("asks as the signed-in Customer, without a guest session", async () => {
    const fetcher = answering({ code: "ABCD-2345" });
    const api = createUserChatApi(createApiClient("/ai/v1", fetcher), "account");

    await expect(api.supportCode("account", CONVERSATION)).resolves.toBe("ABCD-2345");
    const [, init] = fetcher.mock.calls[0];
    expect(init?.method).toBe("POST");
    expect((init?.headers as Record<string, string>)["X-Guest-Session"]).toBeUndefined();
  });

  it("refuses an answer that is not a formatted code", async () => {
    const api = createChatApi(createApiClient("/ai/v1", answering({ code: "abcd2345" })));
    await expect(api.supportCode("guest-1", CONVERSATION)).rejects.toThrow();
  });
});
