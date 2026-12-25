"use client";

// S22 (UC33; plan C10 rules 11–15, ADR 0029 D3 and D4): the camera is asked for first, then
// the session is opened, so a pending permission prompt never uses the day's session. The timer
// starts at the first generated second; the page ends the session at `max_seconds` (or the
// wall clock + 5 s). A failed connect, or no second within 5 s, ends the session with 0 and
// tries once more. Leaving the page ends it with a `keepalive` request carrying the Bearer.
// Once over, the box keeps the last try-on frame under its message rather than going dark.
import { useQueryClient } from "@tanstack/react-query";
import { Camera } from "lucide-react";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useRef, useState } from "react";

import { SizeChoice } from "@/components/cart/size-choice";
import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { ApiError, errorMessage } from "@/lib/api";
import { useSession } from "@/lib/auth/context";
import { useTryOnApi } from "@/lib/tryon/api";
import { cameraProblem, facesCustomer, openCamera } from "@/lib/tryon/camera";
import { useTryOn, type TryOnItem } from "@/lib/tryon/context";
import {
  canonicalVariant,
  tryOnKey,
  useGarments,
  useWebcamAvailability,
} from "@/lib/tryon/queries";
import {
  connectRealtime,
  preloadRealtime,
  type RealtimeConnection,
} from "@/lib/tryon/realtime";
import type { WebcamSession } from "@/lib/tryon/schemas";
import { cn } from "@/lib/utils";

import { GarmentList } from "./photo-tryon";
import { useRequireConsent } from "./refusal";

/** No generated second this long after connecting: the connection failed (rule 12). */
export const FIRST_TICK_MS = 5_000;
/**
 * iKawn first allocates a stream, takes the garment picture and warms up; its own SDK waits far
 * longer for that than Decart needs (ADR 0033).
 */
export const IKAWN_FIRST_TICK_MS = 60_000;
/**
 * Mirra's own GPU (ADR 0040): opening the session already waited for a cold start, and the first
 * chunk follows in about 2 s; more when the machine has only just loaded the model.
 */
export const SELFHOST_FIRST_TICK_MS = 20_000;
/**
 * Mirra's own GPU, before its socket opens: Modal can stop the container that opened the session
 * as it answers, and the socket then waits for the next container to load the model (ADR 0040,
 * 2026-12-25), as long as a cold start. The stream token lives 120 s past the session's seconds.
 */
export const SELFHOST_CONNECT_MS = 120_000;
/**
 * The progress bar's length for Mirra's own GPU: a cold start takes 26 to 28 s since the prompt
 * cache (ADR 0040, 2026-12-25). The text names no duration, so a slower start only fills the bar.
 */
const SELFHOST_WARM_UP_S = 60;
const IKAWN_WARM_UP_S = 20;

/** How long the page waits for the first second of the try-on before it calls the connect failed. */
/** Settles once `element` has a frame of the stream just given to it. */
export function firstFrame(element: HTMLVideoElement): Promise<void> {
  return new Promise((resolve) => {
    element.addEventListener("loadeddata", () => resolve(), { once: true });
  });
}

export const firstTickMs = (provider: string) =>
  provider === "ikawn"
    ? IKAWN_FIRST_TICK_MS
    : provider === "selfhost"
      ? SELFHOST_FIRST_TICK_MS
      : FIRST_TICK_MS;
/** How long the provider's connect may take; the first-second wait starts once it is open. */
export const connectMs = (provider: string) =>
  provider === "selfhost" ? SELFHOST_CONNECT_MS : firstTickMs(provider);
/** Categories worn below the waist, or down to it: the camera must see the legs (`slot`). */
const FULL_BODY = new Set(["BOTTOM", "ONE_PIECE"]);
/** The page's own cut-off after `max_seconds`, should the provider not stop. */
export const WALL_GRACE_MS = 5_000;

type Phase =
  | { name: "intro" }
  | { name: "camera" }
  | { name: "denied" }
  | { name: "missing" }
  | { name: "dark" }
  | { name: "lost" }
  | { name: "opening" }
  | { name: "live"; remaining: number }
  | { name: "ended" }
  | { name: "error"; error: unknown };

/**
 * The picture on screen as a JPEG data URL, kept in the box once the session has ended instead of
 * an empty dark box; never sent anywhere. Null when the element has no frame to give.
 */
export function stillOf(element: HTMLVideoElement | null): string | null {
  if (!element?.videoWidth || !element.videoHeight) return null;
  try {
    const canvas = document.createElement("canvas");
    canvas.width = element.videoWidth;
    canvas.height = element.videoHeight;
    const context = canvas.getContext("2d");
    if (!context) return null;
    context.drawImage(element, 0, 0, canvas.width, canvas.height);
    return canvas.toDataURL("image/jpeg", 0.85);
  } catch {
    return null; // a tainted or unavailable frame: the box shows its message only
  }
}

function clock(seconds: number): string {
  const safe = Math.max(0, Math.ceil(seconds));
  return `${String(Math.floor(safe / 60)).padStart(2, "0")}:${String(safe % 60).padStart(2, "0")}`;
}

export function WebcamView({ items, onPhoto }: { items: TryOnItem[]; onPhoto: () => void }) {
  const t = useTranslations("tryon.webcam");
  const box = useTranslations("tryon.box");
  const errors = useTranslations("errors");
  const api = useTryOnApi();
  const client = useQueryClient();
  const { user } = useSession();
  const requireConsent = useRequireConsent();
  const slots = useTryOn()?.slots;
  const { pending, error, garments, refetch } = useGarments(items);
  const availability = useWebcamAvailability();
  // The provider's client is fetched while the customer still reads the box.
  const preload = availability.data?.available ? availability.data.provider : null;
  useEffect(() => preloadRealtime(preload), [preload]);
  // A cold self-hosted GPU starts while the customer reads the box (ADR 0040, option C); the
  // server warms at most once every 2 minutes per customer and only with a session left.
  const warmed = useRef(false);
  useEffect(() => {
    if (preload !== "selfhost" || warmed.current) return;
    warmed.current = true; // once per opening of the box
    void api.warmWebcam().catch(() => {});
  }, [preload, api]);
  const [colors, setColors] = useState<Record<number, string>>({});
  const [phase, setPhase] = useState<Phase>({ name: "intro" });
  const [shots, setShots] = useState(0);
  const [shotProblem, setShotProblem] = useState<unknown>(null);
  const [adding, setAdding] = useState(false);
  const video = useRef<HTMLVideoElement>(null);
  const preview = useRef<HTMLVideoElement>(null);
  // Mirra's own GPU gets the camera as in a mirror (`canvasGrabber`): its preview is turned too.
  const [mirrored, setMirrored] = useState(false);
  // The try-on stream has a frame on screen; until then the camera stays in the box.
  const [painted, setPainted] = useState(false);
  // The same, for `finish`, which keeps that frame once the stream stops.
  const onScreen = useRef(false);
  // The last try-on frame, shown in the box after the session instead of an empty dark box.
  const [still, setStill] = useState<string | null>(null);
  const camera = useRef<MediaStream | null>(null);
  /** The camera went away by itself: what ends later says so, not that the connection failed. */
  const gone = useRef(false);
  const connection = useRef<RealtimeConnection | null>(null);
  const session = useRef<WebcamSession | null>(null);
  const used = useRef(0);
  const ended = useRef(true);
  const timers = useRef<ReturnType<typeof setTimeout>[]>([]);
  const mounted = useRef(true);

  const clearTimers = () => {
    timers.current.forEach(clearTimeout);
    timers.current = [];
  };
  const stopCamera = () => {
    camera.current?.getTracks().forEach((track) => track.stop());
    camera.current = null;
  };
  const show = useCallback((next: Phase) => {
    if (mounted.current) setPhase(next);
  }, []);
  const paint = (shown: boolean) => {
    onScreen.current = shown;
    if (mounted.current) setPainted(shown);
  };

  /** Ends the open session: the provider, the camera, then `/end` with the seconds used. */
  const finish = useCallback(
    (keepalive = false) => {
      if (ended.current) return;
      ended.current = true;
      clearTimers();
      // The try-on stays in the box as a still: a stopped stream would leave it dark.
      if (onScreen.current && mounted.current) setStill(stillOf(video.current));
      connection.current?.stop();
      connection.current = null;
      stopCamera();
      const open = session.current;
      if (open) {
        api.endWebcamSession(open.id, used.current, keepalive).then(
          () => {},
          // SESSION_NOT_OPEN: the sweeper was first; anything else the sweeper settles too.
          () => {},
        );
        void client.invalidateQueries({ queryKey: tryOnKey(user?.id, "webcam") });
        void client.invalidateQueries({ queryKey: tryOnKey(user?.id, "history") });
      }
      show({ name: "ended" });
    },
    [api, client, user?.id, show],
  );

  // Leaving the page, or closing the box, ends the session (D4).
  useEffect(() => {
    mounted.current = true;
    const leave = () => finish(true);
    window.addEventListener("pagehide", leave);
    return () => {
      mounted.current = false;
      window.removeEventListener("pagehide", leave);
      finish(true);
    };
  }, [finish]);

  if (pending) {
    return (
      <p role="status" className="py-8 text-center text-small text-muted">
        {box("loading")}
      </p>
    );
  }
  if (error) {
    return (
      <div className="flex flex-col items-start gap-3">
        <Banner tone="danger">{errorMessage(errors, error)}</Banner>
        <Button variant="outline" size="sm" onClick={refetch}>
          {box("retry")}
        </Button>
      </div>
    );
  }

  const colorOf = (index: number) => colors[index] ?? garments[index].initial;
  const variants = garments.map((garment, index) => {
    const color = colorOf(index);
    return color ? canonicalVariant(garment.product, color) : null;
  });
  const untriable = variants.some((variant) => variant === null);
  const today = availability.data;
  const blocked = today ? !today.available : false;
  const seconds = today?.session_seconds;
  // iKawn shows its first frame 15 to 25 s after the start (ADR 0033); Mirra's own GPU may be
  // loading its model for about half a minute (ADR 0040).
  const slowStart = today?.provider === "ikawn" || today?.provider === "selfhost";
  const coldStart = today?.provider === "selfhost";
  const fullBody = garments.some((garment) =>
    FULL_BODY.has(slots?.[garment.product.category] ?? ""),
  );

  async function start() {
    if (untriable) return;
    show({ name: "camera" });
    setStill(null);
    gone.current = false;
    try {
      // D3: the camera before the session.
      // A camera that shows a picture: a black one would be paid for and show nothing.
      camera.current = await openCamera();
    } catch (problem) {
      show({ name: cameraProblem(problem) });
      return;
    }
    // Unplugged, or dropped by its driver: stop() of ours does not raise this event.
    camera.current.getVideoTracks()[0]?.addEventListener("ended", lost, { once: true });
    // The customer sees their own camera while the try-on warms up, not an empty box.
    if (preview.current) preview.current.srcObject = camera.current;
    setMirrored(today?.provider === "selfhost" && facesCustomer(camera.current));
    await open(0, false);
  }

  /**
   * The camera went away while a session was opening or running. Seconds already shown are
   * charged as usual; before the first one the session ends with zero and is not tried again,
   * since there is no camera left to try with.
   */
  function lost() {
    if (!mounted.current || !camera.current) return;
    gone.current = true;
    if (!ended.current && used.current > 0) {
      finish();
      return;
    }
    clearTimers();
    connection.current?.stop();
    connection.current = null;
    const open_ = session.current;
    if (open_ && !ended.current) void api.endWebcamSession(open_.id, 0).catch(() => {});
    ended.current = true;
    session.current = null;
    stopCamera();
    show({ name: "lost" });
  }

  async function open(attempt: number, retried: boolean): Promise<void> {
    show({ name: "opening" });
    paint(false);
    let opened: WebcamSession;
    try {
      opened = await api.openWebcamSession(variants as string[]);
    } catch (refused) {
      if (refused instanceof ApiError && refused.code === "CONSENT_REQUIRED" && !retried) {
        requireConsent(() => void open(attempt, true));
        return;
      }
      stopCamera();
      void availability.refetch();
      show({ name: "error", error: refused });
      return;
    }
    const provider = opened.provider_session;
    session.current = opened;
    used.current = 0;
    ended.current = false;
    if (!provider || !camera.current) {
      await failed(attempt);
      return;
    }
    let ticked = false;
    let failing = false;
    // Given up (no second in time, or a failed connect): what this attempt still delivers is
    // dropped, so a socket that opens late cannot take over the next attempt's box and timers.
    let abandoned = false;
    const fail = () => {
      if (ticked || failing) return;
      failing = true;
      abandoned = true;
      void failed(attempt);
    };
    const connecting = setTimeout(fail, connectMs(provider.provider));
    timers.current.push(connecting);
    try {
      const connected = await connectRealtime(provider, camera.current, {
        onRemoteStream: (stream) => {
          const element = video.current;
          if (abandoned || !element) return;
          element.srcObject = stream;
          // A provider opens its stream before it has a picture: the camera stays until then.
          return firstFrame(element).then(() => {
            if (!abandoned) paint(true);
          });
        },
        onTick: (tick) => {
          if (abandoned || ended.current) return;
          if (!ticked) {
            ticked = true;
            clearTimers();
            // The wall clock, should no tick say the time is up.
            timers.current.push(
              setTimeout(() => finish(), opened.max_seconds * 1000 + WALL_GRACE_MS),
            );
          }
          used.current = Math.min(tick, opened.max_seconds);
          if (tick >= opened.max_seconds) finish();
          else show({ name: "live", remaining: opened.max_seconds - tick });
        },
        onEnded: () => {
          if (abandoned) return;
          if (ticked) finish();
          else fail();
        },
        onError: () => {
          if (!abandoned && !ticked) fail();
        },
      });
      if (abandoned || ended.current) {
        connected.stop(); // given up, or the session ended, while it connected
        return;
      }
      connection.current = connected;
      const firstTick = firstTickMs(provider.provider);
      if (!ticked && connectMs(provider.provider) !== firstTick) {
        // Connected after a wait of its own: the first second now has the usual time.
        clearTimeout(connecting);
        timers.current.push(setTimeout(fail, firstTick));
      }
    } catch {
      fail();
    }
  }

  /** The connection never produced a second: `/end 0`, then one more try (rule 12). */
  async function failed(attempt: number) {
    clearTimers();
    connection.current?.stop();
    connection.current = null;
    const open_ = session.current;
    ended.current = true;
    if (open_) await api.endWebcamSession(open_.id, 0).catch(() => {});
    session.current = null;
    if (!mounted.current) return;
    if (gone.current) {
      show({ name: "lost" });
      return;
    }
    if (attempt === 0 && camera.current) {
      await open(1, true);
      return;
    }
    stopCamera();
    show({ name: "error", error: new ApiError("REALTIME_PROVIDER_ERROR", 502) });
  }

  async function snapshot() {
    const element = video.current;
    const open_ = session.current;
    if (!element || !open_) return;
    setShotProblem(null);
    try {
      const canvas = document.createElement("canvas");
      canvas.width = element.videoWidth || 720;
      canvas.height = element.videoHeight || 900;
      const context = canvas.getContext("2d");
      if (!context) throw new Error("No canvas");
      context.drawImage(element, 0, 0, canvas.width, canvas.height);
      const blob = await new Promise<Blob | null>((resolve) =>
        canvas.toBlob(resolve, "image/jpeg", 0.9),
      );
      if (!blob) throw new Error("No frame");
      await api.saveSnapshot(open_.id, blob);
      setShots((count) => count + 1);
    } catch (problem) {
      setShotProblem(problem instanceof ApiError ? problem : new ApiError("SNAPSHOT_FAILED", 0));
    }
  }

  const live = phase.name === "live" || phase.name === "opening";

  return (
    <div className="flex flex-col gap-4">
      {today ? (
        <p className="text-small">
          {today.has_session_today
            ? t("today", { seconds: today.session_seconds })
            : t("usedToday")}
        </p>
      ) : null}

      <div className="grid gap-6 md:grid-cols-2">
        <div className="flex flex-col gap-4">
          <div className="relative aspect-product bg-foreground">
            <video
              ref={preview}
              autoPlay
              muted
              playsInline
              aria-hidden
              data-preview
              hidden={!live || painted}
              className={cn("size-full object-cover", mirrored && "-scale-x-100")}
            />
            <video
              ref={video}
              autoPlay
              muted
              playsInline
              aria-label={t("videoLabel")}
              hidden={!live}
              className={cn("absolute inset-0 size-full object-cover", !painted && "opacity-0")}
            />
            {phase.name === "live" ? (
              <p
                role="timer"
                aria-live="off"
                className="absolute top-2 left-2 bg-background px-2 py-1 text-caption font-semibold"
              >
                {t("remaining", { time: clock(phase.remaining) })}
              </p>
            ) : null}
            {phase.name === "opening" && !painted ? (
              <div
                role="status"
                className="absolute inset-x-0 bottom-0 flex flex-col gap-2 bg-foreground/75 px-3 py-2 text-center text-caption text-background"
              >
                <p>
                  {coldStart ? t("warmingUpGpu") : slowStart ? t("warmingUp") : t("connecting")}
                </p>
                {slowStart ? (
                  <div aria-hidden className="h-1 bg-background/30">
                    <div
                      className="h-full animate-[warm-up_20s_ease-out_forwards] bg-ai motion-reduce:w-1/2 motion-reduce:animate-none"
                      style={{
                        animationDuration: `${coldStart ? SELFHOST_WARM_UP_S : IKAWN_WARM_UP_S}s`,
                      }}
                    />
                  </div>
                ) : null}
              </div>
            ) : null}
            {phase.name === "ended" ? (
              <>
                {still ? (
                  // A data URL of the page's own canvas: nothing for next/image to optimise.
                  // eslint-disable-next-line @next/next/no-img-element
                  <img
                    src={still}
                    alt={t("lastFrame")}
                    className="absolute inset-0 size-full object-cover"
                  />
                ) : null}
                <p
                  role="status"
                  className="absolute inset-x-0 bottom-0 bg-foreground/75 px-3 py-2 text-center text-caption text-background"
                >
                  {t("ended")}
                </p>
              </>
            ) : null}
          </div>
          {phase.name === "live" ? (
            <div className="grid grid-cols-2 gap-2">
              <Button onClick={() => void snapshot()}>
                <Camera aria-hidden className="size-4" />
                {t("snapshot")}
              </Button>
              <Button variant="outline" onClick={() => finish()}>
                {t("end")}
              </Button>
            </div>
          ) : null}
          <div role="status" className="empty:hidden">
            {shots ? <p className="text-caption text-success">{t("saved", { count: shots })}</p> : null}
          </div>
          {shotProblem ? (
            <Banner tone="danger">
              {shotProblem instanceof ApiError && shotProblem.code === "SNAPSHOT_FAILED"
                ? t("snapshotFailed")
                : errorMessage(errors, shotProblem)}
            </Banner>
          ) : null}
        </div>

        <div className="flex flex-col gap-4">
          <GarmentList
            garments={garments}
            colorOf={colorOf}
            disabled={phase.name !== "intro"}
            onColor={(index, color) => setColors({ ...colors, [index]: color })}
          />
          <section className="flex flex-col gap-1 text-small">
            <h3 className="font-medium">{t("howTitle")}</h3>
            <p className="text-muted">{t("how", { seconds: seconds ?? 20 })}</p>
          </section>
          {fullBody && (live || phase.name === "intro" || phase.name === "camera") ? (
            // Seated at a laptop the camera sees a face and shoulders: a skirt has nowhere to go.
            <p className="bg-info-soft px-4 py-3 text-small text-info">{t("standBack")}</p>
          ) : null}

          {phase.name === "intro" || phase.name === "camera" ? (
            <>
              <p className="text-caption text-muted">{t("permission", { seconds: seconds ?? 20 })}</p>
              <Button
                onClick={() => void start()}
                disabled={blocked || untriable || phase.name === "camera" || availability.isPending}
                aria-busy={phase.name === "camera"}
              >
                {t("start")}
              </Button>
              {today && !today.has_budget ? (
                <Banner tone="info">{t("noBudget")}</Banner>
              ) : null}
              {availability.error ? (
                <Banner tone="danger">{errorMessage(errors, availability.error)}</Banner>
              ) : null}
            </>
          ) : null}

          {phase.name === "dark" || phase.name === "lost" ? (
            <>
              <Banner tone="info">{t(phase.name === "lost" ? "cameraLost" : "noPicture")}</Banner>
              <Button onClick={() => void start()}>{box("retry")}</Button>
            </>
          ) : null}

          {phase.name === "denied" ? (
            <>
              <Banner tone="info">{t("denied")}</Banner>
              <Button onClick={onPhoto}>{t("photo")}</Button>
            </>
          ) : null}

          {phase.name === "missing" ? (
            <>
              <Banner tone="info">{t("noCamera")}</Banner>
              <Button onClick={() => void start()}>{box("retry")}</Button>
              <Button variant="outline" onClick={onPhoto}>
                {t("photo")}
              </Button>
            </>
          ) : null}

          {phase.name === "error" ? (
            <>
              <Banner tone="danger">{errorMessage(errors, phase.error)}</Banner>
              <Button variant="outline" onClick={onPhoto}>
                {t("photo")}
              </Button>
            </>
          ) : null}

          {phase.name === "ended" ? (
            <>
              {adding ? (
                <SizeChoice
                  items={garments.map((garment, index) => ({
                    variant_id: null,
                    product_slug: garment.product.slug,
                    name: garment.product.name,
                    color: colorOf(index) ?? "",
                  }))}
                  onCancel={() => setAdding(false)}
                />
              ) : (
                <Button onClick={() => setAdding(true)}>{t("addToCart")}</Button>
              )}
              <Button variant="outline" onClick={onPhoto}>
                {t("photo")}
              </Button>
            </>
          ) : null}
          <p className="text-caption text-muted">{t("noRecording")}</p>
        </div>
      </div>
    </div>
  );
}
