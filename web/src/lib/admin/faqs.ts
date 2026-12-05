"use client";

// The staff routes of the FAQs and policies (B5 3-3, UC21; plan C3): `GET|POST /admin/faqs`,
// `PATCH|DELETE /admin/faqs/{id}`. They mirror `core_api/src/core_api/schemas/faqs.py`.
import { useQuery } from "@tanstack/react-query";
import { useMemo } from "react";
import { z } from "zod";

import type { ApiClient } from "@/lib/api/client";
import { useAuth, useSession } from "@/lib/auth/context";

import { ADMIN_KEY, retry } from "./api";
import { isStaff } from "./forms";

import type en from "../../../messages/en.json";

export const FAQ_KINDS = ["FAQ", "POLICY"] as const;
export const faqKindSchema = z.enum(FAQ_KINDS);
export type FaqKind = z.infer<typeof faqKindSchema>;

export const adminFaqSchema = z.object({
  id: z.string(),
  kind: faqKindSchema,
  question: z.string(),
  answer: z.string(),
  updated_at: z.string(),
  active: z.boolean(),
});

export const adminFaqListSchema = z.object({ items: z.array(adminFaqSchema) });

export type AdminFaq = z.infer<typeof adminFaqSchema>;
export type FaqBody = { question: string; answer: string; kind: FaqKind; active: boolean };
/** Only the members sent change; none of them may be emptied. */
export type FaqPatch = Partial<FaqBody>;

/** Core's limits (`FaqCmd`): whole answers reach the assistant, so they are bounded. */
export const QUESTION_MAX = 300;
export const ANSWER_MAX = 5000;

export type FaqValidationKey = keyof typeof en.admin.faqs.validation;

const characters = (value: string) => [...value].length;
const text = (max: number, empty: FaqValidationKey, tooLong: FaqValidationKey) =>
  z
    .string()
    .trim()
    .min(1, empty)
    .refine((value) => characters(value) <= max, tooLong);

/** The dialog of A07, checked as core checks `FaqCmd`. */
export const faqFormSchema = z.object({
  question: text(QUESTION_MAX, "questionRequired", "questionTooLong"),
  answer: text(ANSWER_MAX, "answerRequired", "answerTooLong"),
});

const TIMEOUT_MS = 15_000;

export type FaqApi = {
  list(kind: FaqKind): Promise<AdminFaq[]>;
  create(body: FaqBody): Promise<AdminFaq>;
  update(id: string, body: FaqPatch): Promise<AdminFaq>;
  remove(id: string): Promise<void>;
};

export function createFaqApi(client: ApiClient): FaqApi {
  const signal = () => AbortSignal.timeout(TIMEOUT_MS);
  const one = (id: string) => `/admin/faqs/${encodeURIComponent(id)}`;
  return {
    list: async (kind) =>
      (await client.request(`/admin/faqs?kind=${kind}`, { schema: adminFaqListSchema, signal: signal() })).items,
    create: (body) =>
      client.request("/admin/faqs", { method: "POST", body, schema: adminFaqSchema, signal: signal() }),
    update: (id, body) =>
      client.request(one(id), { method: "PATCH", body, schema: adminFaqSchema, signal: signal() }),
    remove: (id) => client.request(one(id), { method: "DELETE", signal: signal() }),
  };
}

export function useFaqApi(): FaqApi {
  const { coreApi } = useAuth();
  return useMemo(() => createFaqApi(coreApi), [coreApi]);
}

export const FAQS_KEY = [...ADMIN_KEY, "faqs"] as const;
export const faqsKey = (kind: FaqKind) => [...FAQS_KEY, kind] as const;

/** Screen A07: every entry of one kind, the hidden ones too. */
export function useAdminFaqs(kind: FaqKind) {
  const api = useFaqApi();
  const { user } = useSession();
  return useQuery({ queryKey: faqsKey(kind), queryFn: () => api.list(kind), enabled: isStaff(user), retry });
}
