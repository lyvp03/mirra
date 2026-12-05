"use client";

// `GET /admin/reports/summary` and `/export` (B5 3-4; UC26; plan C9 rule 6): Admin only.
import { useQuery } from "@tanstack/react-query";

import type { ApiClient } from "@/lib/api/client";
import { useAuth, useSession } from "@/lib/auth/context";

import { ADMIN_KEY, retry } from "./api";
import { reportSummarySchema, type ReportSummary } from "./report-schemas";

/** The summary waits up to 3 s for ai-service (plan C9 rule 6), then reads the orders. */
const TIMEOUT_MS = 20_000;

export const reportKey = (from: string, to: string) => [...ADMIN_KEY, "report", from, to] as const;

export function fetchReport(client: ApiClient, from: string, to: string): Promise<ReportSummary> {
  return client.request(`/admin/reports/summary?from=${from}&to=${to}`, {
    schema: reportSummarySchema,
    signal: AbortSignal.timeout(TIMEOUT_MS),
  });
}

export function useReport(from: string, to: string, enabled = true) {
  const { coreApi } = useAuth();
  const { user } = useSession();
  return useQuery({
    queryKey: reportKey(from, to),
    queryFn: () => fetchReport(coreApi, from, to),
    enabled: enabled && user?.role === "ADMIN",
    retry,
  });
}

/** The name core gives the file, or ours when the header is missing. */
export function csvFileName(disposition: string | null, from: string, to: string): string {
  const named = disposition ? /filename="?([^";]+)"?/i.exec(disposition)?.[1] : undefined;
  return named ?? `mirra-bao-cao-${from}_${to}.csv`;
}

/**
 * "Xuất CSV": the file is read with the session (a plain link would carry no Bearer), then
 * handed to the browser as a download.
 */
export async function downloadReport(client: ApiClient, from: string, to: string): Promise<string> {
  const response = await client.request<Response>(`/admin/reports/export?from=${from}&to=${to}&format=csv`, {
    headers: { Accept: "text/csv" },
    raw: true,
    signal: AbortSignal.timeout(TIMEOUT_MS),
  });
  const blob = await response.blob();
  const name = csvFileName(response.headers.get("content-disposition"), from, to);
  const url = URL.createObjectURL(blob);
  try {
    const link = document.createElement("a");
    link.href = url;
    link.download = name;
    document.body.append(link);
    link.click();
    link.remove();
  } finally {
    // The click has started the download; the address is not needed any more.
    setTimeout(() => URL.revokeObjectURL(url), 0);
  }
  return name;
}
