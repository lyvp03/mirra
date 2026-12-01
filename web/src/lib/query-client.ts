import { QueryClient } from "@tanstack/react-query";

export function createQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      // "always": offline, a call fails with NETWORK_ERROR instead of waiting without a word.
      queries: { staleTime: 30_000, networkMode: "always" },
      mutations: { networkMode: "always" },
    },
  });
}
