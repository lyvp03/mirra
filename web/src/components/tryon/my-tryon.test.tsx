// WTRY-07: "Thử đồ của tôi" S23 (UC14, UC30; plan C10 rule 18): the saved photos with a
// confirmed delete, the results with the days they have left, the cart from a result, the pages.
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { productBySlug } from "@/test/catalog";
import { fakeCore, json, signedInRoutes } from "@/test/core";
import { renderApp } from "@/test/render";
import {
  doneJob,
  JOB_ID,
  LINH_LAN_KEM,
  PHOTO_ID,
  route,
  tryOnRoutes,
  VERIFIED,
  VIDEO_ID,
  withTryOn,
} from "@/test/tryon";

import vi_ from "../../../messages/vi.json";
import { daysLeft, MyTryOn } from "./my-tryon";

vi.mock("next/navigation", () => ({
  usePathname: () => "/account/try-on",
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
}));

const t = vi_.tryon.history;
const DAY = 24 * 60 * 60_000;
const linhLan = productBySlug("linh-lan-dress");

const page = (items: unknown[], total = items.length) => ({ items, page: 1, page_size: 20, total });
const ago = (days: number) => new Date(Date.now() - days * DAY - 60_000).toISOString();

function show(change: Parameters<typeof tryOnRoutes>[0] = {}) {
  const core = fakeCore(
    tryOnRoutes({
      [route("GET", "/tryon/history?page=1")]: () =>
        json(
          200,
          page(
            [
              doneJob({ completed_at: ago(3) }),
              doneJob({
                id: VIDEO_ID,
                kind: "VIDEO",
                source_job_id: JOB_ID,
                result_url: "http://media.test/v.mp4",
                completed_at: ago(29),
              }),
            ],
            45,
          ),
        ),
      [`GET /products?ids=${linhLan.id}&page_size=30`]: () =>
        json(200, { items: [linhLan], page: 1, page_size: 30, total: 1 }),
      ...change,
    }),
  );
  renderApp(withTryOn(<MyTryOn page={1} />, { settings: { retentionDays: 30 } }), core);
  return core;
}

describe("my try-ons S23 (WTRY-07)", () => {
  it("counts the days a result has left, never below 0", () => {
    const now = Date.parse("2026-12-05T00:00:00Z");
    expect(daysLeft("2026-12-05T00:00:00Z", 30, now)).toBe(30);
    expect(daysLeft("2026-11-05T00:00:01Z", 30, now)).toBe(1);
    expect(daysLeft("2026-10-01T00:00:00Z", 30, now)).toBe(0);
  });

  it("lists the results, newest first, with their kind and days left, 20 a page", async () => {
    show();
    const results = within(await screen.findByRole("region", { name: t.results }));
    const cards = await results.findAllByRole("article");
    expect(cards).toHaveLength(2);
    expect(within(cards[0]).getByText(t.kind.IMAGE)).toBeInTheDocument();
    expect(within(cards[0]).getByText(/còn 27 ngày$/)).toBeInTheDocument();
    expect(within(cards[0]).getByRole("img", { name: "Kết quả thử Linh Lan Dress · Kem" })).toBeInTheDocument();
    expect(within(cards[1]).getByText(t.kind.VIDEO)).toBeInTheDocument();
    expect(within(cards[1]).getByText(/còn 1 ngày$/)).toBeInTheDocument();
    expect(within(cards[1]).getByLabelText("Video thử đồ Linh Lan Dress · Kem")).toHaveAttribute(
      "src",
      "http://media.test/v.mp4",
    );
    // No single-result delete (ADR 0029 D10).
    expect(results.queryByRole("button", { name: /Xóa/ })).not.toBeInTheDocument();

    const pages = within(screen.getByRole("navigation", { name: t.pagination }));
    expect(pages.getByText("Trang 1/3")).toBeInTheDocument();
    expect(pages.getByRole("link", { name: t.next })).toHaveAttribute("href", "/account/try-on?page=2");
    expect(screen.getByText(/tự xóa sau 30 ngày/)).toBeInTheDocument();
    expect(screen.getByText("Hôm nay còn 4/5 lượt ảnh · 2/2 video")).toBeInTheDocument();
  });

  it("adds a result to the cart in the size it was tried in, or another", async () => {
    let put: unknown = null;
    show({
      [`PUT /cart/items/${LINH_LAN_KEM}`]: (call: { body: unknown }) => {
        put = call.body;
        return json(200, { items: [], subtotal: 0 });
      },
    });
    const [card] = await screen.findAllByRole("article");
    fireEvent.click(await within(card).findByRole("button", { name: t.addToCart }));
    const size = await within(card).findByRole("combobox", { name: "Size Linh Lan Dress" });
    expect(size).toHaveValue(LINH_LAN_KEM);
    fireEvent.click(within(card).getByRole("button", { name: vi_.sizeChoice.confirm }));
    expect(await within(card).findByText(vi_.sizeChoice.addedOne)).toBeInTheDocument();
    expect(put).toMatchObject({ quantity: 1 });
    expect(within(card).getByRole("link", { name: vi_.sizeChoice.viewCart })).toHaveAttribute("href", "/cart");
  });

  it("deletes a photo only after the confirmation, with the results made from it", async () => {
    const core = show({ [route("DELETE", `/tryon/photos/${PHOTO_ID}`)]: () => json(204) });
    const photos = within(await screen.findByRole("region", { name: t.photos }));
    fireEvent.click(await photos.findByRole("button", { name: "Xóa ảnh 1" }));
    const confirm = within(await screen.findByRole("dialog", { name: vi_.tryon.photos.deleteTitle }));
    expect(confirm.getByText(vi_.tryon.photos.deleteText)).toBeInTheDocument();
    expect(core.count(route("DELETE", `/tryon/photos/${PHOTO_ID}`))).toBe(0);

    fireEvent.click(confirm.getByRole("button", { name: vi_.tryon.photos.deleteConfirm }));
    await waitFor(() => expect(core.count(route("DELETE", `/tryon/photos/${PHOTO_ID}`))).toBe(1));
    expect(await photos.findByText(t.noPhotos)).toBeInTheDocument();
    // The history is read again: the results of that photo are gone.
    await waitFor(() => expect(core.count(route("GET", "/tryon/history?page=1"))).toBe(2));
  });

  it("says when nothing was tried on yet", async () => {
    show({ [route("GET", "/tryon/history?page=1")]: () => json(200, page([])) });
    expect(await screen.findByText(t.empty)).toBeInTheDocument();
  });

  it("is a Customer's only", async () => {
    renderApp(withTryOn(<MyTryOn page={1} />), fakeCore(signedInRoutes({ ...VERIFIED, role: "STAFF" })));
    expect(await screen.findByText(vi_.errors.FORBIDDEN)).toBeInTheDocument();
  });
});
