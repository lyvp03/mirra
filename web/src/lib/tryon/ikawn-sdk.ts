// iKawn Mirror's browser SDK (ADR 0033), typed only as far as the webcam try-on uses it. iKawn
// ships it as an ES module served from its own host, not as an npm package, so it is imported at
// run time from a URL the bundler must leave alone: `webpackIgnore`/`turbopackIgnore` keep the
// `import()` as written (Next 16 builds with Turbopack), `@vite-ignore` quiets Vitest's analysis.

/** The immutable release the moving entry `https://api.ikawn.com/sdk/mirror.js` re-exports. */
export const IKAWN_SDK_RELEASE_URL = "https://api.ikawn.com/sdk/releases/ffab24ae90968f8a/mirror.js";

/** A pinned release unless `NEXT_PUBLIC_IKAWN_SDK_URL` (fixed at build time) names another. */
export const IKAWN_SDK_URL = process.env.NEXT_PUBLIC_IKAWN_SDK_URL || IKAWN_SDK_RELEASE_URL;

/** The complete create-session answer of iKawn; the SDK needs `id` and `session_token`. */
export type MirrorSession = Record<string, unknown>;

export type MirrorStage = { stage: string; elapsed_ms: number };

export type MirrorClientOptions = {
  sessionProvider(request: { capability: string; queue: boolean }): Promise<MirrorSession>;
  onQueue?(queue: unknown): void;
  onError?(error: unknown): void;
  /** Heartbeat and end answers; `status` says whether the session still runs. */
  onUsage?(usage: { status?: string } & Record<string, unknown>): void;
  onStage?(stage: MirrorStage): void;
  onStats?(stats: unknown): void;
  appId?: string;
};

export type MirrorConnectOptions = {
  /** At most 1,000 characters; left out, the SDK dresses the person in the reference outfit. */
  prompt?: string;
  /** JPEG, PNG, WebP, AVIF or GIF, at most 10 MiB. */
  referenceImage: Blob;
  onRemoteStream(stream: MediaStream): void;
  signal?: AbortSignal;
  capability: "tryon";
};

export type MirrorLive = {
  id: string;
  set(update: Record<string, unknown>): Promise<unknown>;
  /** Ends the session at iKawn (POST end) and leaves the room. */
  disconnect(): Promise<unknown>;
};

export type MirrorClient = {
  connect(camera: MediaStream, options: MirrorConnectOptions): Promise<MirrorLive>;
};

export type MirrorSdk = {
  prepareMirrorRuntime(): Promise<void>;
  createMirrorClient(options: MirrorClientOptions): MirrorClient;
};

export type MirrorSdkLoader = () => Promise<MirrorSdk>;

/** Loads the SDK from iKawn's host; called only when an iKawn session starts. */
export const loadMirrorSdk: MirrorSdkLoader = () =>
  import(/* webpackIgnore: true */ /* turbopackIgnore: true */ /* @vite-ignore */ IKAWN_SDK_URL);
