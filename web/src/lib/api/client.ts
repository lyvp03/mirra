import type { z } from "zod";

import { ApiError, NETWORK_ERROR, problemSchema } from "./errors";

export type RequestOptions<T> = {
  method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
  body?: unknown;
  headers?: Record<string, string>;
  /** Checks the answer, so a changed contract fails here and not deep in a component. */
  schema?: z.ZodType<T>;
  signal?: AbortSignal;
  /** The browser finishes the request even if the page is left meanwhile. */
  keepalive?: boolean;
  /** Answers with the `Response` itself, its body unread: for a stream (B5 6-1). */
  raw?: boolean;
};

export type ApiClient = {
  request<T = unknown>(path: string, options?: RequestOptions<T>): Promise<T>;
};

export function createApiClient(
  baseUrl: string,
  // The global is looked up at call time, so it can be replaced (tests).
  fetcher: typeof fetch = (...args) => fetch(...args),
): ApiClient {
  return {
    async request<T>(path: string, options: RequestOptions<T> = {}): Promise<T> {
      const { method = "GET", body, headers = {}, schema, signal, keepalive, raw } = options;
      const isForm = body instanceof FormData; // the browser sets its content type
      let response: Response;
      try {
        response = await fetcher(`${baseUrl}${path}`, {
          method,
          signal,
          keepalive,
          credentials: "include", // the refresh cookie (B5 2-1)
          headers: {
            Accept: "application/json",
            ...(body === undefined || isForm ? {} : { "Content-Type": "application/json" }),
            ...headers,
          },
          body: body === undefined ? undefined : isForm ? body : JSON.stringify(body),
        });
      } catch (cause) {
        // Giving up is the caller's choice; running out of time is a network failure.
        if (signal?.aborted && !timedOut(signal)) throw cause;
        throw new ApiError(NETWORK_ERROR, 0);
      }
      if (!response.ok) throw await toApiError(response);
      if (raw) return response as T;
      if (response.status === 204) return undefined as T;
      const data: unknown = await response.json();
      return schema ? schema.parse(data) : (data as T);
    },
  };
}

function timedOut(signal: AbortSignal): boolean {
  return (signal.reason as { name?: string } | undefined)?.name === "TimeoutError";
}

async function toApiError(response: Response): Promise<ApiError> {
  // A proxy or a crash may answer with something that is not a problem document.
  const body: unknown = await response.json().catch(() => null);
  const problem = problemSchema.safeParse(body);
  if (!problem.success) return new ApiError("INTERNAL_ERROR", response.status);
  const { code, errors } = problem.data;
  return new ApiError(code, response.status, errors, problem.data);
}
