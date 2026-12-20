// The self-hosted WearAct connector (ADR 0040) with a stand-in socket, camera and screen.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { RealtimeHandlers } from "./realtime";
import type { ProviderSession } from "./schemas";
import {
  connectSelfhost,
  SELFHOST_MAX_BUFFERED,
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

async function connect(on = handlers(), session = SESSION) {
  const pending = connectSelfhost(session, camera, on, {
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
