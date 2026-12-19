// The gallery: a swipe strip on mobile, one large photo with arrows and thumbnails from 768 px.
import { fireEvent, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { fakeCore, GUEST_ROUTES } from "@/test/core";
import { productBySlug } from "@/test/catalog";
import { renderApp } from "@/test/render";

import { Gallery } from "./gallery";

const product = productBySlug("linh-lan-dress");
const images = product.images.filter((image) => image.color === product.images[0].color);

function show(list = images) {
  return renderApp(<Gallery images={list} name="Linh Lan Dress" />, fakeCore(GUEST_ROUTES));
}

// jsdom ignores CSS, so both blocks are in the page: the large photo is the one the arrows sit on.
const previous = () => screen.getByRole("button", { name: "Ảnh trước" });
const next = () => screen.getByRole("button", { name: "Ảnh sau" });
const large = () => within(previous().parentElement!).getByRole("img");
const thumbnails = () =>
  within(screen.getAllByRole("list").find((list) => list.className.includes("mt-2"))!).getAllByRole(
    "button",
  );

describe("gallery", () => {
  it("shows the first photo large, with its arrow back disabled", () => {
    show();

    expect(images.length).toBeGreaterThan(1);
    expect(large()).toHaveAttribute("src", images[0].url);
    expect(previous()).toBeDisabled();
    expect(next()).toBeEnabled();
    expect(thumbnails()).toHaveLength(images.length);
    expect(thumbnails()[0]).toHaveAttribute("aria-current", "true");
  });

  it("changes the large photo with the arrows, which stop at both ends", () => {
    show();

    for (let index = 1; index < images.length; index += 1) {
      fireEvent.click(next());
      expect(large()).toHaveAttribute("src", images[index].url);
    }
    expect(next()).toBeDisabled();
    expect(previous()).toBeEnabled();

    fireEvent.click(previous());
    expect(large()).toHaveAttribute("src", images[images.length - 2].url);
    expect(next()).toBeEnabled();
  });

  it("changes the large photo with a thumbnail", () => {
    show();
    const last = images.length - 1;

    fireEvent.click(thumbnails()[last]);

    expect(large()).toHaveAttribute("src", images[last].url);
    expect(thumbnails()[last]).toHaveAttribute("aria-current", "true");
    expect(thumbnails()[0]).not.toHaveAttribute("aria-current");
    expect(next()).toBeDisabled();
  });

  it("has no arrows or thumbnails for a single photo", () => {
    show(images.slice(0, 1));

    expect(screen.queryByRole("button", { name: "Ảnh sau" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Xem ảnh 1" })).not.toBeInTheDocument();
  });
});
