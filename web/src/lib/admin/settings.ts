"use client";

// `/admin/settings` and `/admin/size-charts/{id}` (B5 3-4, 7-2; UC27; plan C9 D20-D23): Admin
// only, checked again by core.
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useMemo } from "react";

import type { ApiClient } from "@/lib/api/client";
import { ApiError } from "@/lib/api/errors";
import { useAuth, useSession } from "@/lib/auth/context";

import { ADMIN_KEY, retry } from "./api";
import {
  settingHistoryPageSchema,
  settingListSchema,
  settingOutSchema,
  sizeChartDetailSchema,
  type SettingHistoryPage,
  type SettingItem,
  type SettingOut,
  type SizeChartBody,
  type SizeChartDetail,
} from "./settings-schemas";

const TIMEOUT_MS = 15_000;
export const HISTORY_PAGE_SIZE = 10;

export type SettingsApi = {
  list(): Promise<SettingItem[]>;
  /** `terms_version` goes with a raised `photo.retention_days` (D20). */
  put(key: string, value: unknown, termsVersion?: string): Promise<SettingOut>;
  history(key: string, page: number): Promise<SettingHistoryPage>;
  getSizeChart(id: string): Promise<SizeChartDetail>;
  putSizeChart(id: string, body: SizeChartBody): Promise<SizeChartDetail>;
};

export function createSettingsApi(client: ApiClient): SettingsApi {
  const signal = () => AbortSignal.timeout(TIMEOUT_MS);
  const setting = (key: string) => `/admin/settings/${encodeURIComponent(key)}`;
  const chart = (id: string) => `/admin/size-charts/${encodeURIComponent(id)}`;
  return {
    list: async () => (await client.request("/admin/settings", { schema: settingListSchema, signal: signal() })).items,
    put: (key, value, termsVersion) =>
      client.request(setting(key), {
        method: "PUT",
        body: termsVersion === undefined ? { value } : { value, terms_version: termsVersion },
        schema: settingOutSchema,
        signal: signal(),
      }),
    history: (key, page) =>
      client.request(`${setting(key)}/history?page=${page}&page_size=${HISTORY_PAGE_SIZE}`, {
        schema: settingHistoryPageSchema,
        signal: signal(),
      }),
    getSizeChart: (id) => client.request(chart(id), { schema: sizeChartDetailSchema, signal: signal() }),
    putSizeChart: (id, body) =>
      client.request(chart(id), { method: "PUT", body, schema: sizeChartDetailSchema, signal: signal() }),
  };
}

export function useSettingsApi(): SettingsApi {
  const { coreApi } = useAuth();
  return useMemo(() => createSettingsApi(coreApi), [coreApi]);
}

export const SETTINGS_KEY = [...ADMIN_KEY, "settings"] as const;
export const settingHistoryKey = (key: string, page: number) => [...SETTINGS_KEY, "history", key, page] as const;
export const sizeChartKey = (id: string) => [...ADMIN_KEY, "size-chart", id] as const;

const useAdmin = () => useSession().user?.role === "ADMIN";

export function useSettings() {
  const api = useSettingsApi();
  return useQuery({ queryKey: SETTINGS_KEY, queryFn: () => api.list(), enabled: useAdmin(), retry });
}

export function useSettingHistory(key: string, page: number, open: boolean) {
  const api = useSettingsApi();
  return useQuery({
    queryKey: settingHistoryKey(key, page),
    queryFn: () => api.history(key, page),
    enabled: useAdmin() && open,
    retry,
    placeholderData: keepPreviousData,
  });
}

export function useSizeChart(id: string | null) {
  const api = useSettingsApi();
  return useQuery({
    queryKey: sizeChartKey(id ?? ""),
    queryFn: () => api.getSizeChart(id!),
    enabled: useAdmin() && Boolean(id),
    retry,
  });
}

/** D20: core refused a raise of the retention without a newer terms version. */
export function needsTermsBump(error: unknown): boolean {
  return (
    error instanceof ApiError && error.code === "INVALID_SETTING_VALUE" && error.problem.reason === "TERMS_BUMP_REQUIRED"
  );
}
