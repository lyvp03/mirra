// WADM-05..07: the refunds (UC23.2), the inventory with its adjustments (UC19.1, UC19.2) and the
// ledger (UC19.3), against a fake core-api.
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { useState } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { fakeCore, json, problem, signedInRoutes, type Call } from "@/test/core";
import { ADMIN, ledgerRow, ORDER_ID, pageOf, PAYMENT_ID, refundRow, STAFF, STOCK_ROWS, stockRow } from "@/test/admin";
import { CATEGORIES } from "@/test/catalog";
import { renderApp } from "@/test/render";

import vi_ from "../../../messages/vi.json";
import { InventoryScreen } from "./inventory";
import { LedgerScreen } from "./ledger";
import { RefundsScreen } from "./refunds";

const navigation = vi.hoisted(() => ({ push: vi.fn(), replace: vi.fn() }));
vi.mock("next/navigation", () => ({
  usePathname: () => "/admin/inventory",
  useRouter: () => navigation,
}));

const t = vi_.admin;
const REFUNDS = "GET /admin/refunds?status=REFUND_REQUIRED&page=1&page_size=20";
const REFUND = `POST /admin/payments/${PAYMENT_ID}/refund`;
const LOW = "GET /admin/inventory?low_stock=true&page=1&page_size=20";
const ALL = "GET /admin/inventory?page=1&page_size=20";
const CATEGORY_LIST = "GET /categories";
const ADJUST = "POST /admin/inventory/adjustments";
const dialog = () => within(screen.getByRole("dialog"));
const body = (core: ReturnType<typeof fakeCore>, route: string) =>
  core.calls.find((call: Call) => call.route === route)?.body;

afterEach(() => {
  navigation.push.mockReset();
});

describe("the refunds (WADM-05)", () => {
  it("is for Admins only", async () => {
    const core = fakeCore(signedInRoutes(STAFF));
    renderApp(<RefundsScreen status="REFUND_REQUIRED" page={1} />, core);

    expect(await screen.findByText(t.adminOnly)).toBeInTheDocument();
    expect(core.calls.some((call) => call.route.startsWith("GET /admin/refunds"))).toBe(false);
  });

  it("lists what has to be paid back and records the bank transfer", async () => {
    let rows = [refundRow()];
    const core = fakeCore({
      ...signedInRoutes(ADMIN),
      [REFUNDS]: () => json(200, pageOf(rows)),
      [REFUND]: () => {
        rows = [];
        return json(200, refundRow({ status: "REFUNDED", refund_txn_ref: "FT-REF-1", refunded_at: "2026-12-05T08:00:00Z" }));
      },
    });
    renderApp(<RefundsScreen status="REFUND_REQUIRED" page={1} />, core);

    const table = within(await screen.findByRole("table", { name: t.refundsList.table }));
    const row = table.getAllByRole("row")[1];
    expect(within(row).getByRole("link", { name: "2612030007" })).toHaveAttribute("href", `/admin/orders/${ORDER_ID}`);
    expect(within(row).getByText("Đã hủy")).toBeInTheDocument();
    expect(within(row).getByText("995.000đ")).toBeInTheDocument();
    expect(within(row).getByText("VietQR")).toBeInTheDocument();
    expect(within(row).getByText("Cần hoàn tiền")).toBeInTheDocument();

    fireEvent.click(within(row).getByRole("button", { name: "Đã hoàn tiền đơn 2612030007" }));
    expect(dialog().getByText("Đơn #2612030007 · 995.000đ. Nhập mã giao dịch chuyển khoản trả khách.")).toBeInTheDocument();
    fireEvent.click(dialog().getByRole("button", { name: t.refundsList.submit }));
    const field = dialog().getByRole("textbox", { name: t.refundsList.ref });
    expect(field).toHaveAttribute("aria-invalid", "true");
    expect(dialog().getByText(t.validation.txnRefRequired)).toBeInTheDocument();
    expect(core.count(REFUND)).toBe(0);

    fireEvent.change(field, { target: { value: " FT-REF-1 " } });
    fireEvent.click(dialog().getByRole("button", { name: t.refundsList.submit }));

    expect(await screen.findByText("Đơn #2612030007: thanh toán chuyển sang Đã hoàn tiền.")).toBeInTheDocument();
    expect(body(core, REFUND)).toEqual({ refund_txn_ref: "FT-REF-1" });
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    // The list is read again: nothing is left to refund.
    expect(await screen.findByText(t.refundsList.empty)).toBeInTheDocument();
    expect(core.count(REFUNDS)).toBe(2);
  });

  it("sends the note when one is written, and shows the refused reference", async () => {
    const core = fakeCore({
      ...signedInRoutes(ADMIN),
      [REFUNDS]: () => json(200, pageOf([refundRow()])),
      [REFUND]: () => problem(422, "VALIDATION_ERROR", { errors: [{ field: "refund_txn_ref", message: "x" }] }),
    });
    renderApp(<RefundsScreen status="REFUND_REQUIRED" page={1} />, core);

    fireEvent.click(await screen.findByRole("button", { name: "Đã hoàn tiền đơn 2612030007" }));
    fireEvent.change(dialog().getByRole("textbox", { name: t.refundsList.ref }), { target: { value: "FT-1" } });
    fireEvent.change(dialog().getByRole("textbox", { name: t.refundsList.note }), { target: { value: "Chuyển qua VCB" } });
    fireEvent.click(dialog().getByRole("button", { name: t.refundsList.submit }));

    expect(await dialog().findByText(t.validation.txnRefTooLong)).toBeInTheDocument();
    expect(body(core, REFUND)).toEqual({ refund_txn_ref: "FT-1", note: "Chuyển qua VCB" });
  });

  it("shows the refunded ones with their reference", async () => {
    const core = fakeCore({
      ...signedInRoutes(ADMIN),
      "GET /admin/refunds?status=REFUNDED&page=1&page_size=20": () =>
        json(200, pageOf([refundRow({ status: "REFUNDED", refund_txn_ref: "FT-REF-1", refunded_at: "2026-12-05T08:00:00Z" })])),
    });
    renderApp(<RefundsScreen status="REFUNDED" page={1} />, core);

    const table = within(await screen.findByRole("table", { name: t.refundsList.table }));
    expect(table.getByText("FT-REF-1")).toBeInTheDocument();
    expect(table.getByText("Đã hoàn tiền")).toBeInTheDocument();
    expect(table.queryByRole("button")).not.toBeInTheDocument();
    const tabs = within(screen.getByRole("navigation", { name: t.refundsList.tabs }));
    expect(tabs.getByRole("link", { name: "Đã hoàn tiền" })).toHaveAttribute("aria-current", "page");
    expect(tabs.getByRole("link", { name: "Cần hoàn tiền" })).toHaveAttribute("href", "/admin/refunds");
  });
});

describe("the inventory (WADM-06)", () => {
  function show(filter = { lowStock: true, page: 1 }, routes: Parameters<typeof fakeCore>[0] = {}) {
    const core = fakeCore({
      ...signedInRoutes(STAFF),
      [LOW]: () => json(200, pageOf([STOCK_ROWS[0]])),
      [ALL]: () => json(200, pageOf(STOCK_ROWS)),
      [CATEGORY_LIST]: () => json(200, { items: CATEGORIES }),
      ...routes,
    });
    renderApp(<InventoryScreen filter={filter} />, core);
    return core;
  }

  it("lists the stock with the low rows marked, and links each to its ledger", async () => {
    show({ lowStock: false, page: 1 });

    const table = within(await screen.findByRole("table", { name: t.inventoryList.table }));
    const [low, fine] = table.getAllByRole("row").slice(1);
    expect(within(low).getByText("MR-D2611-KEM-S")).toBeInTheDocument();
    expect(within(low).getByText("Linh Lan Dress")).toBeInTheDocument();
    expect(within(low).getByText("Kem")).toBeInTheDocument();
    expect(within(low).getByText("S")).toBeInTheDocument();
    expect(within(low).getByText("2")).toBeInTheDocument();
    expect(within(low).getByText(t.inventoryList.low)).toBeInTheDocument();
    expect(within(fine).getByText(t.inventoryList.ok)).toBeInTheDocument();
    expect(within(low).getByRole("link", { name: "Sổ kho của MR-D2611-KEM-S" })).toHaveAttribute(
      "href",
      `/admin/inventory/ledger?variant_id=${STOCK_ROWS[0].variant_id}`,
    );
    expect(screen.getByRole("checkbox", { name: t.inventoryList.lowOnly })).not.toBeChecked();
  });

  it("asks for the low stock only when the box is ticked", async () => {
    show();

    const table = within(await screen.findByRole("table", { name: t.inventoryList.table }));
    expect(table.getAllByRole("row")).toHaveLength(2);
    const box = screen.getByRole("checkbox", { name: t.inventoryList.lowOnly });
    expect(box).toBeChecked();

    fireEvent.click(box);
    // The box moves at once, before the address follows (a click must be seen to work).
    expect(box).not.toBeChecked();
    expect(navigation.push).toHaveBeenCalledWith("/admin/inventory");
  });

  it("counts every low SKU and filters by category", async () => {
    const category = CATEGORIES[0];
    const core = show({ lowStock: false, page: 1 }, { [LOW]: () => json(200, pageOf([STOCK_ROWS[0]], 1, 20, 37)) });

    expect(await screen.findByText("37")).toBeInTheDocument();
    expect(screen.getByText(t.inventoryList.lowCount)).toBeInTheDocument();
    const select = screen.getByRole("combobox", { name: t.inventoryList.category });
    await within(select).findByRole("option", { name: category.name });
    fireEvent.change(select, { target: { value: category.slug } });
    fireEvent.click(screen.getByRole("checkbox", { name: t.inventoryList.lowOnly }));

    // The second change keeps the first although the address has not caught up.
    expect(navigation.push).toHaveBeenLastCalledWith(`/admin/inventory?low_stock=true&category=${category.slug}`);
    expect(core.count(LOW)).toBe(1);
  });

  it("follows the address once the navigation lands", async () => {
    const core = fakeCore({
      ...signedInRoutes(STAFF),
      [LOW]: () => json(200, pageOf([STOCK_ROWS[0]])),
      [ALL]: () => json(200, pageOf(STOCK_ROWS)),
      [CATEGORY_LIST]: () => json(200, { items: CATEGORIES }),
    });
    // Stands in for the page: the address decides the filter.
    function Page() {
      const [lowStock, setLowStock] = useState(true);
      return (
        <>
          <button type="button" onClick={() => setLowStock((low) => !low)}>
            navigate
          </button>
          <InventoryScreen filter={{ lowStock, page: 1 }} />
        </>
      );
    }
    renderApp(<Page />, core);
    const box = await screen.findByRole("checkbox", { name: t.inventoryList.lowOnly });
    expect(box).toBeChecked();

    fireEvent.click(screen.getByRole("button", { name: "navigate" }));
    expect(box).not.toBeChecked();
    await waitFor(() => expect(core.count(ALL)).toBe(1));

    fireEvent.click(screen.getByRole("button", { name: "navigate" }));
    expect(box).toBeChecked();
  });

  it("refuses an adjustment that leaves the stock below zero before asking core", async () => {
    const core = show();

    fireEvent.click(await screen.findByRole("button", { name: "Điều chỉnh tồn MR-D2611-KEM-S" }));
    expect(dialog().getByText("Linh Lan Dress · Kem · S · tồn hiện tại 2")).toBeInTheDocument();
    const delta = dialog().getByRole("textbox", { name: t.inventoryList.delta });
    const reason = dialog().getByRole("combobox", { name: t.inventoryList.reason });

    // Received stock only upwards.
    fireEvent.change(delta, { target: { value: "-1" } });
    fireEvent.click(dialog().getByRole("button", { name: t.inventoryList.submit }));
    expect(dialog().getByText(t.validation.receiveNegative)).toBeInTheDocument();

    // An adjustment below zero.
    fireEvent.change(reason, { target: { value: "ADJUST" } });
    fireEvent.change(delta, { target: { value: "-5" } });
    fireEvent.click(dialog().getByRole("button", { name: t.inventoryList.submit }));
    expect(dialog().getByText(t.validation.stockNegative)).toBeInTheDocument();
    expect(delta).toHaveAttribute("aria-invalid", "true");

    // Not a whole number.
    fireEvent.change(delta, { target: { value: "1.5" } });
    fireEvent.click(dialog().getByRole("button", { name: t.inventoryList.submit }));
    expect(dialog().getByText(t.validation.deltaInvalid)).toBeInTheDocument();

    // An adjustment needs its note.
    fireEvent.change(delta, { target: { value: "-2" } });
    expect(dialog().getByText("Tồn sau điều chỉnh: 0")).toBeInTheDocument();
    fireEvent.click(dialog().getByRole("button", { name: t.inventoryList.submit }));
    expect(dialog().getByText(t.validation.noteRequired)).toBeInTheDocument();
    expect(core.count(ADJUST)).toBe(0);
  });

  it("records a receipt and reads the list again", async () => {
    const core = show({ lowStock: true, page: 1 }, {
      [ADJUST]: () => json(201, stockRow({ stock: 12, low_stock: false })),
    });

    fireEvent.click(await screen.findByRole("button", { name: "Điều chỉnh tồn MR-D2611-KEM-S" }));
    fireEvent.change(dialog().getByRole("textbox", { name: t.inventoryList.delta }), { target: { value: "+10" } });
    expect(dialog().getByText("Tồn sau điều chỉnh: 12")).toBeInTheDocument();
    fireEvent.click(dialog().getByRole("button", { name: t.inventoryList.submit }));

    expect(await screen.findByText("Đã ghi điều chỉnh cho MR-D2611-KEM-S.")).toBeInTheDocument();
    expect(body(core, ADJUST)).toEqual({
      variant_id: STOCK_ROWS[0].variant_id,
      delta: 10,
      reason: "RECEIVE",
      note: null,
    });
    await waitFor(() => expect(core.count(LOW)).toBe(2));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("sends an adjustment with its note and shows core's INVALID_QUANTITY on the quantity", async () => {
    const core = show({ lowStock: true, page: 1 }, {
      [ADJUST]: () => problem(409, "INVALID_QUANTITY", { extensions: { stock: 1 } }),
    });

    fireEvent.click(await screen.findByRole("button", { name: "Điều chỉnh tồn MR-D2611-KEM-S" }));
    fireEvent.change(dialog().getByRole("combobox", { name: t.inventoryList.reason }), { target: { value: "ADJUST" } });
    fireEvent.change(dialog().getByRole("textbox", { name: t.inventoryList.delta }), { target: { value: "-2" } });
    fireEvent.change(dialog().getByRole("textbox", { name: t.inventoryList.noteRequiredLabel }), {
      target: { value: "Hỏng 2 chiếc" },
    });
    fireEvent.click(dialog().getByRole("button", { name: t.inventoryList.submit }));

    expect(await dialog().findByText(t.validation.stockNegative)).toBeInTheDocument();
    expect(body(core, ADJUST)).toEqual({
      variant_id: STOCK_ROWS[0].variant_id,
      delta: -2,
      reason: "ADJUST",
      note: "Hỏng 2 chiếc",
    });
  });
});

describe("the ledger (WADM-07)", () => {
  it("lists the changes of one variant with their reason, order and actor", async () => {
    const variant = STOCK_ROWS[0].variant_id;
    const core = fakeCore({
      ...signedInRoutes(STAFF),
      [`GET /admin/inventory/ledger?variant_id=${variant}&page=1&page_size=20`]: () =>
        json(
          200,
          pageOf([
            ledgerRow({
              id: "l-2",
              created_at: "2026-12-04T02:00:00Z",
              delta: 10,
              reason: "RECEIVE",
              order_id: null,
              order_code: null,
              actor: { id: STAFF.id, full_name: STAFF.full_name },
              note: "Nhập lô 12/2026",
            }),
            ledgerRow(),
          ]),
        ),
    });
    renderApp(<LedgerScreen filter={{ variantId: variant, page: 1 }} />, core);

    const table = within(await screen.findByRole("table", { name: t.ledgerList.table }));
    const [receipt, order] = table.getAllByRole("row").slice(1);
    expect(within(receipt).getByText("+10")).toBeInTheDocument();
    expect(within(receipt).getByText(t.ledgerList.reason.RECEIVE)).toBeInTheDocument();
    expect(within(receipt).getByText(STAFF.full_name)).toBeInTheDocument();
    expect(within(receipt).getByText("Nhập lô 12/2026")).toBeInTheDocument();
    expect(within(order).getByText("-1")).toBeInTheDocument();
    expect(within(order).getByText(t.ledgerList.reason.ORDER_PLACED)).toBeInTheDocument();
    expect(within(order).getByRole("link", { name: "2612030007" })).toHaveAttribute("href", `/admin/orders/${ORDER_ID}`);
    expect(within(order).getByText(t.ledgerList.system)).toBeInTheDocument();
    expect(screen.getByText("SKU đang xem: MR-D2611-KEM-S")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: t.ledgerList.all })).toHaveAttribute("href", "/admin/inventory/ledger");
  });

  it("shows no id for a variant without changes", async () => {
    const variant = STOCK_ROWS[0].variant_id;
    const core = fakeCore({
      ...signedInRoutes(STAFF),
      [`GET /admin/inventory/ledger?variant_id=${variant}&page=1&page_size=20`]: () => json(200, pageOf([])),
    });
    renderApp(<LedgerScreen filter={{ variantId: variant, page: 1 }} />, core);

    expect(await screen.findByText(t.ledgerList.empty)).toBeInTheDocument();
    expect(screen.getByText(t.ledgerList.oneVariant)).toBeInTheDocument();
    expect(screen.queryByText(new RegExp(variant))).not.toBeInTheDocument();
  });

  it("filters by dates from the address", async () => {
    const core = fakeCore({
      ...signedInRoutes(STAFF),
      "GET /admin/inventory/ledger?from=2026-12-01&to=2026-12-05&page=1&page_size=20": () => json(200, pageOf([])),
    });
    renderApp(<LedgerScreen filter={{ from: "2026-12-01", to: "2026-12-05", page: 1 }} />, core);

    expect(await screen.findByText(t.ledgerList.empty)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText(t.ledgerList.to), { target: { value: "2026-12-06" } });
    fireEvent.click(screen.getByRole("button", { name: t.ledgerList.filter }));
    expect(navigation.push).toHaveBeenCalledWith("/admin/inventory/ledger?from=2026-12-01&to=2026-12-06");
  });
});
