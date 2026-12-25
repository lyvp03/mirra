// The self-hosted WearAct connector (ADR 0040) with a stand-in socket, camera and screen.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { RealtimeHandlers } from "./realtime";
import type { ProviderSession } from "./schemas";
import {
  canvasGrabber,
  connectSelfhost,
  SELFHOST_MAX_BUFFERED,
  SELFHOST_MAX_IN_FLIGHT,
  SELFHOST_STALL_MS,
  SELFHOST_TICK_MS,
  type FrameGrabber,
  type FrameScreen,
} from "./selfhost";

class FakeSocket extends EventTarget {
  readyState: number = WebSocket.CONNECTING;
  binaryType = "";
  bufferedAmount = 0;
  sent: unknown[] = [];
  closed: number | null = null;
  constructor(readonly url: string) {
    super();
  }
  send(data: unknown) {
    this.sent.push(data);
  }
  close(code = 1000) {
    this.closed = code;
    this.readyState = WebSocket.CLOSED;
  }
  open() {
    this.readyState = WebSocket.OPEN;
    this.dispatchEvent(new Event("open"));
  }
  receive(data: unknown) {
    this.dispatchEvent(new MessageEvent("message", { data }));
  }
  drop() {
    this.readyState = WebSocket.CLOSED;
    this.dispatchEvent(new Event("close"));
  }
}

const SESSION: ProviderSession = {
  provider: "selfhost",
  model: "wearact-h100",
  token: "a1b2.1800000140.sig",
  expires_at: "2027-01-15T08:02:20+00:00",
  ws_url: "wss://gpu.modal.run/v1/stream?token=a1b2.1800000140.sig",
  fps: 20,
  width: 832,
  height: 480,
};
const camera = {} as MediaStream;
const output = { id: "dressed" } as unknown as MediaStream;
const frame = () => new Blob(["jpeg"], { type: "image/jpeg" });

let sockets: FakeSocket[];
let grabber: FrameGrabber & { sizes: number[][] };
let screen: FrameScreen & { pushed: Blob[]; stopped: boolean };

function handlers() {
  return {
    onRemoteStream: vi.fn<RealtimeHandlers["onRemoteStream"]>(),
    onTick: vi.fn<RealtimeHandlers["onTick"]>(),
    onEnded: vi.fn<RealtimeHandlers["onEnded"]>(),
    onError: vi.fn<RealtimeHandlers["onError"]>(),
  };
}

/** A camera whose one video track records the constraints asked of it. */
function cameraWith(
  applyConstraints: (wish: MediaTrackConstraints) => Promise<void>,
  settings: MediaTrackSettings = {},
) {
  const track = {
    getSettings: () => settings,
    // As camera.ts opened it, on the device's second camera.
    getConstraints: () => ({
      deviceId: { exact: "cam-2" },
      width: { ideal: 1280 },
      frameRate: { ideal: 24, max: 24 },
    }),
    applyConstraints: vi.fn(applyConstraints),
  };
  return { stream: { getVideoTracks: () => [track] } as unknown as MediaStream, track };
}

async function connect(on = handlers(), session = SESSION, stream = camera) {
  const pending = connectSelfhost(session, stream, on, {
    socket: (url) => {
      const socket = new FakeSocket(url);
      sockets.push(socket);
      return socket as unknown as WebSocket;
    },
    grabber: (_camera, width, height) => {
      grabber.sizes.push([width, height]);
      return grabber;
    },
    screen: () => screen,
  });
  sockets[0].open();
  return { connection: await pending, socket: sockets[0], on };
}

beforeEach(() => {
  vi.useFakeTimers();
  sockets = [];
  grabber = { sizes: [], grab: vi.fn(async () => frame()), stop: vi.fn() };
  screen = {
    stream: output,
    pushed: [],
    stopped: false,
    push(blob) {
      this.pushed.push(blob);
    },
    stop() {
      this.stopped = true;
    },
  };
});

afterEach(() => {
  vi.useRealTimers();
});

describe("the self-hosted WearAct connector (ADR 0040)", () => {
  it("asks the camera for the session's rate, on the same camera and size", async () => {
    const { stream, track } = cameraWith(async () => {});

    await connect(handlers(), { ...SESSION, fps: 30 }, stream);

    // Opened at 24 fps, the camera would repeat every fifth of the 30 frames sent a second.
    expect(track.applyConstraints).toHaveBeenCalledWith({
      deviceId: { exact: "cam-2" },
      width: { ideal: 1280 },
      frameRate: { ideal: 30, max: 30 },
    });
  });

  it("streams on when the camera cannot change its rate", async () => {
    const { stream } = cameraWith(async () => {
      throw new DOMException("frameRate", "OverconstrainedError");
    });

    const { socket } = await connect(handlers(), SESSION, stream);
    await vi.advanceTimersByTimeAsync(1_000);

    expect(socket.sent).toHaveLength(20);
  });

  it("opens the session's socket and sends camera frames at the session's rate", async () => {
    const { socket } = await connect();
    expect(socket.url).toBe(SESSION.ws_url);
    expect(socket.binaryType).toBe("blob");
    expect(grabber.sizes).toEqual([[832, 480]]);

    await vi.advanceTimersByTimeAsync(1_000);

    expect(socket.sent).toHaveLength(20);
    expect(socket.sent.every((data) => data instanceof Blob)).toBe(true);
  });

  it("skips frames while the uplink is backed up", async () => {
    const { socket } = await connect();
    socket.bufferedAmount = SELFHOST_MAX_BUFFERED + 1;
    await vi.advanceTimersByTimeAsync(500);
    expect(socket.sent).toHaveLength(0);
    socket.bufferedAmount = 0;
    await vi.advanceTimersByTimeAsync(100);
    expect(socket.sent).toHaveLength(2);
  });

  it("skips frames while too many are still on the way, so the picture does not fall behind", async () => {
    const { socket } = await connect();
    await vi.advanceTimersByTimeAsync(1_900);
    expect(socket.sent).toHaveLength(SELFHOST_MAX_IN_FLIGHT);

    for (let i = 0; i < 8; i++) socket.receive(frame());
    await vi.advanceTimersByTimeAsync(1_000);
    expect(socket.sent).toHaveLength(SELFHOST_MAX_IN_FLIGHT + 8);
  });

  it("sends at the full rate while frames come back in chunks", async () => {
    const { socket } = await connect();
    await vi.advanceTimersByTimeAsync(800); // 16 on the way: the steady delay at 20 fps
    const sent = socket.sent.length;
    for (let chunk = 0; chunk < 10; chunk++) {
      await vi.advanceTimersByTimeAsync(400);
      for (let i = 0; i < 8; i++) socket.receive(frame());
    }
    expect(socket.sent).toHaveLength(sent + 80);
  });

  it("goes on after a stall: lost frames do not stop the stream", async () => {
    const { socket } = await connect();
    await vi.advanceTimersByTimeAsync(SELFHOST_STALL_MS - 100);
    expect(socket.sent).toHaveLength(SELFHOST_MAX_IN_FLIGHT);
    await vi.advanceTimersByTimeAsync(500); // nothing came back: well within the server's 5 s
    expect(socket.sent.length).toBeGreaterThan(SELFHOST_MAX_IN_FLIGHT);
  });

  it("shows the dressed frames and counts seconds from the first one on screen", async () => {
    const { socket, on } = await connect();
    await vi.advanceTimersByTimeAsync(3_000);
    expect(on.onRemoteStream).not.toHaveBeenCalled(); // the model is still on its first chunk
    expect(on.onTick).not.toHaveBeenCalled(); // waiting is not session time

    const chunk = [frame(), frame(), frame(), frame(), frame()];
    chunk.forEach((jpeg) => socket.receive(jpeg));
    await vi.advanceTimersByTimeAsync(0);

    expect(screen.pushed).toEqual(chunk);
    expect(on.onRemoteStream).toHaveBeenCalledTimes(1);
    expect(on.onRemoteStream).toHaveBeenCalledWith(output);
    await vi.advanceTimersByTimeAsync(3 * SELFHOST_TICK_MS);
    expect(on.onTick.mock.calls.map(([seconds]) => seconds)).toEqual([1, 2, 3]);
  });

  it("ends when the server says so, and stops sending", async () => {
    const { socket, on } = await connect();
    socket.receive(frame());
    await vi.advanceTimersByTimeAsync(0);

    socket.receive(JSON.stringify({ type: "ended", reason: "time_up", used_seconds: 20 }));
    const sent = socket.sent.length;
    await vi.advanceTimersByTimeAsync(1_000);

    expect(on.onEnded).toHaveBeenCalledTimes(1);
    expect(socket.sent).toHaveLength(sent);
    expect(grabber.stop).toHaveBeenCalled();
    expect(screen.stopped).toBe(true);
  });

  it("calls a drop before the first frame a failure, after it an end", async () => {
    const early = await connect();
    early.socket.drop();
    expect(early.on.onError).toHaveBeenCalledTimes(1);
    expect(early.on.onEnded).not.toHaveBeenCalled();

    sockets = [];
    const late = await connect();
    late.socket.receive(frame());
    late.socket.drop();
    expect(late.on.onEnded).toHaveBeenCalledTimes(1);
    expect(late.on.onError).not.toHaveBeenCalled();
  });

  it("says goodbye on stop and closes the socket", async () => {
    const { connection, socket, on } = await connect();
    connection.stop();
    expect(socket.sent.at(-1)).toBe(JSON.stringify({ type: "end" }));
    expect(socket.closed).toBe(1000);
    expect(screen.stopped).toBe(true);
    await vi.advanceTimersByTimeAsync(1_000);
    expect(on.onEnded).not.toHaveBeenCalled(); // the page itself stopped
  });

  it("fails when the socket cannot open or the session has no socket", async () => {
    const pending = connectSelfhost(SESSION, camera, handlers(), {
      socket: (url) => {
        const socket = new FakeSocket(url);
        queueMicrotask(() => socket.drop());
        return socket as unknown as WebSocket;
      },
    });
    await expect(pending).rejects.toThrow("did not open");
    await expect(connectSelfhost({ ...SESSION, ws_url: null }, camera, handlers())).rejects.toThrow(
      "Incomplete",
    );
  });
});

describe("the camera frames sent to the GPU", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  /** What is asked of the canvas for two frames of a camera; jsdom itself plays and draws nothing. */
  async function drawn(facingMode?: string) {
    const calls: unknown[] = [];
    const pen = {
      setTransform: (...matrix: number[]) => calls.push(matrix),
      drawImage: () => calls.push("frame"),
    };
    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(
      pen as unknown as CanvasRenderingContext2D,
    );
    vi.spyOn(HTMLCanvasElement.prototype, "toBlob").mockImplementation((done) => done(frame()));
    vi.spyOn(HTMLMediaElement.prototype, "play").mockResolvedValue();
    vi.spyOn(HTMLVideoElement.prototype, "videoWidth", "get").mockReturnValue(1280);
    vi.spyOn(HTMLVideoElement.prototype, "videoHeight", "get").mockReturnValue(720);
    const { stream } = cameraWith(async () => {}, { facingMode });
    const frames = canvasGrabber(stream, 832, 480);
    await frames.grab();
    await frames.grab();
    return calls;
  }

  it.each([
    ["a front camera", "user"],
    ["a webcam that does not say which way it looks", undefined],
  ])("mirrors %s, so the garment is drawn on what the customer sees", async (_, facingMode) => {
    expect(await drawn(facingMode)).toEqual([[-1, 0, 0, 1, 832, 0], "frame", "frame"]);
  });

  it("leaves a phone's rear camera the way round it sees", async () => {
    expect(await drawn("environment")).toEqual(["frame", "frame"]);
  });
});
