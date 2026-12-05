"use client";

// The trace viewer routes of ai-service (B5 4-1, UC28; plan C10 rule 19): Admin only, checked
// again by ai-service. They mirror `ai_service/schemas/observability.py` and the trace shapes
// of `domain/observability.py`. Costs are in USD.
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { z } from "zod";

import { aiApi as appAiApi } from "@/lib/api";
import { useAuth, useSession } from "@/lib/auth/context";

const TIMEOUT_MS = 15_000;
export const TRACE_PAGE_SIZE = 20;

export const conversationRowSchema = z.object({
  id: z.string(),
  actor_role: z.string(),
  user_id: z.string().nullable(), // null for a guest
  created_at: z.string(),
  last_message_at: z.string().nullable(),
  message_count: z.int(),
  cost_usd: z.number(),
  guardrail_flags: z.array(z.string()),
});

export const conversationPageSchema = z.object({
  items: z.array(conversationRowSchema),
  page: z.int(),
  page_size: z.int(),
  total: z.int(),
});

const spanSchema = z.object({
  id: z.string(),
  parent_id: z.string().nullable(),
  type: z.string(),
  name: z.string().nullable(),
  started_at: z.string(),
  latency_ms: z.number().nullish(),
  model: z.string().nullish(),
  input_tokens: z.int().nullish(),
  output_tokens: z.int().nullish(),
  cost_usd: z.number().nullish(),
  level: z.string().nullish(),
  status_message: z.string().nullish(),
  input: z.unknown().optional(),
  output: z.unknown().optional(),
});

export const conversationDetailSchema = z.object({
  conversation: conversationRowSchema,
  messages: z.array(
    z.object({
      id: z.string(),
      role: z.string(),
      content: z.string(),
      guardrail_flag: z.string().nullable(),
      trace_id: z.string().nullable(),
      cards: z.array(z.record(z.string(), z.unknown())).nullable(),
      created_at: z.string(),
    }),
  ),
  actions: z.array(
    z.object({
      id: z.string(),
      tool_name: z.string(),
      args: z.record(z.string(), z.unknown()),
      status: z.string(),
      expires_at: z.string(),
      decided_at: z.string().nullable(),
      created_at: z.string(),
    }),
  ),
  costs: z.array(z.object({ feature: z.string(), units: z.int(), cost_usd: z.number() })),
  traces: z.array(
    z.object({ trace_id: z.string(), url: z.string().nullable(), spans: z.array(spanSchema) }),
  ),
  /** False: Langfuse could not be read (B2 UC28). */
  traces_available: z.boolean(),
});

export type ConversationRow = z.infer<typeof conversationRowSchema>;
export type ConversationPage = z.infer<typeof conversationPageSchema>;
export type ConversationDetail = z.infer<typeof conversationDetailSchema>;
export type TraceSpan = z.infer<typeof spanSchema>;

export type TraceFilter = {
  userId?: string;
  from?: string;
  to?: string;
  flagged: boolean;
  page: number;
};

/** The ai-service query of a filter (`from`/`to` are Vietnam calendar days). */
export function traceQuery({ userId, from, to, flagged, page }: TraceFilter): string {
  const query = new URLSearchParams();
  if (userId) query.set("user_id", userId);
  if (from) query.set("from", from);
  if (to) query.set("to", to);
  if (flagged) query.set("flagged", "true");
  query.set("page", String(page));
  query.set("page_size", String(TRACE_PAGE_SIZE));
  return query.toString();
}

/** The address of the list with a filter; the page itself keeps it (back button, reload). */
export function tracesHref(filter: TraceFilter): string {
  const query = new URLSearchParams();
  if (filter.userId) query.set("user_id", filter.userId);
  if (filter.from) query.set("from", filter.from);
  if (filter.to) query.set("to", filter.to);
  if (filter.flagged) query.set("flagged", "true");
  if (filter.page > 1) query.set("page", String(filter.page));
  const text = query.toString();
  return text ? `/admin/traces?${text}` : "/admin/traces";
}

function useAdminAi() {
  const { aiApi } = useAuth();
  const { user } = useSession();
  return { client: aiApi ?? appAiApi, admin: user?.role === "ADMIN" };
}

export function useConversations(filter: TraceFilter) {
  const { client, admin } = useAdminAi();
  return useQuery({
    queryKey: ["admin-traces", filter],
    queryFn: () =>
      client.request(`/admin/conversations?${traceQuery(filter)}`, {
        schema: conversationPageSchema,
        signal: AbortSignal.timeout(TIMEOUT_MS),
      }),
    enabled: admin,
    placeholderData: keepPreviousData,
    retry: false,
  });
}

export function useConversation(id: string) {
  const { client, admin } = useAdminAi();
  return useQuery({
    queryKey: ["admin-trace", id],
    queryFn: () =>
      client.request(`/admin/conversations/${encodeURIComponent(id)}`, {
        schema: conversationDetailSchema,
        signal: AbortSignal.timeout(TIMEOUT_MS),
      }),
    enabled: admin,
    retry: false,
  });
}

/** The spans as a tree, each with its depth, in the order they started. */
export function spanTree(spans: TraceSpan[]): { span: TraceSpan; depth: number }[] {
  const ids = new Set(spans.map((span) => span.id));
  const children = new Map<string | null, TraceSpan[]>();
  for (const span of spans) {
    // A parent outside the trace (or none) makes the span a root.
    const parent = span.parent_id && ids.has(span.parent_id) ? span.parent_id : null;
    children.set(parent, [...(children.get(parent) ?? []), span]);
  }
  const out: { span: TraceSpan; depth: number }[] = [];
  const seen = new Set<string>();
  const walk = (parent: string | null, depth: number) => {
    for (const span of children.get(parent) ?? []) {
      if (seen.has(span.id)) continue; // a cycle in odd data
      seen.add(span.id);
      out.push({ span, depth });
      walk(span.id, depth + 1);
    }
  };
  walk(null, 0);
  return out;
}
