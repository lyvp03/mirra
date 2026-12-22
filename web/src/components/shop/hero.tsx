"use client";

import { Pause, Play } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useRef, useState } from "react";

import { Button } from "@/components/ui/button";

import { CatalogLink } from "./catalog-link";

/** The lookbook film of the home page (ADR 0044): served by the web itself, from `public/hero`. */
export const HERO_VIDEO = "/hero/lookbook.mp4";
export const HERO_POSTER = "/hero/lookbook-poster.jpg";

/** S01's hero: the words on the left, a silent lookbook film on the right. */
export function Hero() {
  const t = useTranslations("home.hero");
  const video = useRef<HTMLVideoElement>(null);
  // The film may start before React hydrates; read where it really is once mounted.
  const [paused, setPaused] = useState(true);

  useEffect(() => {
    const film = video.current;
    if (!film) return;
    // React does not always write `muted` into the HTML, and browsers only autoplay muted films.
    film.muted = true;
    setPaused(film.paused);
  }, []);

  const toggle = () => {
    const film = video.current;
    if (!film) return;
    if (paused) void film.play().catch(() => setPaused(true));
    else film.pause();
  };

  // The film is 720p made from a 480p source: it stays at its own 16:9 in the right column, so
  // it is never stretched across the whole page, and its pink backdrop melts into `bg-blush`.
  return (
    <section className="-mx-4 flex flex-col bg-blush md:-mx-9 md:grid md:grid-cols-[2fr_3fr]">
      <div className="relative aspect-video md:order-2">
        <video
          ref={video}
          src={HERO_VIDEO}
          poster={HERO_POSTER}
          autoPlay
          muted
          loop
          playsInline
          preload="auto"
          aria-hidden
          tabIndex={-1}
          onPlay={() => setPaused(false)}
          onPause={() => setPaused(true)}
          className="absolute inset-0 size-full object-cover"
        />
        {/* Hides the seam where the film's backdrop meets the column of words. */}
        <div
          aria-hidden
          className="absolute inset-y-0 left-0 hidden w-1/3 bg-linear-to-r from-blush to-transparent md:block"
        />
        <button
          type="button"
          onClick={toggle}
          aria-label={paused ? t("play") : t("pause")}
          className="absolute right-3 bottom-3 grid size-11 place-items-center bg-background/80 text-wine hover:bg-background md:right-9 md:bottom-9"
        >
          {paused ? <Play aria-hidden className="size-4" /> : <Pause aria-hidden className="size-4" />}
        </button>
      </div>
      <div className="flex flex-col items-start justify-center gap-8 px-4 py-10 md:order-1 md:px-9">
        <h1 className="font-display text-display-mobile text-wine italic md:text-display">{t("title")}</h1>
        <Button
          asChild
          variant="outline"
          className="border-wine bg-transparent text-small tracking-widest text-wine uppercase hover:bg-wine hover:text-white"
        >
          <CatalogLink href="/products">{t("action")}</CatalogLink>
        </Button>
      </div>
    </section>
  );
}
