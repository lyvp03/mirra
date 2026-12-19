// C9 WADM-01: the customers A08 (UC24; plan C9 section 5, D1): the list with its search and tabs
// in the address, the detail with its orders and links, and the lock, Admin only, with a reason.
// Against a fake core-api.
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ADMIN, STAFF } from "@/test/admin";
import { CUSTOMER_ID, customerDetail, customerRow, ORDER_ID, pageOf } from "@/test/administration";
import { fakeCore, json, problem, signedInRoutes } from "@/test/core";
import { renderApp } from "@/test/render";

import vi_ from "../../../messages/vi.json";
import { CustomerDetailScreen, CustomersScreen } from "./customers";

const navigation = vi.hoisted(() => ({ push: vi.fn(), replace: vi.fn() }));
vi.mock("next/navigation", () => ({
  usePathname: () => "/admin/customers",
  useRouter: () => navigation,
}));

const t = vi_.admin.customers;
const LIST = "GET /admin/customers?page=1&page_size=20";
const DETAIL = `GET /admin/customers/${CUSTOMER_ID}`;

afterEach(() => navigation.push.mockReset());

describe("the customers A08 (C9 WADM-01)", () => {
  it("lists customers with their orders and spend, and keeps the search and tab in the address", async () => {
    const core = fakeCore({
      ...signedInRoutes(STAFF),
      [LIST]: () => json(200, pageOf([customerRow(), customerRow({ id: "x", full_name: "Lê Lan", status: "LOCKED", email_verified: false })])),
    });
    renderApp(<CustomersScreen filter={{ page: 1 }} />, core);

    const table = await screen.findByRole("table", { name: t.table });
    const rows = within(table).getAllByRole("row");
    expect(rows).toHaveLength(3);
    expect(rows[1]).toHaveTextContent("Nguyễn Thu Hà");
    expect(rows[1]).toHaveTextContent("1.640.000đ");
    expect(rows[1]).toHaveTextContent(t.verified);
    expect(rows[2]).toHaveTextContent(vi_.admin.userStatus.LOCKED);
    expect(rows[2]).toHaveTextContent(t.unverified);
    expect(within(rows[1]).getByRole("link", { name: t.openOf.replace("{name}", "Nguyễn Thu Hà") })).toHaveAttribute(
      "href",
      `/admin/customers/${CUSTOMER_ID}`,
    );

    const tabs = within(screen.getByRole("navigation", { name: t.tabs }));
    expect(tabs.getByRole("link", { name: vi_.admin.userStatus.LOCKED })).toHaveAttribute(
      "href",
      "/admin/customers?status=LOCKED",
    );
    fireEvent.change(screen.getByRole("searchbox", { name: t.search }), { target: { value: " 0912 " } });
    fireEvent.click(screen.getByRole("button", { name: t.searchButton }));
    expect(navigation.push).toHaveBeenCalledWith("/admin/customers?q=0912");
  });

  it("sends the filter to core and says when nothing matches", async () => {
    const core = fakeCore({
      ...signedInRoutes(STAFF),
      "GET /admin/customers?q=lan&status=LOCKED&page=2&page_size=20": () => json(200, pageOf([], 2, 20, 0)),
    });
    renderApp(<CustomersScreen filter={{ q: "lan", status: "LOCKED", page: 2 }} />, core);

    expect(await screen.findByText(t.emptyFiltered)).toBeInTheDocument();
  });

  it("shows a customer to Staff with her orders and links, without the lock or the traces", async () => {
    const core = fakeCore({ ...signedInRoutes(STAFF), [DETAIL]: () => json(200, customerDetail()) });
    renderApp(<CustomerDetailScreen id={CUSTOMER_ID} />, core);

    expect(await screen.findByRole("heading", { level: 1, name: "Nguyễn Thu Hà" })).toBeInTheDocument();
    const statuses = screen.getByRole("region", { name: t.byStatus });
    expect(statuses).toHaveTextContent(`${vi_.orders.status.DELIVERED} 2`);
    expect(statuses).toHaveTextContent(`${vi_.orders.status.CANCELLED} 1`);
    expect(screen.getByRole("link", { name: "2612030007" })).toHaveAttribute("href", `/admin/orders/${ORDER_ID}`);
    expect(screen.getByRole("link", { name: t.allOrders })).toHaveAttribute(
      "href",
      "/admin/orders?q=thuha.ng%40gmail.com",
    );
    expect(screen.queryByRole("link", { name: t.traces })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: t.lock })).not.toBeInTheDocument();
  });

  it("lets an Admin lock a customer, only with a reason", async () => {
    const core = fakeCore({
      ...signedInRoutes(ADMIN),
      [DETAIL]: () => json(200, customerDetail()),
      [`POST /admin/customers/${CUSTOMER_ID}/lock`]: ({ body }) =>
        json(200, customerRow({ status: "LOCKED", locked_reason: (body as { reason: string }).reason })),
    });
    renderApp(<CustomerDetailScreen id={CUSTOMER_ID} />, core);

    expect(await screen.findByRole("link", { name: t.traces })).toHaveAttribute(
      "href",
      `/admin/traces?user_id=${CUSTOMER_ID}`,
    );
    fireEvent.click(screen.getByRole("button", { name: t.lock }));
    const dialog = await screen.findByRole("dialog", { name: t.lockTitle });
    fireEvent.click(within(dialog).getByRole("button", { name: t.lockConfirm }));
    expect(await within(dialog).findByText(vi_.admin.validation.reasonEmpty)).toBeInTheDocument();
    expect(core.count(`POST /admin/customers/${CUSTOMER_ID}/lock`)).toBe(0);

    fireEvent.change(within(dialog).getByRole("textbox", { name: t.reason }), { target: { value: "Bom hàng 3 lần" } });
    fireEvent.click(within(dialog).getByRole("button", { name: t.lockConfirm }));

    expect(await screen.findByText(t.lockedBecause.replace("{reason}", "Bom hàng 3 lần"))).toBeInTheDocument();
    expect(core.calls.find((call) => call.route.endsWith("/lock"))?.body).toEqual({ reason: "Bom hàng 3 lần" });
    expect(screen.getByRole("button", { name: t.unlock })).toBeInTheDocument();
  });

  it("unlocks a locked customer after a confirmation, and shows a refusal by its code", async () => {
    let refused = true;
    const core = fakeCore({
      ...signedInRoutes(ADMIN),
      [DETAIL]: () => json(200, customerDetail({ status: "LOCKED", locked_reason: "Bom hàng" })),
      [`POST /admin/customers/${CUSTOMER_ID}/unlock`]: () => {
        if (refused) {
          refused = false;
          return problem(403, "FORBIDDEN");
        }
        return json(200, customerRow());
      },
    });
    renderApp(<CustomerDetailScreen id={CUSTOMER_ID} />, core);

    fireEvent.click(await screen.findByRole("button", { name: t.unlock }));
    const dialog = await screen.findByRole("dialog", { name: t.unlockTitle });
    fireEvent.click(within(dialog).getByRole("button", { name: t.unlock }));
    expect(await within(dialog).findByRole("alert")).toHaveTextContent(vi_.errors.FORBIDDEN);

    fireEvent.click(within(dialog).getByRole("button", { name: t.unlock }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(await screen.findByRole("button", { name: t.lock })).toBeInTheDocument();
    expect(core.calls.find((call) => call.route.endsWith("/unlock"))?.body).toEqual({});
  });

  it("says when the customer does not exist", async () => {
    const core = fakeCore({ ...signedInRoutes(STAFF), [DETAIL]: () => problem(404, "NOT_FOUND") });
    renderApp(<CustomerDetailScreen id={CUSTOMER_ID} />, core);

    expect(await screen.findByText(vi_.errors.NOT_FOUND)).toBeInTheDocument();
    // Asking again would not bring the customer back.
    expect(screen.queryByRole("button", { name: vi_.admin.retry })).not.toBeInTheDocument();
  });
});
