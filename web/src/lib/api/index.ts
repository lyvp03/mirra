import { createApiClient } from "./client";

export { ApiError, errorMessage } from "./errors";

// In production web and both APIs share one domain (B5 1-1). In development they are separate
// ports. Server rendering needs absolute addresses inside the Docker network.
const isDev = process.env.NODE_ENV === "development";
const isServer = typeof window === "undefined";

function baseUrl(browser: string | undefined, server: string | undefined, port: number,
  prefix: string): string {
  const local = `http://localhost:${port}${prefix}`;
  if (isServer) return server ?? local;
  return browser ?? (isDev ? local : prefix);
}

export const coreApi = createApiClient(
  baseUrl(process.env.NEXT_PUBLIC_CORE_API_URL, process.env.CORE_API_INTERNAL_URL, 8000,
    "/api/v1"),
);

export const aiApi = createApiClient(
  baseUrl(process.env.NEXT_PUBLIC_AI_API_URL, process.env.AI_API_INTERNAL_URL, 8001, "/ai/v1"),
);
