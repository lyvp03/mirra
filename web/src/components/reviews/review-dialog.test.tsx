// C9 WADM-05: reviewing on S18 with the S19 dialog (UC11.1; plan C9 section 5, D11): "Đánh giá"
// on each line of a delivered order only, the 5-star radio group, the 2000-character counter,
// the body sent, the stars afterwards, and the refusals by their code. None on S10. Against a
// fake core-api.
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { GuestTracking } from "@/components/orders/guest-tracking";
import { OrderScreen } from "@/components/orders/order-screen";
import { lineReview } from "@/test/administration";
import { fakeCore, json, problem, signedInRoutes } from "@/test/core";
import { KEM_M, orderDetail } from "@/test/orders";
import { renderApp } from "@/test/render";

import vi_ from "../../../messages/vi.json";

vi.mock("next/navigation", () => ({
  usePathname: () => "/account/orders/2612030007",
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
}));

const t = vi_.reviews;
const w = t.write;
const CODE = "2612030007";
const REVIEW = `POST /orders/${CODE}/reviews`;
const OPEN = w.openOf.replace("{name}", "Linh Lan Dress");
const DELIVERED = { status: "DELIVERED" as const, can_cancel: false };

function show(detail = orderDetail(DELIVERED), routes: Parameters<typeof fakeCore>[0] = {}) {
  let current = detail;
  const core = fakeCore({ ...signedInRoutes(), [`GET /orders/${CODE}`]: () => json(200, current), ...routes });
  renderApp(<OrderScreen code={CODE} />, core);
  return { core, set: (next: typeof detail) => (current = next) };
}

async function openDialog() {
  fireEvent.click(await screen.findByRole("button", { name: OPEN }));
  return within(await screen.findByRole("dialog", { name: w.title }));
}

describe("reviewing a delivered order (C9 WADM-05)", () => {
  it("offers a review on the lines of a delivered order only", async () => {
    show(orderDetail({ status: "SHIPPING", can_cancel: false }));

    expect(await screen.findByRole("heading", { name: `Đơn #${CODE}` })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: OPEN })).not.toBeInTheDocument();
  });

  it("asks for the stars, counts the characters, sends the review and then shows the stars", async () => {
    const { core, set } = show(undefined, {
      [REVIEW]: () => {
        set(orderDetail({ ...DELIVERED, items: [{ ...orderDetail().items[0], review: lineReview({ rating: 4 }) }] }));
        return json(201, { rating: 4, content: "Vải đẹp", created_at: "2026-12-05T03:00:00Z", author: "Thu H.", color: "Kem", size: "M" });
      },
    });

    const dialog = await openDialog();
    expect(dialog.getByText("Linh Lan Dress")).toBeInTheDocument();
    expect(dialog.getByText(w.line.replace("{color}", "Kem").replace("{size}", "M").replace("{code}", CODE))).toBeInTheDocument();
    const group = dialog.getByRole("group", { name: w.quality });
    expect(within(group).getAllByRole("radio")).toHaveLength(5);

    fireEvent.click(dialog.getByRole("button", { name: w.submit }));
    expect(await dialog.findByText(w.ratingRequired)).toBeInTheDocument();
    expect(core.count(REVIEW)).toBe(0);

    fireEvent.click(within(group).getByRole("radio", { name: w.star.replace("{count}", "4") }));
    expect(dialog.getByText("Bạn chọn 4 / 5 sao")).toBeInTheDocument();
    const text = dialog.getByRole("textbox", { name: w.content });
    fireEvent.change(text, { target: { value: "x".repeat(2001) } });
    expect(dialog.getByText("2001/2000")).toBeInTheDocument();
    expect(text).toHaveAttribute("aria-invalid", "true");
    fireEvent.click(dialog.getByRole("button", { name: w.submit }));
    expect(core.count(REVIEW)).toBe(0);

    fireEvent.change(text, { target: { value: "  Vải đẹp  " } });
    expect(dialog.getByText("11/2000")).toBeInTheDocument();
    fireEvent.click(dialog.getByRole("button", { name: w.submit }));

    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(core.calls.find((call) => call.route === REVIEW)?.body).toEqual({ variant_id: KEM_M, rating: 4, content: "Vải đẹp" });
    expect(await screen.findByText(t.yours.replace("{rating}", "4"))).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: OPEN })).not.toBeInTheDocument();
  });

  it("sends no text when none is written", async () => {
    const { core } = show(undefined, { [REVIEW]: () => json(201, {}) });

    const dialog = await openDialog();
    fireEvent.click(dialog.getByRole("radio", { name: w.star.replace("{count}", "5") }));
    fireEvent.click(dialog.getByRole("button", { name: w.submit }));

    await waitFor(() => expect(core.count(REVIEW)).toBe(1));
    expect(core.calls.find((call) => call.route === REVIEW)?.body).toEqual({ variant_id: KEM_M, rating: 5 });
  });

  it.each([
    ["REVIEW_NOT_ALLOWED", w.errors.REVIEW_NOT_ALLOWED],
    ["ALREADY_REVIEWED", w.errors.ALREADY_REVIEWED],
  ])("explains %s", async (code, text) => {
    show(undefined, { [REVIEW]: () => problem(409, code) });

    const dialog = await openDialog();
    fireEvent.click(dialog.getByRole("radio", { name: w.star.replace("{count}", "3") }));
    fireEvent.click(dialog.getByRole("button", { name: w.submit }));

    expect(await dialog.findByRole("alert")).toHaveTextContent(text);
  });

  it("shows the buyer's own review, and says when the shop hid it", async () => {
    show(orderDetail({ ...DELIVERED, items: [{ ...orderDetail().items[0], review: lineReview({ rating: 2, hidden: true }) }] }));

    expect(await screen.findByText(t.yours.replace("{rating}", "2"))).toBeInTheDocument();
    expect(screen.getByText(t.hiddenNote)).toBeInTheDocument();
  });

  it("offers nothing on a guest's tracking page (S10)", async () => {
    const core = fakeCore({
      "POST /auth/refresh": () => problem(401, "UNAUTHENTICATED"),
      [`GET /orders/${CODE}`]: () => json(200, orderDetail(DELIVERED)),
    });
    renderApp(<GuestTracking code={CODE} tokenFromUrl="guest-token" />, core);

    expect(await screen.findByRole("heading", { name: `Đơn #${CODE}` })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: OPEN })).not.toBeInTheDocument();
    sessionStorage.clear();
  });
});
