"use client";

// The try-on and webcam routes of ai-service (B5 4-1, 5-3, 5-4; plan C10 section 2), one
// function per route. Only a verified Customer may call them; ai-service checks again.
import { useMemo } from "react";

import { aiApi as appAiApi } from "@/lib/api";
import type { ApiClient } from "@/lib/api/client";
import { ApiError, NETWORK_ERROR } from "@/lib/api/errors";
import { useAuth } from "@/lib/auth/context";
import { follow, type StreamEnd } from "@/lib/sse/follow";

import {
  availabilitySchema,
  consentSchema,
  historyPageSchema,
  isFinalJobEvent,
  jobSchema,
  jobToEvent,
  photoListSchema,
  photoSchema,
  quotaSchema,
  readJobEvent,
  webcamSessionSchema,
  type Availability,
  type Consent,
  type HistoryPage,
  type JobEvent,
  type Quota,
  type TryOnJob,
  type TryOnPhoto,
  type WebcamSession,
} from "./schemas";

const TIMEOUT_MS = 15_000;
/** A photo is checked (people, moderation) before the answer: it may take longer. */
const UPLOAD_TIMEOUT_MS = 45_000;
/**
 * Opening a webcam session may wait for a cold GPU (ADR 0040: 76 to 160 s measured; ai-service
 * gives tryon_gpu 240 s): the page waits a little longer than ai-service does.
 */
export const WEBCAM_OPEN_TIMEOUT_MS = 250_000;
/** The stream closes after 11 minutes (B5 6-1); a job is given up on a little later. */
export const JOB_FOLLOW_MS = 12 * 60_000;

export type CreateJobBody = {
  kind: "IMAGE" | "SET_IMAGE";
  photo_id: string;
  variant_ids: string[];
};

/** 202: a new job; 200: a result that exists already, which used no quota (plan C10 rule 5). */
export type JobStart = { job: TryOnJob; cached: boolean };

export type FollowJobOptions = {
  sleep?: (ms: number, signal: AbortSignal) => Promise<void>;
  now?: () => number;
};

export type TryOnApi = {
  getConsent(): Promise<Consent>;
  acceptConsent(version: string): Promise<void>;
  listPhotos(): Promise<TryOnPhoto[]>;
  uploadPhoto(file: Blob): Promise<TryOnPhoto>;
  deletePhoto(id: string): Promise<void>;
  getQuota(): Promise<Quota>;
  /** One `Idempotency-Key` per click; retried once with the same key after a network error. */
  createJob(body: CreateJobBody, idempotencyKey: string): Promise<JobStart>;
  createVideo(jobId: string, idempotencyKey: string): Promise<TryOnJob>;
  getJob(id: string): Promise<TryOnJob>;
  /** Follows the job's stream until it completes or fails, reading it again after a drop. */
  followJob(
    id: string,
    onEvent: (event: JobEvent) => void,
    signal: AbortSignal,
    options?: FollowJobOptions,
  ): Promise<StreamEnd>;
  history(page: number): Promise<HistoryPage>;
  webcamAvailability(): Promise<Availability>;
  /** The webcam box opened: a cold provider starts while the customer reads it (ADR 0040). */
  warmWebcam(): Promise<void>;
  openWebcamSession(variantIds: string[]): Promise<WebcamSession>;
  /** `keepalive`: the page is being left; the request outlives it (ADR 0029 D4). */
  endWebcamSession(id: string, usedSeconds: number, keepalive?: boolean): Promise<void>;
  saveSnapshot(id: string, frame: Blob): Promise<TryOnJob>;
};

function form(file: Blob, name = "photo.jpg"): FormData {
  const data = new FormData();
  data.append("file", file, name);
  return data;
}

/** Runs `request`, and once more after a network error (the same key makes that safe). */
async function onceMore<T>(request: () => Promise<T>): Promise<T> {
  try {
    return await request();
  } catch (error) {
    if (error instanceof ApiError && error.code === NETWORK_ERROR) return request();
    throw error;
  }
}

/** @param client ai-service with the session's access token. */
export function createTryOnApi(client: ApiClient): TryOnApi {
  const signal = (ms = TIMEOUT_MS) => AbortSignal.timeout(ms);
  const job = (id: string) => `/tryon/jobs/${encodeURIComponent(id)}`;
  const session = (id: string) => `/webcam/sessions/${encodeURIComponent(id)}`;
  const api: TryOnApi = {
    getConsent: () => client.request("/tryon/consent", { schema: consentSchema, signal: signal() }),
    acceptConsent: (version) =>
      client.request("/tryon/consent", {
        method: "POST",
        body: { terms_version: version },
        signal: signal(),
      }),
    listPhotos: () =>
      client.request("/tryon/photos", { schema: photoListSchema, signal: signal() }),
    uploadPhoto: (file) =>
      client.request("/tryon/photos", {
        method: "POST",
        body: form(file, file instanceof File ? file.name : "photo.jpg"),
        schema: photoSchema,
        signal: signal(UPLOAD_TIMEOUT_MS),
      }),
    deletePhoto: (id) =>
      client.request(`/tryon/photos/${encodeURIComponent(id)}`, {
        method: "DELETE",
        signal: signal(),
      }),
    getQuota: () => client.request("/tryon/quota", { schema: quotaSchema, signal: signal() }),
    createJob: (body, idempotencyKey) =>
      onceMore(async () => {
        const response = await client.request<Response>("/tryon/jobs", {
          method: "POST",
          body,
          headers: { "Idempotency-Key": idempotencyKey },
          raw: true,
          signal: signal(),
        });
        return { job: jobSchema.parse(await response.json()), cached: response.status === 200 };
      }),
    createVideo: (jobId, idempotencyKey) =>
      onceMore(() =>
        client.request(`${job(jobId)}/video`, {
          method: "POST",
          headers: { "Idempotency-Key": idempotencyKey },
          schema: jobSchema,
          signal: signal(),
        }),
      ),
    getJob: (id) => client.request(job(id), { schema: jobSchema, signal: signal() }),
    followJob: (id, onEvent, followSignal, { sleep, now = Date.now } = {}) =>
      follow({
        open: (opened) =>
          client.request<Response>(`${job(id)}/stream`, {
            headers: { Accept: "text/event-stream" },
            raw: true,
            signal: opened,
          }),
        read: readJobEvent,
        onEvent,
        isFinal: isFinalJobEvent,
        signal: followSignal,
        deadline: now() + JOB_FOLLOW_MS,
        reread: async () => jobToEvent(await api.getJob(id)),
        sleep,
        now,
      }),
    history: (page) =>
      client.request(`/tryon/history?page=${page}`, {
        schema: historyPageSchema,
        signal: signal(),
      }),
    webcamAvailability: () =>
      client.request("/webcam/availability", { schema: availabilitySchema, signal: signal() }),
    warmWebcam: async () => {
      await client.request("/webcam/warm", { method: "POST", signal: signal() });
    },
    openWebcamSession: (variantIds) =>
      client.request("/webcam/sessions", {
        method: "POST",
        body: { variant_ids: variantIds },
        schema: webcamSessionSchema,
        signal: signal(WEBCAM_OPEN_TIMEOUT_MS),
      }),
    endWebcamSession: async (id, usedSeconds, keepalive = false) => {
      await client.request(`${session(id)}/end`, {
        method: "POST",
        body: { used_seconds: Math.max(0, Math.round(usedSeconds)) },
        keepalive,
        signal: keepalive ? undefined : signal(),
      });
    },
    saveSnapshot: (id, frame) =>
      client.request(`${session(id)}/snapshots`, {
        method: "POST",
        body: form(frame, "snapshot.jpg"),
        schema: jobSchema,
        signal: signal(UPLOAD_TIMEOUT_MS),
      }),
  };
  return api;
}

export function useTryOnApi(): TryOnApi {
  const { aiApi } = useAuth();
  return useMemo(() => createTryOnApi(aiApi ?? appAiApi), [aiApi]);
}

/** A fresh `Idempotency-Key` for one click (B5 1-5). */
export function newKey(): string {
  return crypto.randomUUID();
}
