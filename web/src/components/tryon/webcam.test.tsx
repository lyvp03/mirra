// WTRY-06: the webcam try-on S22 (UC33; plan C10 rules 11–15, ADR 0029 D3, D4) with a mocked
// Decart SDK and a mocked camera: the camera before the session, the timer from the first
// generated second, the end at `max_seconds`, one retry after a failed connect, the keepalive
// end when the page is left, and the way back to the photo try-on.
import { act, configure, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ProductView } from "@/components/shop/product-view";
import { productBySlug } from "@/test/catalog";
import { fakeCore, json, problem } from "@/test/core";
import { renderApp } from "@/test/render";
import { route, SESSION_ID, tryOnRoutes, withTryOn } from "@/test/tryon";

import vi_ from "../../../messages/vi.json";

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

const t = vi_.tryon.webcam;
const order: string[] = [];
const track = { stop: vi.fn() };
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
  decart.clients.length = 0;
  decart.listeners = {};
  decart.disconnect = vi.fn();
  decart.connect = vi.fn(connected());
  track.stop.mockClear();
  getUserMedia = vi.fn(async () => {
    order.push("camera");
    return camera;
  });
  Object.defineProperty(navigator, "mediaDevices", { value: { getUserMedia }, configurable: true });
});

afterEach(() => {
  Reflect.deleteProperty(navigator, "mediaDevices");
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

function show(change: Parameters<typeof tryOnRoutes>[0] = {}) {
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
    withTryOn(<ProductView product={productBySlug("linh-lan-dress")} breadcrumb={null} freeRules={[]} />),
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
    expect(getUserMedia).toHaveBeenCalledWith({ video: true, audio: false });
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

  it("says why no session could be opened", async () => {
    const core = show({ [OPEN]: () => problem(429, "WEBCAM_DAILY_LIMIT") });
    const box = await openWebcam();
    fireEvent.click(await box.findByRole("button", { name: t.start }));
    expect(await box.findByText(vi_.errors.WEBCAM_DAILY_LIMIT)).toBeInTheDocument();
    expect(track.stop).toHaveBeenCalled();
    expect(core.count(END)).toBe(0);
  });
});
