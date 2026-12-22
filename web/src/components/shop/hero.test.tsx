// S01 hero (ADR 0044): a silent lookbook film that loops, with no control over it.
import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { fakeCore, GUEST_ROUTES } from "@/test/core";
import { renderApp } from "@/test/render";

import en from "../../../messages/en.json";
import vi_ from "../../../messages/vi.json";
import { Hero, HERO_POSTER, HERO_VIDEO } from "./hero";

const film = (container: HTMLElement) => container.querySelector("video")!;

describe("the home page's hero", () => {
  it("plays the lookbook film silently, in a loop, inline, with a poster", () => {
    const { container } = renderApp(<Hero />, fakeCore(GUEST_ROUTES));
    const video = film(container);
    expect(video.getAttribute("src")).toBe(HERO_VIDEO);
    expect(video.getAttribute("poster")).toBe(HERO_POSTER);
    expect(video.autoplay).toBe(true);
    expect(video.muted).toBe(true);
    expect(video.loop).toBe(true);
    expect(video.hasAttribute("playsinline")).toBe(true);
    // Decoration: the words beside it say everything.
    expect(video.getAttribute("aria-hidden")).toBe("true");
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(vi_.home.hero.title);
    expect(screen.getByRole("link", { name: vi_.home.hero.action })).toHaveAttribute(
      "href",
      "/products",
    );
  });

  it("has no button over the film: the visitor cannot pause it", () => {
    renderApp(<Hero />, fakeCore(GUEST_ROUTES));
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("speaks English too", () => {
    renderApp(<Hero />, fakeCore(GUEST_ROUTES), "en");
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(en.home.hero.title);
    expect(screen.getByRole("link", { name: en.home.hero.action })).toBeVisible();
  });
});
