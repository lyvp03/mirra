// The customer's camera for the live try-on (S22; ADR 0033 items 15 and 16). A browser hands out
// its default camera, which is not always one that shows anything: a virtual camera whose app
// is not running and a lens behind its shutter both open without an error and send black frames.
// A session on such a camera is paid for and shows nothing, so the picture is looked at first.

/**
 * The front camera at 1280 × 720, 24 frames a second: the shape of the try-on stream (16:9), so
 * nothing is padded, and enough pixels of the face for the provider to keep it. These are wishes:
 * a camera that cannot do it still opens.
 */
export const CAMERA: MediaTrackConstraints = {
  facingMode: "user",
  width: { ideal: 1280 },
  height: { ideal: 720 },
  frameRate: { ideal: 24, max: 24 },
};

/**
 * Whether the camera looks at the customer, who then expects a mirror: in the picture as it comes
 * they lean to one side and see themselves lean to the other. Only a phone's rear camera says that
 * it faces away; the webcam of a laptop often says nothing.
 */
export function facesCustomer(camera: MediaStream): boolean {
  return camera.getVideoTracks()[0]?.getSettings().facingMode !== "environment";
}

/** Mean brightness (0 to 255) under which a camera is taken to show nothing. */
export const DARK_BELOW = 10;
/** A camera gets this long to send a frame, then this many looks while its exposure settles. */
const FIRST_FRAME_MS = 3_000;
const LOOKS = 6;
const LOOK_EVERY_MS = 250;

/** No camera of the device shows a picture. */
export class CameraDark extends Error {
  constructor() {
    super("No camera shows a picture");
    this.name = "CameraDark";
  }
}

/**
 * Why no camera opened. Only a refusal is something to allow in the browser; everything else
 * (none connected, dropped by its driver, held by another program) is about the camera itself.
 */
export function cameraProblem(problem: unknown): "dark" | "denied" | "missing" {
  if (problem instanceof CameraDark) return "dark";
  const name = problem instanceof DOMException ? problem.name : "";
  return name === "NotAllowedError" || name === "SecurityError" ? "denied" : "missing";
}

/** The brightest look at the stream, 0 to 255; null when it cannot be measured. */
export type Brightness = (stream: MediaStream) => Promise<number | null>;

export type CameraDeps = {
  media?: Pick<MediaDevices, "getUserMedia" | "enumerateDevices">;
  brightness?: Brightness;
};

const stop = (stream: MediaStream) => stream.getTracks().forEach((track) => track.stop());

/** Whether the camera was dropped while it was looked at: its track has ended for good. */
const dropped = (stream: MediaStream) =>
  stream.getVideoTracks().some((track) => track.readyState === "ended");

/**
 * Opens a camera that shows a picture: the browser's choice, or else the device's other cameras
 * in turn, also when that first one does not open (held by another program, or dropped by its
 * driver). Throws what `getUserMedia` threw first (no permission, no camera), or `CameraDark`.
 * A camera that cannot be measured is taken as it is.
 */
export async function openCamera({
  media = navigator.mediaDevices,
  brightness = measureBrightness,
}: CameraDeps = {}): Promise<MediaStream> {
  const shows = async (stream: MediaStream) => {
    const level = await brightness(stream);
    return !dropped(stream) && (level === null || level >= DARK_BELOW);
  };
  let used: string | undefined;
  let failure: unknown;
  let dark = false;
  try {
    const first = await media.getUserMedia({ video: CAMERA, audio: false });
    if (await shows(first)) return first;
    used = first.getVideoTracks()[0]?.getSettings().deviceId;
    dark = true;
    stop(first);
  } catch (problem) {
    if (cameraProblem(problem) === "denied") throw problem; // the same answer for every camera
    failure = problem;
  }
  const devices = await media.enumerateDevices().catch(() => []);
  for (const device of devices) {
    if (device.kind !== "videoinput" || !device.deviceId || device.deviceId === used) continue;
    let other: MediaStream;
    try {
      other = await media.getUserMedia({
        video: { ...CAMERA, deviceId: { exact: device.deviceId } },
        audio: false,
      });
    } catch {
      continue; // in use, or unplugged since the list was read
    }
    if (await shows(other)) return other;
    dark = true;
    stop(other);
  }
  throw dark ? new CameraDark() : failure;
}

/** Plays the stream off screen and looks at a few frames; a camera starts dark and brightens. */
export const measureBrightness: Brightness = async (stream) => {
  const video = document.createElement("video");
  video.muted = true;
  video.playsInline = true;
  try {
    const framed = new Promise<boolean>((resolve) => {
      video.addEventListener("loadeddata", () => resolve(true), { once: true });
      setTimeout(() => resolve(false), FIRST_FRAME_MS);
    });
    video.srcObject = stream;
    await video.play();
    if (!(await framed) || !video.videoWidth) return null;
    const canvas = document.createElement("canvas");
    canvas.width = 64;
    canvas.height = 36;
    const pen = canvas.getContext("2d", { willReadFrequently: true });
    if (!pen) return null;
    let brightest = 0;
    for (let look = 0; look < LOOKS; look++) {
      pen.drawImage(video, 0, 0, canvas.width, canvas.height);
      const { data } = pen.getImageData(0, 0, canvas.width, canvas.height);
      let sum = 0;
      for (let i = 0; i < data.length; i += 4) sum += data[i] + data[i + 1] + data[i + 2];
      brightest = Math.max(brightest, sum / ((data.length / 4) * 3));
      if (brightest >= DARK_BELOW) break;
      await new Promise((resolve) => setTimeout(resolve, LOOK_EVERY_MS));
    }
    return brightest;
  } catch {
    return null;
  } finally {
    video.srcObject = null;
  }
};
