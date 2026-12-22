// S01 hero (ADR 0044): a silent lookbook film that loops, with a button that pauses and plays it.
import { fireEvent, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { fakeCore, GUEST_ROUTES } from "@/test/core";
import { renderApp } from "@/test/render";

import en from "../../../messages/en.json";
import vi_ from "../../../messages/vi.json";
import { Hero, HERO_POSTER, HERO_VIDEO } from "./hero";

// jsdom has no media playback: play and pause only report the event a browser would.
const play = vi
  .spyOn(HTMLMediaElement.prototype, "play")
  .mockImplementation(function (this: HTMLMediaElement) {
    this.dispatchEvent(new Event("play"));
    return Promise.resolve();
  });
const pause = vi
  .spyOn(HTMLMediaElement.prototype, "pause")
  .mockImplementation(function (this: HTMLMediaElement) {
    this.dispatchEvent(new Event("pause"));
  });

afterEach(() => {
  play.mockClear();
  pause.mockClear();
});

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

  it("names its button after what a click will do, and the click does it", () => {
    const { container } = renderApp(<Hero />, fakeCore(GUEST_ROUTES));
    const video = film(container);

    // jsdom never starts the film, so the hero reports it as paused.
    fireEvent.click(screen.getByRole("button", { name: vi_.home.hero.play }));
    expect(play).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByRole("button", { name: vi_.home.hero.pause }));
    expect(pause).toHaveBeenCalledTimes(1);
    expect(screen.getByRole("button", { name: vi_.home.hero.play })).toBeVisible();

    // A film the browser starts by itself (autoplay) turns the button into "pause".
    fireEvent.play(video);
    expect(screen.getByRole("button", { name: vi_.home.hero.pause })).toBeVisible();
  });

  it("speaks English too", () => {
    renderApp(<Hero />, fakeCore(GUEST_ROUTES), "en");
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(en.home.hero.title);
    expect(screen.getByRole("button", { name: en.home.hero.play })).toBeVisible();
  });
});
