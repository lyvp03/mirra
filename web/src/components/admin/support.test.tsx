// SC-07 (ADR 0046): "Hỗ trợ khách" for Staff and Admin: the code checked before anything is asked,
// kept in the address; the conversation's header with the link to the customer (A08), the facts
// with the order codes linked to the order search (A01) and empty groups left out, the messages
// read only; an unknown code and an answer off the contract said plainly.
import { fireEvent, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { supportHref } from "@/lib/admin/support";
import { ADMIN, STAFF } from "@/test/admin";
import { fakeCore, json, problem, signedInRoutes, type Call } from "@/test/core";
import { renderApp } from "@/test/render";

import vi_ from "../../../messages/vi.json";
import { SupportScreen } from "./support";

const navigation = vi.hoisted(() => ({ push: vi.fn(), replace: vi.fn() }));
vi.mock("next/navigation", () => ({
  usePathname: () => "/admin/support",
  useRouter: () => navigation,
}));

afterEach(() => navigation.push.mockReset());

const t = vi_.admin.support;
const USER = "5f0c1f0e-0000-4000-8000-000000000001";
const LOOKUP = "GET /ai/v1/support/conversations/ABCD-2345";

const lookup = (change: Record<string, unknown> = {}) => ({
  code: "ABCD-2345",
  conversation: {
    actor_role: "CUSTOMER",
    user_id: USER,
    created_at: "2026-12-24T02:00:00Z",
    last_message_at: "2026-12-24T02:05:00Z",
    message_count: 3,
  },
  facts: {
    products: [{ slug: "lily-mini-dress", name: "Lily Mini Dress" }],
    outfits: [],
    cart_actions: [
      { slug: "lily-mini-dress", name: "Lily Mini Dress", color: "Kem", size: "M", quantity: 1, status: "CONFIRMED" },
      { slug: "may-silk-dress", name: null, color: "Đen", size: "S", quantity: 2, status: "EXPIRED" },
    ],
    order_codes: ["2611030001"],
  },
  messages: [
    { id: "m1", role: "USER", content: "<b>Đơn 2611030001 giao sai size</b>", cards: null, created_at: "2026-12-24T02:00:00Z" },
    {
      id: "m2",
      role: "ASSISTANT",
      content: "Mirra gợi ý đổi sang size M.",
      cards: [{ type: "products", items: [{ name: "Lily Mini Dress", slug: "lily-mini-dress" }] }],
      created_at: "2026-12-24T02:00:05Z",
    },
  ],
  ...change,
});

function show(code: string, routes: Record<string, (call: Call) => Response> = {}, user = STAFF) {
  const core = fakeCore({ ...signedInRoutes(user), ...routes });
  renderApp(<SupportScreen code={code} />, core);
  return core;
}

const lookups = (core: ReturnType<typeof fakeCore>) =>
  core.calls.filter((call) => call.route.startsWith("GET /ai/v1/support"));

describe("the support lookup (SC-07, ADR 0046)", () => {
  it("normalises the typed code into the address, and refuses one that cannot be a code", async () => {
    const core = show("");
    const form = within(await screen.findByRole("form", { name: t.form }));
    const field = form.getByLabelText(t.codeLabel);

    fireEvent.change(field, { target: { value: "ABCO-2345" } }); // O is not in the alphabet
    fireEvent.click(form.getByRole("button", { name: t.find }));
    expect(await form.findByText(t.invalid)).toBeInTheDocument();
    expect(field).toHaveAttribute("aria-invalid", "true");
    expect(navigation.push).not.toHaveBeenCalled();

    fireEvent.change(field, { target: { value: " abcd 23-45 " } });
    fireEvent.click(form.getByRole("button", { name: t.find }));
    expect(navigation.push).toHaveBeenCalledWith("/admin/support?code=ABCD-2345");
    expect(form.queryByText(t.invalid)).not.toBeInTheDocument();
    expect(lookups(core)).toEqual([]);
    expect(supportHref()).toBe("/admin/support");
  });

  it("asks nothing for a code in the address that cannot be one", async () => {
    const core = show("hello");
    expect(await screen.findByText(t.invalid)).toBeInTheDocument();
    expect(screen.getByLabelText(t.codeLabel)).toHaveValue("hello");
    expect(lookups(core)).toEqual([]);
  });

  it("shows who it was, the facts with their links, and the messages as text", async () => {
    const core = show("abcd2345", { [LOOKUP]: () => json(200, lookup()) });

    expect(await screen.findByRole("heading", { name: "Mã ABCD-2345" })).toBeInTheDocument();
    expect(lookups(core)).toHaveLength(1);
    expect(screen.getByText(t.roles.CUSTOMER)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: t.customer })).toHaveAttribute("href", `/admin/customers/${USER}`);
    expect(screen.getByText("3")).toBeInTheDocument();

    const products = within(screen.getByRole("list", { name: t.products }));
    expect(products.getByRole("link", { name: "Lily Mini Dress" })).toHaveAttribute("href", "/products/lily-mini-dress");
    const cart = within(screen.getByRole("list", { name: t.cartActions }));
    expect(cart.getByText(t.status.CONFIRMED)).toBeInTheDocument();
    expect(cart.getByText(t.status.EXPIRED)).toBeInTheDocument();
    expect(cart.getByText(/Kem, size M × 1/)).toBeInTheDocument();
    // A product the action did not name is shown by its slug.
    expect(cart.getByRole("link", { name: "may-silk-dress" })).toBeInTheDocument();
    const orders = within(screen.getByRole("list", { name: t.orderCodes }));
    expect(orders.getByRole("link", { name: "2611030001" })).toHaveAttribute("href", "/admin/orders?q=2611030001");
    // No set was suggested: the group is left out.
    expect(screen.queryByRole("list", { name: t.outfits })).not.toBeInTheDocument();
    expect(screen.queryByText(t.noFacts)).not.toBeInTheDocument();

    const messages = within(screen.getByRole("list", { name: t.messages }));
    expect(messages.getByText("<b>Đơn 2611030001 giao sai size</b>")).toBeInTheDocument();
    expect(messages.getByText(t.messageRoles.ASSISTANT)).toBeInTheDocument();
    expect(messages.getByText("Thẻ sản phẩm: Lily Mini Dress")).toBeInTheDocument();
    // Read only: nothing on the page acts on the conversation.
    expect(screen.queryByRole("button", { name: /giỏ|Thử/ })).not.toBeInTheDocument();
  });

  it("shows a guest's conversation without a customer link, and says when there are no facts", async () => {
    show("ABCD-2345", {
      [LOOKUP]: () =>
        json(
          200,
          lookup({
            conversation: { ...lookup().conversation, actor_role: "GUEST", user_id: null, last_message_at: null },
            facts: { products: [], outfits: [], cart_actions: [], order_codes: [] },
            messages: [],
          }),
        ),
    }, ADMIN);

    expect(await screen.findByText(t.roles.GUEST)).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: t.customer })).not.toBeInTheDocument();
    expect(screen.getByText(t.noFacts)).toBeInTheDocument();
    expect(screen.getByText(t.noMessages)).toBeInTheDocument();
    for (const group of [t.products, t.outfits, t.cartActions, t.orderCodes]) {
      expect(screen.queryByRole("heading", { name: group })).not.toBeInTheDocument();
    }
  });

  it("lists the sets that were suggested", async () => {
    show("ABCD-2345", {
      [LOOKUP]: () =>
        json(
          200,
          lookup({
            facts: {
              products: [],
              outfits: [{ items: [{ slug: "suong-blouse", name: "Suong Blouse", color: "Kem" }, { slug: "mai-pleated-skirt", name: "Mai Pleated Skirt", color: "Đen" }] }],
              cart_actions: [],
              order_codes: [],
            },
          }),
        ),
    });

    const sets = within(await screen.findByRole("list", { name: t.outfits }));
    expect(sets.getByText(/Set 1/)).toBeInTheDocument();
    expect(sets.getByRole("link", { name: "Mai Pleated Skirt" })).toHaveAttribute("href", "/products/mai-pleated-skirt");
  });

  it("says plainly that a code is unknown", async () => {
    show("ABCD-2345", { [LOOKUP]: () => problem(404, "NOT_FOUND") });
    expect(await screen.findByText(t.notFound)).toBeInTheDocument();
  });

  it("says a refusal by its code", async () => {
    show("ABCD-2345", { [LOOKUP]: () => problem(403, "FORBIDDEN") });
    expect(await screen.findByRole("alert")).toHaveTextContent(vi_.errors.FORBIDDEN);
  });

  it("refuses an answer off the contract instead of drawing it", async () => {
    show("ABCD-2345", { [LOOKUP]: () => json(200, lookup({ facts: { products: "Lily" } })) });
    expect(await screen.findByRole("alert")).toHaveTextContent(vi_.admin.loadFailed);
    expect(screen.queryByRole("heading", { name: "Mã ABCD-2345" })).not.toBeInTheDocument();
  });
});
