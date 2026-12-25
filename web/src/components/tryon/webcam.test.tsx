// WTRY-06: the webcam try-on S22 (UC33; plan C10 rules 11–15, ADR 0029 D3, D4) with a mocked
// Decart SDK and a mocked camera: the camera before the session, the timer from the first
// generated second, the end at `max_seconds`, one retry after a failed connect, the keepalive
// end when the page is left, and the way back to the photo try-on. An iKawn Mirror session
// (ADR 0033) runs through a mocked SDK loader.
import { act, configure, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi, type Mock } from "vitest";

import { ProductView } from "@/components/shop/product-view";
import { productBySlug } from "@/test/catalog";
import { fakeCore, json, problem } from "@/test/core";
import { renderApp } from "@/test/render";
import { route, SESSION_ID, tryOnRoutes, withTryOn } from "@/test/tryon";

import { CAMERA } from "@/lib/tryon/camera";

import vi_ from "../../../messages/vi.json";
import {
  connectMs,
  FIRST_TICK_MS,
  firstTickMs,
  SELFHOST_CONNECT_MS,
  SELFHOST_FIRST_TICK_MS,
} from "./webcam-view";

// What the camera shows (0 to 255): jsdom plays no video, so the look at its frames is given.
const lens = vi.hoisted(() => ({ brightness: 128 as number | null }));

vi.mock("@/lib/tryon/camera", async (original) => {
  const actual = await original<typeof import("@/lib/tryon/camera")>();
  return {
    ...actual,
    openCamera: () => actual.openCamera({ brightness: async () => lens.brightness }),
  };
});

vi.mock("next/navigation", () => ({
  usePathname: () => "/products/linh-lan-dress",
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
}));

// The box and its SDK load lazily: under a busy machine the first render can take over a second.
configure({ asyncUtilTimeout: 3_000 });

type Listener = (data: { seconds: number }) => void;

const decart = vi.hoisted(() => ({
  clients: [] as { apiKey?: string }[],
  connect: null as unknown as ReturnType<typeof vi.fn>,
  listeners: {} as Record<string, Listener>,
  disconnect: null as unknown as ReturnType<typeof vi.fn>,
}));

vi.mock("@decartai/sdk", () => ({
  createDecartClient: (options: { apiKey?: string }) => {
    decart.clients.push(options);
    return { realtime: { connect: decart.connect } };
  },
  models: { realtime: (name: string) => ({ name, urlPath: "/v1/stream", fps: 25, width: 720, height: 1280 }) },
}));

type MirrorOptions = { sessionProvider: (request: object) => Promise<unknown> };
type MirrorConnect = { referenceImage: Blob; prompt?: string; onRemoteStream: (s: unknown) => void };

const ikawn = vi.hoisted(() => ({
  client: null as MirrorOptions | null,
  connect: null as unknown as ReturnType<typeof vi.fn>,
  disconnect: null as unknown as ReturnType<typeof vi.fn>,
  loads: 0,
}));

// iKawn's SDK comes from iKawn's host at run time; the page gets this stand-in instead.
vi.mock("@/lib/tryon/ikawn-sdk", () => ({
  loadMirrorSdk: async () => {
    ikawn.loads += 1;
    return ikawnSdk();
  },
}));

function ikawnSdk() {
  return {
    prepareMirrorRuntime: async () => {},
    createMirrorClient: (options: MirrorOptions) => {
      ikawn.client = options;
      return { connect: ikawn.connect };
    },
  };
}

// Mirra's own GPU stream (ADR 0040) has its own tests (lib/tryon/selfhost.test.ts); here it stays
// connecting, as a GPU that is still loading its model.
type Connect = (...args: unknown[]) => Promise<unknown>;
const selfhost = vi.hoisted(() => ({ connect: null as unknown as Mock<Connect> }));
vi.mock("@/lib/tryon/selfhost", () => ({
  connectSelfhost: (...args: unknown[]) => selfhost.connect(...args),
}));

const t = vi_.tryon.webcam;
const order: string[] = [];
// The camera's own events: `unplug()` is the device going away while it is in use.
const cameraEvents: Record<string, () => void> = {};
const unplug = () => act(() => cameraEvents.ended?.());
const track = {
  stop: vi.fn(),
  getSettings: () => ({ deviceId: "default-camera" }),
  addEventListener: (event: string, listener: () => void) => {
    cameraEvents[event] = listener;
  },
};
const camera = { getTracks: () => [track], getVideoTracks: () => [track], getAudioTracks: () => [] };
let getUserMedia: ReturnType<typeof vi.fn>;

function connected() {
  return async (
    stream: unknown,
    options: { onRemoteStream: (s: unknown) => void; initialState?: unknown },
  ) => {
    options.onRemoteStream(stream);
    return {
      on: (event: string, listener: Listener) => {
        decart.listeners[event] = listener;
      },
      disconnect: decart.disconnect,
    };
  };
}

beforeEach(() => {
  order.length = 0;
  ikawn.loads = 0;
  decart.clients.length = 0;
  decart.listeners = {};
  decart.disconnect = vi.fn();
  decart.connect = vi.fn(connected());
  track.stop.mockClear();
  lens.brightness = 128;
  getUserMedia = vi.fn(async () => {
    order.push("camera");
    return camera;
  });
  Object.defineProperty(navigator, "mediaDevices", {
    value: { getUserMedia, enumerateDevices: async () => [] },
    configurable: true,
  });
});

afterEach(() => {
  Reflect.deleteProperty(navigator, "mediaDevices");
  vi.unstubAllGlobals();
});

const session = () => ({
  id: SESSION_ID,
  status: "OPEN",
  max_seconds: 20,
  used_seconds: null,
  started_at: "2026-12-05T03:00:00Z",
  provider_session: {
    provider: "decart",
    model: "lucy-vton-3.6",
    token: "ek_test",
    expires_at: "2026-12-05T03:02:00Z",
    image_url: "http://minio.test/webcam/garment.jpg",
    prompt: "Linh Lan Dress, Kem",
  },
});

const OPEN = route("POST", "/webcam/sessions");
const END = route("POST", `/webcam/sessions/${SESSION_ID}/end`);

function show(change: Parameters<typeof tryOnRoutes>[0] = {}, slug = "linh-lan-dress") {
  const core = fakeCore(
    tryOnRoutes({
      [OPEN]: () => {
        order.push("session");
        return json(201, session());
      },
      [END]: () => json(200, { ...session(), status: "ENDED" }),
      ...change,
    }),
  );
  renderApp(
    withTryOn(<ProductView product={productBySlug(slug)} breadcrumb={null} freeRules={[]} />),
    core,
  );
  return core;
}

async function openWebcam() {
  const entry = within(await screen.findByRole("region", { name: vi_.tryon.entry.title }));
  fireEvent.click(await entry.findByRole("button", { name: vi_.tryon.entry.webcam }));
  return within(await screen.findByRole("dialog", { name: vi_.tryon.box.webcamTitle }));
}

const tick = (seconds: number) => act(() => decart.listeners.generationTick({ seconds }));

describe("the webcam try-on S22 (WTRY-06)", () => {
  it("asks for the camera first, then opens the session and connects with its token", async () => {
    const core = show();
    const box = await openWebcam();
    expect(await box.findByText("Hôm nay bạn còn phiên webcam · mỗi phiên 20 giây")).toBeInTheDocument();
    fireEvent.click(await box.findByRole("button", { name: t.start }));

    await waitFor(() => expect(decart.connect).toHaveBeenCalledTimes(1));
    expect(order).toEqual(["camera", "session"]); // D3
    expect(getUserMedia).toHaveBeenCalledWith({ video: CAMERA, audio: false });
    expect(CAMERA).toMatchObject({ facingMode: "user", width: { ideal: 1280 }, height: { ideal: 720 } });
    expect(decart.clients).toEqual([{ apiKey: "ek_test" }]);
    const options = decart.connect.mock.calls[0][1] as { initialState: unknown; retries: number };
    expect(options.initialState).toEqual({
      prompt: { text: "Linh Lan Dress, Kem", enhance: false },
      image: "http://minio.test/webcam/garment.jpg",
    });
    expect(options.retries).toBe(0);
    const sent = core.calls.find((call) => call.route === OPEN)!.body as { variant_ids: string[] };
    expect(sent.variant_ids).toHaveLength(1);

    // The timer starts at the first generated second.
    tick(1);
    expect(await box.findByRole("timer")).toHaveTextContent("Đang chiếu · còn 00:19");
    tick(14);
    expect(box.getByRole("timer")).toHaveTextContent("còn 00:06");

    // At `max_seconds` the page ends the session with the seconds used.
    tick(20);
    expect(await box.findByText(t.ended)).toBeInTheDocument();
    await waitFor(() => expect(core.count(END)).toBe(1));
    expect(core.calls.find((call) => call.route === END)!.body).toEqual({ used_seconds: 20 });
    expect(decart.disconnect).toHaveBeenCalled();
    expect(track.stop).toHaveBeenCalled();
    expect(box.getByRole("button", { name: t.addToCart })).toBeInTheDocument();
    expect(box.getByRole("button", { name: t.photo })).toBeInTheDocument();
  });

  it("offers the photo try-on when the camera is refused, without opening a session", async () => {
    getUserMedia.mockRejectedValueOnce(new DOMException("denied", "NotAllowedError"));
    const core = show();
    const box = await openWebcam();
    fireEvent.click(await box.findByRole("button", { name: t.start }));
    expect(await box.findByText(t.denied)).toBeInTheDocument();
    expect(core.count(OPEN)).toBe(0);

    fireEvent.click(box.getByRole("button", { name: t.photo }));
    expect(await screen.findByRole("dialog", { name: vi_.tryon.box.photoTitle })).toBeInTheDocument();
  });

  it("opens no session on a camera that shows nothing, and says so", async () => {
    lens.brightness = 1; // a covered lens, or a virtual camera whose app is not running
    const core = show();
    const box = await openWebcam();
    fireEvent.click(await box.findByRole("button", { name: t.start }));
    expect(await box.findByText(t.noPicture)).toBeInTheDocument();
    expect(core.count(OPEN)).toBe(0); // nothing is paid for, no session of the day is used
    expect(track.stop).toHaveBeenCalled();

    // The camera works again: the same button starts the try-on.
    lens.brightness = 128;
    fireEvent.click(box.getByRole("button", { name: vi_.tryon.box.retry }));
    await waitFor(() => expect(core.count(OPEN)).toBe(1));
  });

  it.each(["NotFoundError", "NotReadableError"])(
    "says that no camera opened on %s, not that it is not allowed, and tries again",
    async (name) => {
      getUserMedia.mockRejectedValueOnce(new DOMException("no camera", name));
      const core = show();
      const box = await openWebcam();
      fireEvent.click(await box.findByRole("button", { name: t.start }));

      expect(await box.findByText(t.noCamera)).toBeInTheDocument();
      expect(box.queryByText(t.denied)).not.toBeInTheDocument();
      expect(core.count(OPEN)).toBe(0);

      fireEvent.click(box.getByRole("button", { name: vi_.tryon.box.retry })); // plugged in again
      await waitFor(() => expect(core.count(OPEN)).toBe(1));
    },
  );

  it("stops a session whose camera is unplugged before the first second, without charging it", async () => {
    decart.connect = vi.fn(() => new Promise(() => {})); // still connecting
    const core = show();
    const box = await openWebcam();
    fireEvent.click(await box.findByRole("button", { name: t.start }));
    await waitFor(() => expect(decart.connect).toHaveBeenCalledTimes(1));

    unplug();
    expect(await box.findByText(t.cameraLost)).toBeInTheDocument();
    await waitFor(() => expect(core.count(END)).toBe(1));
    expect(core.calls.find((call) => call.route === END)!.body).toEqual({ used_seconds: 0 });
    expect(core.count(OPEN)).toBe(1); // no second try without a camera
    expect(box.getByRole("button", { name: vi_.tryon.box.retry })).toBeInTheDocument();
  });

  it("still says the camera was unplugged when the connect it broke fails afterwards", async () => {
    let refuse: (problem: Error) => void = () => {};
    decart.connect = vi.fn(() => new Promise((_, reject) => (refuse = reject)));
    const core = show();
    const box = await openWebcam();
    fireEvent.click(await box.findByRole("button", { name: t.start }));
    await waitFor(() => expect(decart.connect).toHaveBeenCalledTimes(1));

    unplug();
    await act(async () => refuse(new Error("no camera track")));
    expect(await box.findByText(t.cameraLost)).toBeInTheDocument();
    expect(core.count(END)).toBe(1);
    expect(core.count(OPEN)).toBe(1);
  });

  it("ends a running session with the seconds shown when its camera is unplugged", async () => {
    const core = show();
    const box = await openWebcam();
    fireEvent.click(await box.findByRole("button", { name: t.start }));
    await waitFor(() => expect(decart.connect).toHaveBeenCalled());
    tick(6);
    await box.findByRole("timer");

    unplug();
    expect(await box.findByText(t.ended)).toBeInTheDocument();
    await waitFor(() => expect(core.count(END)).toBe(1));
    expect(core.calls.find((call) => call.route === END)!.body).toEqual({ used_seconds: 6 });
    // No try-on frame was ever on screen: the box keeps only its message.
    expect(box.queryByRole("img", { name: t.lastFrame })).not.toBeInTheDocument();
  });

  it("keeps the last try-on frame in the box when the session ends, under the message", async () => {
    // jsdom draws nothing: the canvas the page copies the frame onto is given.
    const draw = vi.fn();
    const context = vi
      .spyOn(HTMLCanvasElement.prototype, "getContext")
      .mockReturnValue({ drawImage: draw } as unknown as CanvasRenderingContext2D);
    const encode = vi
      .spyOn(HTMLCanvasElement.prototype, "toDataURL")
      .mockReturnValue("data:image/jpeg;base64,bGFzdA==");
    try {
      const core = show();
      const box = await openWebcam();
      fireEvent.click(await box.findByRole("button", { name: t.start }));
      await waitFor(() => expect(decart.connect).toHaveBeenCalled());
      const output = box.getByLabelText(t.videoLabel) as HTMLVideoElement;
      Object.defineProperties(output, { videoWidth: { value: 832 }, videoHeight: { value: 480 } });
      fireEvent.loadedData(output); // the try-on is on screen
      tick(1);
      await box.findByRole("timer");

      tick(20);
      const still = await box.findByRole("img", { name: t.lastFrame });
      expect(still).toHaveAttribute("src", "data:image/jpeg;base64,bGFzdA==");
      expect(draw).toHaveBeenCalledWith(output, 0, 0, 832, 480);
      expect(box.getByText(t.ended)).toBeInTheDocument();
      await waitFor(() => expect(core.count(END)).toBe(1));
      expect(decart.disconnect).toHaveBeenCalled(); // the stream itself has stopped
    } finally {
      context.mockRestore();
      encode.mockRestore();
    }
  });

  it.each([
    ["a dress", "linh-lan-dress", true],
    ["a skirt", "mai-pleated-skirt", true],
    ["a blouse", "suong-blouse", false],
  ])("asks the shopper to stand back for %s only when the legs must be seen", async (_, slug, back) => {
    show({}, slug);
    const box = await openWebcam();
    await box.findByRole("button", { name: t.start });
    if (back) expect(box.getByText(t.standBack)).toBeInTheDocument();
    else expect(box.queryByText(t.standBack)).not.toBeInTheDocument();
  });

  it("says nothing about standing back when the shop could not read its categories", async () => {
    const core = fakeCore(tryOnRoutes({}));
    renderApp(
      withTryOn(
        <ProductView product={productBySlug("mai-pleated-skirt")} breadcrumb={null} freeRules={[]} />,
        { slots: {} },
      ),
      core,
    );
    const box = await openWebcam();
    await box.findByRole("button", { name: t.start });
    expect(box.queryByText(t.standBack)).not.toBeInTheDocument();
  });

  it("closes a connect that opens after its attempt was given up, leaving the retry alone", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      type Options = { onRemoteStream: (s: unknown) => void };
      let late: { open: (value: unknown) => void; options: Options } | null = null;
      const lateDisconnect = vi.fn();
      decart.connect = vi
        .fn()
        .mockImplementationOnce(
          (_: unknown, options: Options) =>
            new Promise((open) => {
              late = { open, options };
            }),
        )
        .mockImplementation(connected());
      const core = show();
      const box = await openWebcam();
      fireEvent.click(await box.findByRole("button", { name: t.start }));
      await waitFor(() => expect(decart.connect).toHaveBeenCalledTimes(1));

      // No second within the wait: /end 0, and one more try that runs.
      await act(() => vi.advanceTimersByTimeAsync(FIRST_TICK_MS + 100));
      await waitFor(() => expect(decart.connect).toHaveBeenCalledTimes(2));
      const output = box.getByLabelText(t.videoLabel) as HTMLVideoElement;
      expect(output.srcObject).toBe(camera);
      tick(1);
      expect(await box.findByRole("timer")).toHaveTextContent("còn 00:19");

      // The first connect opens only now: it is closed, and shows and counts nothing.
      await act(async () => {
        late!.options.onRemoteStream({ id: "late" });
        late!.open({ on: () => {}, disconnect: lateDisconnect });
      });
      expect(lateDisconnect).toHaveBeenCalled();
      expect(output.srcObject).toBe(camera);
      tick(5);
      expect(box.getByRole("timer")).toHaveTextContent("còn 00:15");
      expect(core.calls.filter((call) => call.route === END).map((call) => call.body)).toEqual([
        { used_seconds: 0 },
      ]);
    } finally {
      vi.useRealTimers();
    }
  });

  it("ends a failed connect with 0 seconds and tries once more", async () => {
    decart.connect = vi.fn().mockRejectedValueOnce(new Error("no dial")).mockImplementation(connected());
    const core = show();
    const box = await openWebcam();
    fireEvent.click(await box.findByRole("button", { name: t.start }));

    await waitFor(() => expect(decart.connect).toHaveBeenCalledTimes(2));
    expect(core.count(OPEN)).toBe(2);
    expect(core.calls.filter((call) => call.route === END).map((call) => call.body)).toEqual([
      { used_seconds: 0 },
    ]);
    tick(1);
    expect(await box.findByRole("timer")).toBeInTheDocument();
  });

  it("gives up after a second failed connect", async () => {
    decart.connect = vi.fn().mockRejectedValue(new Error("no dial"));
    const core = show();
    const box = await openWebcam();
    fireEvent.click(await box.findByRole("button", { name: t.start }));
    expect(await box.findByText(vi_.errors.REALTIME_PROVIDER_ERROR)).toBeInTheDocument();
    expect(core.count(OPEN)).toBe(2);
    expect(core.count(END)).toBe(2);
    expect(track.stop).toHaveBeenCalled();
  });

  it("retries once when no second is generated within 5 s", async () => {
    let dials = 0;
    decart.connect = vi.fn(async (stream: unknown, options: { onRemoteStream: (s: unknown) => void }) => {
      dials++;
      return connected()(stream, options);
    });
    const core = show();
    const box = await openWebcam();
    fireEvent.click(await box.findByRole("button", { name: t.start }));
    await waitFor(() => expect(dials).toBe(2), { timeout: 7_000 });
    expect(core.calls.find((call) => call.route === END)!.body).toEqual({ used_seconds: 0 });
    tick(2);
    expect(await box.findByRole("timer")).toHaveTextContent("còn 00:18");
  }, 15_000);

  it("ends the session with a keepalive request when the page is left (D4)", async () => {
    const core = show();
    const box = await openWebcam();
    fireEvent.click(await box.findByRole("button", { name: t.start }));
    await waitFor(() => expect(decart.connect).toHaveBeenCalled());
    tick(7);
    await box.findByRole("timer");

    act(() => void window.dispatchEvent(new Event("pagehide")));
    await waitFor(() => expect(core.count(END)).toBe(1));
    const end = core.calls.find((call) => call.route === END)!;
    expect(end.body).toEqual({ used_seconds: 7 });
    expect(end.init.keepalive).toBe(true);
    expect(end.token).toBeTruthy(); // the Bearer, which sendBeacon could not carry
  });

  it("connects an iKawn session with its answer and the garment picture, timing from the output", async () => {
    const created = { id: "ses_1", session_token: "st_1", api_base_url: "https://api.ikawn.com/v1" };
    const picture = new Blob(["jpeg"], { type: "image/jpeg" });
    const read = vi.fn(async () => ({ ok: true, status: 200, blob: async () => picture }));
    vi.stubGlobal("fetch", read);
    ikawn.client = null;
    ikawn.disconnect = vi.fn(async () => ({ status: "ended" }));
    ikawn.connect = vi.fn(async () => ({ id: "ses_1", set: vi.fn(), disconnect: ikawn.disconnect }));
    const opened = {
      ...session(),
      provider_session: {
        provider: "ikawn",
        model: "mirror-1",
        token: "st_1",
        expires_at: null,
        image_url: "http://minio.test/webcam/garment.jpg",
        prompt: "",
        session: created,
      },
    };
    const core = show({ [OPEN]: () => json(201, opened) });
    const box = await openWebcam();
    fireEvent.click(await box.findByRole("button", { name: t.start }));

    await waitFor(() => expect(ikawn.connect).toHaveBeenCalledTimes(1));
    expect(read).toHaveBeenCalledWith("http://minio.test/webcam/garment.jpg");
    expect(await ikawn.client!.sessionProvider({ capability: "tryon", queue: true })).toEqual(created);
    const options = ikawn.connect.mock.calls[0][1] as MirrorConnect;
    expect(options.referenceImage).toBe(picture);
    expect(options).not.toHaveProperty("prompt");
    expect(decart.connect).not.toHaveBeenCalled();
    expect(box.queryByRole("timer")).not.toBeInTheDocument();

    // iKawn opens its stream before it has a picture: the camera stays, and nothing is counted.
    const output = box.getByLabelText(t.videoLabel) as HTMLVideoElement;
    const preview = document.querySelector("video[data-preview]") as HTMLVideoElement;
    const remote = { id: "remote" };
    act(() => options.onRemoteStream(remote));
    expect(output.srcObject).toBe(remote);
    expect(output).toHaveClass("opacity-0");
    expect(preview.srcObject).toBe(camera);
    expect(preview).toBeVisible();
    await new Promise((resolve) => setTimeout(resolve, 1_200));
    expect(box.queryByRole("timer")).not.toBeInTheDocument();
    expect(box.getByText(t.connecting)).toBeInTheDocument();

    // The first frame on screen: the try-on replaces the camera and the timer starts.
    fireEvent.loadedData(output);
    await waitFor(() => expect(output).not.toHaveClass("opacity-0"));
    expect(preview).not.toBeVisible();
    expect(await box.findByRole("timer", {}, { timeout: 2_500 })).toHaveTextContent("còn 00:19");

    fireEvent.click(box.getByRole("button", { name: t.end }));
    await waitFor(() => expect(core.count(END)).toBe(1));
    expect(ikawn.disconnect).toHaveBeenCalled();
    expect(track.stop).toHaveBeenCalled();
  });

  it("loads iKawn's client early and shows the camera with a notice while it warms up", async () => {
    const created = { id: "ses_1", session_token: "st_1", api_base_url: "https://api.ikawn.com/v1" };
    vi.stubGlobal("fetch", vi.fn(async () => ({ ok: true, status: 200, blob: async () => new Blob(["x"], { type: "image/jpeg" }) })));
    ikawn.disconnect = vi.fn(async () => ({ status: "ended" }));
    // The connect stays pending: iKawn is still allocating the stream.
    ikawn.connect = vi.fn(() => new Promise(() => {}));
    show({
      [route("GET", "/webcam/availability")]: () =>
        json(200, { available: true, has_session_today: true, has_budget: true, session_seconds: 20, provider: "ikawn" }),
      [OPEN]: () =>
        json(201, {
          ...session(),
          provider_session: { provider: "ikawn", model: "mirror-1", token: "st_1", image_url: "http://minio.test/g.jpg", prompt: "", session: created },
        }),
    });
    const box = await openWebcam();
    const start = await box.findByRole("button", { name: t.start });
    // Before the customer starts: the SDK is already on its way.
    await waitFor(() => expect(ikawn.loads).toBeGreaterThan(0));
    expect(getUserMedia).not.toHaveBeenCalled();

    fireEvent.click(start);
    await waitFor(() => expect(ikawn.connect).toHaveBeenCalledTimes(1));
    expect(await box.findByText(t.warmingUp)).toBeInTheDocument();
    const video = document.querySelector("video[data-preview]") as HTMLVideoElement;
    expect(video.srcObject).toBe(camera); // their own camera, not an empty box
    expect(video).toBeVisible();
    expect(box.queryByRole("timer")).not.toBeInTheDocument(); // the wait is not session time
  });

  it("keeps the short notice for a provider that starts at once", async () => {
    decart.connect = vi.fn(() => new Promise(() => {}));
    show();
    const box = await openWebcam();
    fireEvent.click(await box.findByRole("button", { name: t.start }));
    expect(await box.findByText(t.connecting)).toBeInTheDocument();
    expect(box.queryByText(t.warmingUp)).not.toBeInTheDocument();
    expect(ikawn.loads).toBe(0);
  });

  it("waits longer for iKawn's first frame than for the other providers", () => {
    // Measured 2026-12-10: iKawn's first frame came 24.5 s after the start; the 5 s that suit
    // Decart ended every iKawn session before it began.
    expect(firstTickMs("decart")).toBe(5_000);
    expect(firstTickMs("fake")).toBe(5_000);
    expect(firstTickMs("ikawn")).toBe(60_000);
  });

  it("says why no session could be opened", async () => {
    const core = show({ [OPEN]: () => problem(429, "WEBCAM_DAILY_LIMIT") });
    const box = await openWebcam();
    fireEvent.click(await box.findByRole("button", { name: t.start }));
    expect(await box.findByText(vi_.errors.WEBCAM_DAILY_LIMIT)).toBeInTheDocument();
    expect(track.stop).toHaveBeenCalled();
    expect(core.count(END)).toBe(0);
  });
});

describe("the webcam try-on on Mirra's own GPU (ADR 0040)", () => {
  const WARM = route("POST", "/webcam/warm");
  const selfhostAvailability = () =>
    json(200, { available: true, has_session_today: true, has_budget: true, session_seconds: 20, provider: "selfhost" });

  it("warms the GPU when the box opens and explains a long start", async () => {
    selfhost.connect = vi.fn<Connect>(() => new Promise(() => {}));
    const core = show({
      [route("GET", "/webcam/availability")]: selfhostAvailability,
      [WARM]: () => json(204),
      [OPEN]: () =>
        json(201, {
          ...session(),
          provider_session: {
            provider: "selfhost",
            model: "wearact-h100",
            token: "a1b2.1800000140.sig",
            expires_at: "2027-01-15T08:02:20+00:00",
            ws_url: "wss://gpu.modal.run/v1/stream?token=a1b2.1800000140.sig",
            fps: 20,
            width: 832,
            height: 480,
          },
        }),
    });
    const box = await openWebcam();
    const start = await box.findByRole("button", { name: t.start });
    // Before the customer starts: the GPU is already starting (option C).
    await waitFor(() => expect(core.count(WARM)).toBe(1));
    expect(getUserMedia).not.toHaveBeenCalled();

    fireEvent.click(start);
    await waitFor(() => expect(selfhost.connect).toHaveBeenCalledTimes(1));
    expect(selfhost.connect.mock.calls[0][0]).toMatchObject({ provider: "selfhost", fps: 20 });
    expect(await box.findByText(t.warmingUpGpu)).toBeInTheDocument();
    expect(box.queryByRole("timer")).not.toBeInTheDocument(); // the wait is not session time
  });

  it("warms nothing for a provider that starts at once", async () => {
    const core = show({ [WARM]: () => json(204) });
    const box = await openWebcam();
    await box.findByRole("button", { name: t.start });
    expect(core.count(WARM)).toBe(0);
  });

  it("waits 20 s for the first frame once the session is open", () => {
    expect(firstTickMs("selfhost")).toBe(20_000);
  });

  it("waits for the socket as long as a cold start, and only Mirra's own GPU does", () => {
    expect(connectMs("selfhost")).toBe(SELFHOST_CONNECT_MS);
    expect(SELFHOST_CONNECT_MS).toBe(120_000);
    // The other providers keep one wait from the session to their first second.
    expect(connectMs("decart")).toBe(firstTickMs("decart"));
    expect(connectMs("ikawn")).toBe(firstTickMs("ikawn"));
  });

  const selfhostRoutes = () => ({
    [route("GET", "/webcam/availability")]: selfhostAvailability,
    [WARM]: () => json(204),
    [OPEN]: () =>
      json(201, {
        ...session(),
        provider_session: {
          provider: "selfhost",
          model: "wearact-h100",
          token: "a1b2.1800000140.sig",
          expires_at: "2027-01-15T08:02:20+00:00",
          ws_url: "wss://gpu.modal.run/v1/stream?token=a1b2.1800000140.sig",
          fps: 30,
          width: 832,
          height: 480,
        },
      }),
  });

  it.each([
    ["mirrors the customer's own camera", "selfhost", undefined, true],
    ["leaves a phone's rear camera the way round it sees", "selfhost", "environment", false],
    // Their try-on comes back the way round the camera sees: a mirrored preview would jump.
    ["leaves the camera of the other providers as it is", "decart", undefined, false],
  ])("%s while the try-on starts", async (_, provider, facingMode, mirrored) => {
    selfhost.connect = vi.fn<Connect>(() => new Promise(() => {}));
    decart.connect = vi.fn(() => new Promise(() => {}));
    const settings = vi
      .spyOn(track, "getSettings")
      .mockReturnValue({ deviceId: "default-camera", facingMode } as { deviceId: string });
    try {
      show(provider === "selfhost" ? selfhostRoutes() : {});
      const box = await openWebcam();
      fireEvent.click(await box.findByRole("button", { name: t.start }));
      const connect = provider === "selfhost" ? selfhost.connect : decart.connect;
      await waitFor(() => expect(connect).toHaveBeenCalledTimes(1));

      const preview = document.querySelector("video[data-preview]") as HTMLVideoElement;
      expect(preview).toBeVisible();
      expect(preview.classList.contains("-scale-x-100")).toBe(mirrored);
      // The try-on stream itself is never turned around on the page.
      expect(box.getByLabelText(t.videoLabel)).not.toHaveClass("-scale-x-100");
    } finally {
      settings.mockRestore();
    }
  });

  it("keeps waiting for a socket whose GPU is still starting, past the first frame's 20 s", async () => {
    // Modal stopped the container that opened the session: the socket waits for the next one.
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      selfhost.connect = vi.fn<Connect>(() => new Promise(() => {}));
      const core = show(selfhostRoutes());
      const box = await openWebcam();
      fireEvent.click(await box.findByRole("button", { name: t.start }));
      await waitFor(() => expect(selfhost.connect).toHaveBeenCalledTimes(1));

      await act(() => vi.advanceTimersByTimeAsync(SELFHOST_CONNECT_MS - 5_000));
      expect(core.count(OPEN)).toBe(1);
      expect(core.count(END)).toBe(0);
      expect(box.getByText(t.warmingUpGpu)).toBeInTheDocument();

      // Past the cold start's wait the connect is given up: /end 0, then one more try.
      await act(() => vi.advanceTimersByTimeAsync(10_000));
      await waitFor(() => expect(selfhost.connect).toHaveBeenCalledTimes(2));
      expect(core.calls.find((call) => call.route === END)!.body).toEqual({ used_seconds: 0 });
    } finally {
      vi.useRealTimers();
    }
  });

  it("gives the first frame 20 s once the socket is open", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      const stop = vi.fn();
      selfhost.connect = vi.fn<Connect>(async () => ({ stop })); // open, no frame back yet
      const core = show(selfhostRoutes());
      const box = await openWebcam();
      fireEvent.click(await box.findByRole("button", { name: t.start }));
      await waitFor(() => expect(selfhost.connect).toHaveBeenCalledTimes(1));

      await act(() => vi.advanceTimersByTimeAsync(SELFHOST_FIRST_TICK_MS - 2_000));
      expect(core.count(END)).toBe(0);
      await act(() => vi.advanceTimersByTimeAsync(4_000));
      await waitFor(() => expect(selfhost.connect).toHaveBeenCalledTimes(2));
      expect(stop).toHaveBeenCalled();
      expect(core.calls.find((call) => call.route === END)!.body).toEqual({ used_seconds: 0 });
    } finally {
      vi.useRealTimers();
    }
  });
});
