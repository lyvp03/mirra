"use client";

// The support lookup of ai-service (ADR 0046): Staff and Admin read one conversation by the code
// its customer handed over. ai-service checks the role and the code again.
import { useQuery } from "@tanstack/react-query";

import { aiApi as appAiApi } from "@/lib/api";
import { useAuth, useSession } from "@/lib/auth/context";
import { supportLookupSchema } from "@/lib/support/schemas";

import { isStaff } from "./forms";

const TIMEOUT_MS = 15_000;

/** The address of the screen with a code; a reload or the back button keeps it. */
export function supportHref(code?: string): string {
  return code ? `/admin/support?${new URLSearchParams({ code })}` : "/admin/support";
}

/** @param code A normalised code (`XXXX-XXXX`); nothing is asked without one. */
export function useSupportLookup(code: string | null) {
  const { aiApi } = useAuth();
  const { user } = useSession();
  const client = aiApi ?? appAiApi;
  return useQuery({
    queryKey: ["admin-support", code],
    queryFn: () =>
      client.request(`/support/conversations/${encodeURIComponent(code ?? "")}`, {
        schema: supportLookupSchema,
        signal: AbortSignal.timeout(TIMEOUT_MS),
      }),
    enabled: code !== null && isStaff(user),
    retry: false,
  });
}
