// The settings editor and size charts of core-api (B5 3-4, 7-2; UC27; plan C9 D20, D21, D23).
// They mirror `core_api/src/core_api/schemas/settings.py`.
import { z } from "zod";

const actorSchema = z.object({ id: z.string(), full_name: z.string() });

export const settingItemSchema = z.object({
  key: z.string(),
  /** The prefix of the key: `tryon`, `shipping`… */
  group: z.string(),
  value: z.unknown(),
  default: z.unknown(),
  /** The shop reads it from `/settings/public`. */
  public: z.boolean(),
  /** The JSON Schema of the value; the editor is built from it (D21). */
  schema: z.record(z.string(), z.unknown()),
  updated_at: z.string().nullable(),
  /** Null: the seed or `core-worker set-setting`. */
  updated_by: actorSchema.nullable(),
});

export const settingListSchema = z.object({ items: z.array(settingItemSchema) });

/** The answer of `PUT /admin/settings/{key}`; `changed` false: the value was already this one. */
export const settingOutSchema = z.object({
  key: z.string(),
  value: z.unknown(),
  public: z.boolean(),
  changed: z.boolean(),
});

export const settingHistoryPageSchema = z.object({
  items: z.array(
    z.object({
      value: z.unknown(),
      /** Null for the first row. */
      previous: z.unknown(),
      created_at: z.string(),
      actor: actorSchema.nullable(),
    }),
  ),
  page: z.int(),
  page_size: z.int(),
  total: z.int(),
});

export type SettingItem = z.infer<typeof settingItemSchema>;
export type SettingOut = z.infer<typeof settingOutSchema>;
export type SettingHistoryPage = z.infer<typeof settingHistoryPageSchema>;

/** `{measures, rows}` as the seed writes it: a text per measure (ranges such as "82-85"). */
export const measurementsSchema = z.object({
  measures: z.array(z.string()),
  rows: z.array(z.record(z.string(), z.union([z.string(), z.number()]).transform(String))),
});

export const sizeChartDetailSchema = z.object({
  id: z.string(),
  name: z.string(),
  measurements: measurementsSchema,
});

export type Measurements = z.infer<typeof measurementsSchema>;
export type SizeChartDetail = z.infer<typeof sizeChartDetailSchema>;
/** `PUT /admin/size-charts/{id}`. */
export type SizeChartBody = { name: string; measurements: Measurements };
