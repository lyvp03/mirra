// C9 WADM-06: the reviews of S04 (UC11; plan C9 section 5, D13, D15): the rating by the name
// leading to the block, the first page as the server read it, "Xem thêm đánh giá", the fallback
// when the server could not read them; and the "Đánh giá" section of A04 (UC11.2, D14) that hides
// and shows a review. Against a fake core-api.
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { ReviewsSection } from "@/components/admin/product-reviews";
import { STAFF } from "@/test/admin";
import { adminReview, pageOf, review } from "@/test/administration";
import { fakeCore, GUEST_ROUTES, json, signedInRoutes } from "@/test/core";
import { stockedProduct } from "@/test/products";
import { renderApp } from "@/test/render";
import { watchScrolling } from "@/test/scroll";

import vi_ from "../../../messages/vi.json";
import { ProductReviews, RatingSummary } from "./product-reviews";

vi.mock("next/navigation", () => ({
  usePathname: () => "/products/linh-lan-dress",
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
}));

const t = vi_.reviews;
const SLUG = "linh-lan-dress";
const scrolled = watchScrolling();
const PAGE_2 = `GET /products/${SLUG}/reviews?page=2&page_size=5`;

describe("the reviews of S04 (C9 WADM-06)", () => {
  it("puts the stars, the average and the count by the name, leading to the reviews", () => {
    renderApp(<RatingSummary average={4.8} count={32} />, fakeCore(GUEST_ROUTES));

    const link = screen.getByRole("link", { name: /4,8/ });
    expect(link).toHaveAttribute("href", "#danh-gia");
    expect(link).toHaveAccessibleName("Đánh giá 4,8 trên 5 sao, 32 đánh giá. Xem các đánh giá");
    expect(link).toHaveTextContent("4,832 đánh giá");
  });

  it("shows nothing by the name without reviews", () => {
    const { container } = renderApp(<RatingSummary average={null} count={0} />, fakeCore(GUEST_ROUTES));
    expect(container).toBeEmptyDOMElement();
  });

  it("shows the first page, then reads more until every review is shown", async () => {
    const core = fakeCore({
      ...GUEST_ROUTES,
      [PAGE_2]: () => json(200, pageOf([review({ author: "Lan P.", rating: 3, content: null })], 2, 5, 6)),
    });
    const first = pageOf(
      Array.from({ length: 5 }, (_, index) => review({ author: `Khách ${index + 1}.` })),
      1,
      5,
      6,
    );
    renderApp(<ProductReviews slug={SLUG} average={4.7} count={6} first={first} />, core);

    const block = screen.getByRole("region", { name: t.title });
    expect(block).toHaveAttribute("id", "danh-gia");
    expect(block).toHaveTextContent("4,7 / 5");
    expect(block).toHaveTextContent(t.fromBuyers.replace("{count}", "6"));
    expect(within(block).getAllByRole("article")).toHaveLength(5);
    expect(within(block).getAllByRole("article")[0]).toHaveTextContent("Khách 1.");
    expect(within(block).getAllByRole("article")[0]).toHaveTextContent("Size M · Kem · 04/12/2026");
    expect(within(block).getAllByRole("article")[0]).toHaveTextContent("5/5 sao");

    fireEvent.click(within(block).getByRole("button", { name: t.more }));
    expect(await within(block).findByText("Lan P.")).toBeInTheDocument();
    expect(within(block).getAllByRole("article")).toHaveLength(6);
    expect(within(block).queryByRole("button", { name: t.more })).not.toBeInTheDocument();
    expect(core.count(PAGE_2)).toBe(1);

    // Collapsing goes back to the first page; reading more again fetches the next page again.
    expect(within(block).queryByRole("button", { name: t.less })).toBeInTheDocument();
    fireEvent.click(within(block).getByRole("button", { name: t.less }));
    expect(within(block).getAllByRole("article")).toHaveLength(5);
    expect(within(block).queryByRole("button", { name: t.less })).not.toBeInTheDocument();
    expect(within(block).getByRole("button", { name: t.more })).toBeInTheDocument();
    expect(scrolled()).toEqual([block]);
  });

  it("offers to load the reviews when the server could not read them", async () => {
    const core = fakeCore({
      ...GUEST_ROUTES,
      [`GET /products/${SLUG}/reviews?page=1&page_size=5`]: () => json(200, pageOf([review()], 1, 5, 1)),
    });
    renderApp(<ProductReviews slug={SLUG} average={5} count={1} first={null} />, core);

    expect(screen.getByText(t.unavailable)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: t.load }));
    expect(await screen.findByText("Thu H.")).toBeInTheDocument();
    expect(screen.queryByText(t.unavailable)).not.toBeInTheDocument();
  });

  it("says when there is no review yet, and who may write one", () => {
    renderApp(<ProductReviews slug={SLUG} average={null} count={0} first={pageOf([], 1, 5, 0)} />, fakeCore(GUEST_ROUTES));

    expect(screen.getByText(t.none)).toBeInTheDocument();
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
  });
});

describe("the reviews tab of A04 (C9 WADM-06)", () => {
  const a = vi_.admin.reviews;
  const product = stockedProduct();
  const list = (hidden?: boolean) =>
    `GET /admin/reviews?product_id=${product.id}&page=1&page_size=20${hidden === undefined ? "" : `&hidden=${hidden}`}`;

  it("lists every review and hides one, which then reads as hidden", async () => {
    let hidden = false;
    const core = fakeCore({
      ...signedInRoutes(STAFF),
      [list()]: () => json(200, pageOf([adminReview({ hidden })])),
      [list(true)]: () => json(200, pageOf([])),
      [`PATCH /admin/reviews/${adminReview().order_id}/${adminReview().variant_id}`]: ({ body }) => {
        hidden = (body as { hidden: boolean }).hidden;
        return json(200, adminReview({ hidden }));
      },
    });
    renderApp(<ReviewsSection product={product} />, core);

    const table = await screen.findByRole("table", { name: a.table });
    const row = within(table).getAllByRole("row")[1];
    expect(row).toHaveTextContent("Đẹp, giao nhanh.");
    expect(row).toHaveTextContent("thuha.ng@gmail.com");
    expect(within(row).getByRole("link", { name: "2612030007" })).toHaveAttribute(
      "href",
      `/admin/orders/${adminReview().order_id}`,
    );
    expect(row).toHaveTextContent(a.visible);

    fireEvent.click(within(row).getByRole("button", { name: a.hideOf.replace("{name}", "Nguyễn Thu Hà") }));
    expect(await within(table).findByRole("button", { name: a.showOf.replace("{name}", "Nguyễn Thu Hà") })).toBeInTheDocument();
    expect(core.calls.find((call) => call.route.startsWith("PATCH"))?.body).toEqual({ hidden: true });
    expect(within(table).getAllByRole("row")[1]).toHaveTextContent(a.hidden);

    fireEvent.click(screen.getByRole("button", { name: a.filters.hidden }));
    expect(await screen.findByText(a.emptyFiltered)).toBeInTheDocument();
    await waitFor(() => expect(core.count(list(true))).toBe(1));
  });
});
