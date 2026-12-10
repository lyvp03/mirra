// Choosing a camera that shows a picture (ADR 0033 item 16).
import { describe, expect, it, vi } from "vitest";

import { CAMERA, CameraDark, DARK_BELOW, openCamera } from "./camera";

type Fake = MediaStream & { id: string; stopped: ReturnType<typeof vi.fn> };

function stream(deviceId: string): Fake {
  const stopped = vi.fn();
  const track = { stop: stopped, getSettings: () => ({ deviceId }) };
  return { id: deviceId, stopped, getTracks: () => [track], getVideoTracks: () => [track] } as unknown as Fake;
}

/** A device with these cameras; the first is the browser's default. Brightness by camera id. */
function device(cameras: Record<string, number | null | DOMException>) {
  const ids = Object.keys(cameras);
  const opened: Fake[] = [];
  const getUserMedia = vi.fn(async (constraints: MediaStreamConstraints) => {
    const wanted = (constraints.video as { deviceId?: { exact: string } }).deviceId?.exact ?? ids[0];
    const level = cameras[wanted];
    if (typeof level === "object" && level !== null) throw level; // a refusal
    const one = stream(wanted);
    opened.push(one);
    return one;
  });
  const enumerateDevices = vi.fn(async () => [
    { kind: "audioinput", deviceId: "mic" },
    ...ids.map((deviceId) => ({ kind: "videoinput", deviceId })),
  ]);
  const brightness = vi.fn(async (one: MediaStream) => cameras[one.id] as number | null);
  const media = { getUserMedia, enumerateDevices } as unknown as MediaDevices;
  return { media, brightness, getUserMedia, enumerateDevices, opened };
}

describe("opening the customer's camera", () => {
  it("takes the browser's camera when it shows a picture, without looking further", async () => {
    const pc = device({ built_in: 133 });
    const got = await openCamera(pc);
    expect(got.id).toBe("built_in");
    expect(pc.getUserMedia).toHaveBeenCalledWith({ video: CAMERA, audio: false });
    expect(pc.enumerateDevices).not.toHaveBeenCalled();
    expect(pc.opened[0].stopped).not.toHaveBeenCalled();
  });

  it("moves on from a default camera that shows nothing to one that does", async () => {
    // Measured on the owner's laptop: a virtual camera first (1 of 255), the built-in one at 133.
    const pc = device({ virtual: 1, also_dark: 0, built_in: 133 });
    const got = await openCamera(pc);
    expect(got.id).toBe("built_in");
    expect(pc.getUserMedia).toHaveBeenLastCalledWith({
      video: { ...CAMERA, deviceId: { exact: "built_in" } },
      audio: false,
    });
    // The dark ones are let go, so their light goes off.
    expect(pc.opened.map((one) => [one.id, one.stopped.mock.calls.length])).toEqual([
      ["virtual", 1],
      ["also_dark", 1],
      ["built_in", 0],
    ]);
  });

  it("says that no camera shows a picture instead of handing out a black one", async () => {
    const pc = device({ virtual: DARK_BELOW - 1, busy: new DOMException("in use", "NotReadableError") });
    await expect(openCamera(pc)).rejects.toBeInstanceOf(CameraDark);
    expect(pc.opened.every((one) => one.stopped.mock.calls.length === 1)).toBe(true);
  });

  it("takes a camera it cannot measure, and one exactly at the limit", async () => {
    expect((await openCamera(device({ unknown: null }))).id).toBe("unknown");
    expect((await openCamera(device({ dim: DARK_BELOW }))).id).toBe("dim");
  });

  it("passes a refusal of the camera on as it is", async () => {
    const pc = device({ built_in: new DOMException("denied", "NotAllowedError") });
    await expect(openCamera(pc)).rejects.toMatchObject({ name: "NotAllowedError" });
  });
});
