"use client";

import { Pause, Play } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useRef, useState } from "react";

import { Button } from "@/components/ui/button";

import { CatalogLink } from "./catalog-link";

/** The lookbook film of the home page (ADR 0044): served by the web itself, from `public/hero`. */
export const HERO_VIDEO = "/hero/lookbook.mp4";
export const HERO_POSTER = "/hero/lookbook-poster.jpg";

/** S01's hero: a silent lookbook film of three models side by side, the words over its centre. */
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

  // The film is a triptych of the three models side by side (1944x720, made from 480p clips): each
  // panel is shown near its real size. Phones see its middle panel, the words always sit at the
  // bottom centre, over the middle model's black dress and a soft shade.
  return (
    <section className="relative -mx-4 bg-blush md:-mx-9">
      <div className="relative aspect-[4/5] sm:aspect-video md:aspect-[27/10]">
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
        <div
          aria-hidden
          className="absolute inset-x-0 bottom-0 h-3/5 bg-linear-to-t from-foreground/55 via-foreground/20 to-transparent"
        />
        <div className="absolute inset-x-0 bottom-0 flex flex-col items-center gap-5 px-4 pb-10 text-center text-ivory text-shadow-md text-shadow-foreground/35 md:pb-12">
          <div>
            <p className="font-serif text-small tracking-[0.35em] uppercase lining-nums">{t("season")}</p>
            <h1 className="font-script text-display-mobile md:text-display">{t("title")}</h1>
          </div>
          <Button
            asChild
            variant="outline"
            className="border-ivory bg-transparent font-serif text-small tracking-[0.3em] text-ivory uppercase hover:bg-ivory hover:text-foreground"
          >
            <CatalogLink href="/products">{t("action")}</CatalogLink>
          </Button>
        </div>
        <button
          type="button"
          onClick={toggle}
          aria-label={paused ? t("play") : t("pause")}
          className="absolute right-3 bottom-3 grid size-11 place-items-center bg-background/80 text-foreground hover:bg-background md:right-9 md:bottom-9"
        >
          {paused ? <Play aria-hidden className="size-4" /> : <Pause aria-hidden className="size-4" />}
        </button>
      </div>
    </section>
  );
}
