// WADM-07: the back office's assistant screen (ADR 0042): the chat on a page of its own for Staff
// and Admin, the watch column beside it, and the shop's chat button kept for customers.
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { ChatWidget } from "@/components/chat/chat-widget";
import { addDays, vietnamToday } from "@/lib/admin/report-period";
import { createChat, type ChatOptions } from "@/lib/chat/store";
import { ADMIN, adminOrderSummary, pageOf, STAFF, stockRow } from "@/test/admin";
import { reportSummary } from "@/test/administration";
import { answer, fakeUserAi, MESSAGE, memoryStorage } from "@/test/chat";
import { fakeCore, json, signedInRoutes } from "@/test/core";
import { renderApp } from "@/test/render";

import vi_ from "../../../messages/vi.json";
import { AssistantScreen } from "./assistant";

vi.mock("next/navigation", () => ({
  usePathname: () => "/admin/assistant",
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
}));

const t = vi_.admin.assistant;
const chatT = vi_.chat.staff;
const PENDING = "GET /admin/orders?status=AWAITING_CONFIRMATION&page=1&page_size=20";
const FAILED = "GET /admin/orders?status=DELIVERY_FAILED&page=1&page_size=20";
const LOW = "GET /admin/inventory?low_stock=true&page=1&page_size=20";
const today = vietnamToday();
const SALES = `GET /admin/reports/summary?from=${addDays(today, -6)}&to=${today}`;

function show(user = STAFF, ui = <AssistantScreen />, api = fakeUserAi()) {
  const options: ChatOptions[] = [];
  const core = fakeCore({
    ...signedInRoutes(user),
    [PENDING]: () => json(200, pageOf([adminOrderSummary({ code: "MR-0042" })], 1, 20, 3)),
    [FAILED]: () => json(200, pageOf([])),
    [LOW]: () => json(200, pageOf([stockRow({ product_name: "Linh Lan Dress", stock: 2 })], 1, 20, 1)),
    [SALES]: () => json(200, reportSummary({ revenue: 12_500_000 })),
  });
  const view = renderApp(ui, core, "vi", undefined, undefined, (_user, given) => {
    options.push(given);
    return createChat(api, memoryStorage(), given);
  });
  return { core, options, api, ...view };
}

describe("the assistant screen (WADM-07, ADR 0042)", () => {
  it("gives Staff a full-size chat with their questions and the watch column", async () => {
    const { core } = show();

    expect(await screen.findByRole("heading", { level: 1, name: chatT.title })).toBeInTheDocument();
    expect(await screen.findByText(chatT.greeting.staff)).toBeInTheDocument();
    const asks = within(await screen.findByRole("list", { name: vi_.chat.suggestions }));
    expect(asks.getAllByRole("button").map((b) => b.textContent)).toEqual([
      chatT.ask.pending,
      chatT.ask.lowStock,
      chatT.ask.failed,
    ]);
    expect(screen.queryByRole("button", { name: vi_.chat.close })).not.toBeInTheDocument();

    const watch = within(screen.getByRole("complementary", { name: t.watch }));
    expect(await watch.findByText("MR-0042")).toBeInTheDocument();
    expect(watch.getByText("3 đơn")).toBeInTheDocument();
    expect(watch.getByText(t.empty)).toBeInTheDocument(); // no failed delivery
    expect(watch.getByText("Linh Lan Dress")).toBeInTheDocument();
    expect(watch.queryByText(t.sales)).not.toBeInTheDocument(); // the Admin's
    expect(core.count(SALES)).toBe(0);
  });

  it("offers no \"Liên hệ nhân viên\": Staff and Admin are whom it would reach (ADR 0046)", async () => {
    show();

    fireEvent.click(await screen.findByRole("button", { name: chatT.ask.pending }));
    // The conversation has a message: the shop's chat would offer the control by now.
    expect(await screen.findByRole("button", { name: vi_.chat.new })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: vi_.chat.support.open })).not.toBeInTheDocument();
  });

  it("adds the sales to the Admin's questions and column", async () => {
    show(ADMIN);

    expect(await screen.findByText(chatT.greeting.admin)).toBeInTheDocument();
    expect(await screen.findByRole("button", { name: chatT.ask.sales })).toBeInTheDocument();
    const watch = within(screen.getByRole("complementary", { name: t.watch }));
    expect(await watch.findByText(t.sales)).toBeInTheDocument();
    expect(await watch.findByText(/12\.500\.000/)).toBeInTheDocument();
  });

  it("reads the orders again when the chat changes an order's status", async () => {
    const { core, options } = show();
    await screen.findByText("MR-0042");
    const before = core.count(PENDING);

    await act(async () => {
      options[0].onActionResult?.("update_order_status", {
        action_id: "a",
        status: "CONFIRMED",
        summary: "Xác nhận đơn MR-0042",
        ok: true,
      } as never);
    });

    await waitFor(() => expect(core.count(PENDING)).toBeGreaterThan(before));
  });

  it("keeps the shop's chat button for customers only", async () => {
    const { core } = show(STAFF, <ChatWidget />);
    await waitFor(() => expect(core.count("GET /me")).toBe(1)); // signed in as Staff
    await act(async () => {}); // the session state reaches the widget
    expect(screen.queryByRole("button", { name: vi_.chat.launch })).not.toBeInTheDocument();
  });

  it("shows the orders of an answer as a table with links (ADR 0043)", async () => {
    const order = adminOrderSummary({ code: "2612050050" });
    const card = {
      type: "orders",
      total: 11,
      status: "AWAITING_CONFIRMATION",
      q: null,
      items: [
        {
          id: order.id,
          code: "2612050050",
          status: "AWAITING_CONFIRMATION",
          created_at: "2026-12-22T03:00:00Z",
          total: 525_000,
          item_count: 1,
          receiver_name: "Khách Kiểm Thử",
          receiver_phone: "0900000099",
          payment_method: "COD",
          payment_status: "UNPAID",
          is_guest: true,
          needs_call: true,
        },
      ],
    };
    const api = fakeUserAi({
      send: vi.fn(async () =>
        answer([
          ["message.start", { message_id: MESSAGE(9) }],
          ["card.orders", card],
          ["token", { text: "Có 11 đơn chờ xác nhận." }],
          ["message.end", { message_id: MESSAGE(9) }],
        ]),
      ),
    });
    show(STAFF, <AssistantScreen />, api);
    fireEvent.click(await screen.findByRole("button", { name: chatT.ask.pending }));

    const table = within(await screen.findByRole("region", { name: vi_.chat.staffCards.orders }));
    expect(table.getByRole("link", { name: "2612050050" })).toHaveAttribute(
      "href",
      `/admin/orders/${order.id}`,
    );
    expect(table.getByText(vi_.chat.staffCards.needsCall)).toBeInTheDocument();
    expect(table.getByText("Đang hiện 1/11")).toBeInTheDocument();
    expect(table.getByRole("link", { name: vi_.chat.staffCards.viewAll })).toHaveAttribute(
      "href",
      "/admin/orders?status=AWAITING_CONFIRMATION",
    );
    expect(await screen.findByText("Có 11 đơn chờ xác nhận.")).toBeInTheDocument();
  });
});
