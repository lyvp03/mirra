// `ReportSummary` of `GET /admin/reports/summary` (B5 3-4; UC26; plan C9 section 2, D16, D17).
// Money is whole VND; the AI part comes from ai-service as it is (`AiUsage` of
// `ai_service/schemas/observability.py`), its costs in USD, and is null when ai-service did not
// answer (UC26 2a).
import { z } from "zod";

const vnd = z.int().nonnegative();
const count = z.int().nonnegative();

export const aiUsageSchema = z.object({
  tryon_jobs: z.array(
    z.object({
      kind: z.string(),
      total: count,
      completed: count,
      failed: count,
      success_rate: z.number().nullable(),
    }),
  ),
  webcam_seconds: count,
  conversations: z.array(z.object({ role: z.string(), count })),
  costs: z.array(z.object({ feature: z.string(), units: count, cost_usd: z.number() })),
  by_day: z.array(z.object({ date: z.string(), cost_usd: z.number() })),
  budget: z.object({
    spent_usd: z.number(),
    cap_usd: z.number(),
    ratio: z.number(),
    /** From 80 % of `ai.budget_usd_month`. */
    warning: z.boolean(),
  }),
});

export const reportSummarySchema = z.object({
  from: z.string(),
  to: z.string(),
  /** DELIVERED orders created in the period: lines and shipping. */
  revenue: vnd,
  order_count: count,
  delivered_count: count,
  aov: vnd.nullable(),
  /** Only the statuses present. */
  orders_by_status: z.record(z.string(), count),
  /** One row per day of the period. */
  revenue_by_day: z.array(z.object({ date: z.string(), revenue: vnd, orders: count })),
  /** At most 10. */
  top_products: z.array(
    z.object({ product_id: z.string(), slug: z.string(), product_name: z.string(), quantity: count, revenue: vnd }),
  ),
  ai: aiUsageSchema.nullable(),
  tryon_conversion: z.object({ tried: count, bought: count, rate: z.number().nullable() }).nullable(),
});

export type AiUsage = z.infer<typeof aiUsageSchema>;
export type ReportSummary = z.infer<typeof reportSummarySchema>;
