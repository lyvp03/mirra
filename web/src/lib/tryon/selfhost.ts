// Mirra's own webcam try-on (ADR 0040): WearAct-480p on tryon_gpu, not a WebRTC provider. The
// camera is drawn on a canvas, sent as JPEG frames over the session's WebSocket (its token is in
// `ws_url`; the service key stays on ai-service), and the dressed frames that come back in chunks
// of 5, then 8 are played at an even pace on another canvas, captured as the stream to show.
// tryon_gpu cuts the session off itself at `max_seconds` and says why in an `ended` message.
import { facesCustomer } from "./camera";
import type { RealtimeConnection, RealtimeHandlers } from "./realtime";
import type { ProviderSession } from "./schemas";

/** The frame size and rate tryon_gpu expects when ai-service sends none (832×480, 20 fps). */
export const SELFHOST_DEFAULTS = { width: 832, height: 480, fps: 20 } as const;
/** Seconds are counted by the page from the first frame on screen, as for iKawn. */
export const SELFHOST_TICK_MS = 1_000;
/** A slow uplink skips camera frames instead of queueing them: about 0.5 s of 20 fps. */
export const SELFHOST_MAX_BUFFERED = 512 * 1024;
/**
 * Frames sent and not yet returned at most. A slow stretch (the first seconds of a session, a weak
 * network) then costs camera frames, not delay: without it 150 frames piled up on the way and the
 * picture ran 4 to 6 s late (measured 2026-12-20). A steady 24 to 30 fps keeps 14 to 23 on the way;
 * tryon_gpu drops none below 24 (its queue of 16 and the chunk of 8 in work).
 */
export const SELFHOST_MAX_IN_FLIGHT = 24;
/**
 * At that limit with nothing returned for this long, the count starts again: frames the server
 * dropped never come back, and it ends a stream that sends nothing for 5 s.
 */
export const SELFHOST_STALL_MS = 2_000;
/** Returned frames held for playback at most: two chunks; older ones are dropped. */
export const SELFHOST_MAX_QUEUED = 16;
const JPEG_QUALITY = 0.8;

/** Takes camera pictures as JPEG. */
export type FrameGrabber = { grab(): Promise<Blob | null>; stop(): void };
/** Plays returned JPEG frames at an even rate on a stream. */
export type FrameScreen = { stream: MediaStream; push(frame: Blob): void; stop(): void };

export type SelfhostDeps = {
  socket?: (url: string) => WebSocket;
  grabber?: (camera: MediaStream, width: number, height: number) => FrameGrabber;
  screen?: (width: number, height: number, fps: number) => FrameScreen;
};

/**
 * Asks the camera for the rate frames are sent at. The page opens it at 24 fps (`CAMERA`, for the
 * providers before this one), so at 30 every fifth frame sent would repeat the one before it. A
 * wish: a camera that cannot keep it stays as it is.
 */
export function matchCameraRate(camera: MediaStream, fps: number): Promise<void> {
  const track = camera.getVideoTracks?.()[0];
  if (!track) return Promise.resolve();
  return track
    .applyConstraints({ ...track.getConstraints(), frameRate: { ideal: fps, max: fps } })
    .catch(() => {});
}

export async function connectSelfhost(
  session: ProviderSession,
  camera: MediaStream,
  handlers: RealtimeHandlers,
  {
    socket = (url) => new WebSocket(url),
    grabber = canvasGrabber,
    screen = canvasScreen,
  }: SelfhostDeps = {},
): Promise<RealtimeConnection> {
  if (!session.ws_url) throw new Error("Incomplete self-hosted session");
  const width = session.width ?? SELFHOST_DEFAULTS.width;
  const height = session.height ?? SELFHOST_DEFAULTS.height;
  const fps = session.fps ?? SELFHOST_DEFAULTS.fps;
  // While the socket opens; the first frames go out at whichever rate the camera has by then.
  void matchCameraRate(camera, fps);

  const ws = socket(session.ws_url);
  ws.binaryType = "blob";
  await opened(ws);

  const frames = grabber(camera, width, height);
  const output = screen(width, height, fps);
  let over = false;
  let shown = false;
  let seconds = 0;
  let sending = false;
  let inFlight = 0;
  let progressAt = Date.now();
  let ticker: ReturnType<typeof setInterval> | undefined;

  const close = () => {
    if (over) return;
    over = true;
    clearInterval(sender);
    clearInterval(ticker);
    frames.stop();
    output.stop();
  };
  const ended = () => {
    if (over) return;
    close();
    handlers.onEnded();
  };
  const startTicking = () => {
    if (over || ticker !== undefined) return;
    ticker = setInterval(() => handlers.onTick(++seconds), SELFHOST_TICK_MS);
  };

  const sender = setInterval(() => {
    if (over || sending || ws.readyState !== WebSocket.OPEN) return;
    if (ws.bufferedAmount > SELFHOST_MAX_BUFFERED) return;
    if (inFlight >= SELFHOST_MAX_IN_FLIGHT) {
      if (Date.now() - progressAt < SELFHOST_STALL_MS) return;
      inFlight = 0;
      progressAt = Date.now();
    }
    sending = true;
    void frames
      .grab()
      .then((frame) => {
        if (!frame || over || ws.readyState !== WebSocket.OPEN) return;
        ws.send(frame);
        inFlight++;
      })
      .catch(() => {})
      .finally(() => {
        sending = false;
      });
  }, 1000 / fps);

  ws.addEventListener("message", (event: MessageEvent) => {
    if (over) return;
    if (event.data instanceof Blob) {
      inFlight = Math.max(0, inFlight - 1);
      progressAt = Date.now();
      output.push(event.data);
      if (!shown) {
        shown = true;
        // The seconds start once the first dressed frame is on screen (rule 12).
        void Promise.resolve(handlers.onRemoteStream(output.stream)).then(startTicking, () => {});
      }
      return;
    }
    if (typeof event.data === "string" && endedMessage(event.data)) ended();
  });
  ws.addEventListener("close", () => {
    if (over) return;
    if (shown) ended();
    else {
      close();
      handlers.onError(new Error("The try-on stream closed before its first frame"));
    }
  });

  return {
    stop: () => {
      if (!over && ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify({ type: "end" }));
      close();
      ws.close(1000);
    },
  };
}

function opened(ws: WebSocket): Promise<void> {
  return new Promise((resolve, reject) => {
    const fail = () => reject(new Error("The try-on stream did not open"));
    ws.addEventListener("open", () => resolve(), { once: true });
    ws.addEventListener("error", fail, { once: true });
    ws.addEventListener("close", fail, { once: true });
  });
}

function endedMessage(text: string): boolean {
  try {
    const message: unknown = JSON.parse(text);
    return typeof message === "object" && message !== null && "type" in message
      ? message.type === "ended"
      : false;
  } catch {
    return false;
  }
}

/**
 * The camera drawn on a canvas, cover-cropped to `width`×`height`, as JPEG. A camera that faces the
 * customer is mirrored here, before the GPU draws the garment: with the finished picture turned
 * around on the page instead, a print on the garment would read backwards.
 */
export function canvasGrabber(camera: MediaStream, width: number, height: number): FrameGrabber {
  const video = document.createElement("video");
  video.muted = true;
  video.playsInline = true;
  video.srcObject = camera;
  void video.play().catch(() => {});
  const canvas = document.createElement("canvas");
  canvas.width = width;
  canvas.height = height;
  const context = canvas.getContext("2d");
  if (facesCustomer(camera)) context?.setTransform(-1, 0, 0, 1, width, 0);
  return {
    grab: () =>
      new Promise((resolve) => {
        const [sw, sh] = [video.videoWidth, video.videoHeight];
        if (!context || !sw || !sh) return resolve(null);
        const scale = Math.max(width / sw, height / sh);
        const [cw, ch] = [width / scale, height / scale];
        context.drawImage(video, (sw - cw) / 2, (sh - ch) / 2, cw, ch, 0, 0, width, height);
        canvas.toBlob(resolve, "image/jpeg", JPEG_QUALITY);
      }),
    stop: () => {
      video.pause();
      video.srcObject = null;
    },
  };
}

/**
 * Returned frames decoded and drawn one per `1000 / fps` ms on a canvas whose captured stream is
 * shown: a chunk arrives at once, the picture moves evenly. The queue is capped so a stall does
 * not turn into lasting delay.
 */
export function canvasScreen(width: number, height: number, fps: number): FrameScreen {
  const canvas = document.createElement("canvas");
  canvas.width = width;
  canvas.height = height;
  const context = canvas.getContext("2d");
  const stream = canvas.captureStream(fps);
  const queue: Promise<ImageBitmap | null>[] = [];
  let drawing = false;
  const timer = setInterval(() => {
    if (drawing || queue.length === 0) return;
    drawing = true;
    void queue
      .shift()!
      .then((bitmap) => {
        if (!bitmap) return;
        context?.drawImage(bitmap, 0, 0, width, height);
        bitmap.close();
      })
      .finally(() => {
        drawing = false;
      });
  }, 1000 / fps);
  return {
    stream,
    push: (frame) => {
      queue.push(createImageBitmap(frame).catch(() => null));
      while (queue.length > SELFHOST_MAX_QUEUED) {
        void queue.shift()!.then((bitmap) => bitmap?.close());
      }
    },
    stop: () => {
      clearInterval(timer);
      queue.splice(0).forEach((pending) => void pending.then((bitmap) => bitmap?.close()));
      stream.getTracks().forEach((track) => track.stop());
    },
  };
}
