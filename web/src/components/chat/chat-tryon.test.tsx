// WTRY-05: try-on from the chat cards (plan C10 rule 16, D5, D14): "Thử đồ" and "Thử cả set"
// for a verified Customer only, and an `open_tryon` card that opens the box once, live only.
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { outfitCardSchema, productsCardSchema } from "@/lib/chat/schemas";
import { productBySlug } from "@/test/catalog";
import { CUSTOMER, fakeCore, GUEST_ROUTES, signedInRoutes } from "@/test/core";
import { renderApp } from "@/test/render";
import { route, tryOnRoutes, withTryOn } from "@/test/tryon";

import vi_ from "../../../messages/vi.json";
import { OutfitCardView } from "./outfit-card";
import { ProductsCardView } from "./products-card";

vi.mock("next/navigation", () => ({
  usePathname: () => "/",
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
}));

const linhLan = productBySlug("linh-lan-dress");
const blouse = productBySlug("suong-blouse");
const skirt = productBySlug("mai-pleated-skirt");

const productsCard = (action: string | undefined, tryOn = true) =>
  productsCardSchema.parse({
    type: "products",
    ...(action ? { action } : {}),
    items: [
      {
        product_id: linhLan.id,
        slug: "linh-lan-dress",
        name: "Linh Lan Dress",
        thumbnail_url: "",
        price: 995_000,
        sale_price: null,
        in_stock: true,
        ...(tryOn ? { try_on_enabled: true } : {}),
      },
    ],
  });

const outfit = (skirtTryOn = true) =>
  outfitCardSchema.parse({
    type: "outfit",
    outfit_id: "00000000-0000-4000-8000-000000000088",
    sets: [
      {
        index: 1,
        reason: "Hợp đi làm.",
        items: [
          {
            variant_id: blouse.variants.find((v) => v.size === "M")!.id,
            product_slug: "suong-blouse",
            name: "Suong Blouse",
            color: "Kem",
            price: 445_000,
            image_url: "",
            in_stock: true,
            try_on_enabled: true,
          },
          {
            variant_id: skirt.variants[0].id,
            product_slug: "mai-pleated-skirt",
            name: "Mai Pleated Skirt",
            color: skirt.variants[0].color,
            price: 595_000,
            image_url: "",
            in_stock: true,
            try_on_enabled: skirtTryOn,
          },
        ],
      },
    ],
  });

const boxTitle = vi_.tryon.box.photoTitle;

describe("try-on from the chat cards (WTRY-05)", () => {
  it("reads cards saved before the fields existed: not tried on, just viewed", () => {
    const card = productsCard(undefined, false);
    expect(card.action).toBe("view");
    expect(card.items[0].try_on_enabled).toBe(false);
    expect(productsCardSchema.parse({ ...card, action: "dance" }).action).toBe("view");
  });

  it("offers 'Thử đồ' to a verified Customer, on products that can be tried on", async () => {
    renderApp(
      withTryOn(<ProductsCardView card={productsCard("view")} onLeave={() => {}} />),
      fakeCore(tryOnRoutes()),
    );
    fireEvent.click(await screen.findByRole("button", { name: "Thử đồ Linh Lan Dress" }));
    expect(await screen.findByRole("dialog", { name: boxTitle })).toBeInTheDocument();
  });

  it.each([
    ["a guest", GUEST_ROUTES],
    ["an unverified Customer", signedInRoutes(CUSTOMER)],
  ])("offers nothing to %s", async (_who, routes) => {
    renderApp(
      withTryOn(<ProductsCardView card={productsCard("open_tryon")} onLeave={() => {}} live />),
      fakeCore(routes),
    );
    await screen.findByRole("region", { name: vi_.chat.card.title });
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(screen.queryByRole("button", { name: /Thử đồ/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("opens the box once for a live open_tryon card, never for one read back", async () => {
    const card = productsCard("open_tryon");
    const core = fakeCore(tryOnRoutes());
    const first = renderApp(withTryOn(<ProductsCardView card={card} onLeave={() => {}} live />), core);
    const dialog = await screen.findByRole("dialog", { name: boxTitle });
    fireEvent.click(within(dialog).getByRole("button", { name: vi_.tryon.box.close }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    first.unmount();

    // The same card shown again (the panel reopened): not twice.
    renderApp(withTryOn(<ProductsCardView card={card} onLeave={() => {}} live />), fakeCore(tryOnRoutes()));
    await screen.findByRole("button", { name: "Thử đồ Linh Lan Dress" });
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("does not open the box for a card of the history", async () => {
    renderApp(
      withTryOn(<ProductsCardView card={productsCard("open_tryon")} onLeave={() => {}} />),
      fakeCore(tryOnRoutes()),
    );
    await screen.findByRole("button", { name: "Thử đồ Linh Lan Dress" });
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("'Thử cả set' sends both variants as one SET_IMAGE", async () => {
    const core = fakeCore(
      tryOnRoutes({
        [route("POST", "/tryon/jobs")]: () =>
          new Response(JSON.stringify({ code: "INVALID_SET", status: 422 }), { status: 422 }),
      }),
    );
    renderApp(withTryOn(<OutfitCardView card={outfit()} onLeave={() => {}} />), core);
    fireEvent.click(await screen.findByRole("button", { name: vi_.chat.outfit.tryAll }));
    const dialog = within(await screen.findByRole("dialog", { name: boxTitle }));
    fireEvent.click(await dialog.findByRole("radio", { name: "Chọn ảnh 1" }));
    fireEvent.click(dialog.getByRole("button", { name: vi_.tryon.run.startSet }));
    expect(await dialog.findByText(vi_.errors.INVALID_SET)).toBeInTheDocument();
    const body = core.calls.find((call) => call.route === route("POST", "/tryon/jobs"))!.body as {
      kind: string;
      variant_ids: string[];
    };
    expect(body.kind).toBe("SET_IMAGE");
    expect(body.variant_ids).toHaveLength(2);
  });

  it("offers no 'Thử cả set' when an item cannot be tried on", async () => {
    renderApp(withTryOn(<OutfitCardView card={outfit(false)} onLeave={() => {}} />), fakeCore(tryOnRoutes()));
    await screen.findByRole("button", { name: vi_.chat.outfit.addAll });
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(screen.queryByRole("button", { name: vi_.chat.outfit.tryAll })).not.toBeInTheDocument();
  });
});
