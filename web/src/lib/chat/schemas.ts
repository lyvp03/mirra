// The chat answers of ai-service (B5 4-1, 5-2). They mirror `ai_service/schemas/chat.py`, the
// cards of `domain/cards.py` and the stream events of `services/turn.py` and `agent/runner.py`.
// Everything in them comes from the model or from tool data: it is shown as text only.
import { z } from "zod";

import { orderStatusSchema } from "@/lib/orders/schemas";

import type { SseFrame } from "./sse";

export const guestSessionSchema = z.object({ guest_session_id: z.string().min(1) });

/** `GET /chat/conversations`: newest first. */
export const conversationListSchema = z.array(z.object({ id: z.string().min(1) }));

export const conversationSchema = z.object({
  id: z.string().min(1),
  /** Set when the chat was opened on a product core-api knows. */
  page_context: z.object({ product_slug: z.string(), product_name: z.string() }).nullish(),
});

export const messageListSchema = z.array(
  z.object({
    id: z.string(),
    role: z.enum(["USER", "ASSISTANT"]),
    content: z.string(),
    cards: z.array(z.looseObject({ type: z.string() })).nullable(),
  }),
);

const vnd = z.int().nonnegative();

export const productsCardSchema = z.object({
  type: z.literal("products"),
  items: z.array(
    z.object({
      product_id: z.string(),
      slug: z.string(),
      name: z.string(),
      thumbnail_url: z.string(),
      price: vnd, // what a customer pays
      /**
       * Core's price before a promotion, struck through beside `price` when higher. Optional:
       * cards saved before ai-service sent it have none.
       */
      original_price: vnd.nullish(),
      sale_price: vnd.nullable(),
      in_stock: z.boolean(),
      /** Optional: cards saved before ai-service sent it cannot be tried on. */
      try_on_enabled: z.boolean().default(false),
    }),
  ),
  /** `open_tryon`: the customer asked to try on; the live card opens the box once (C10). */
  action: z.enum(["view", "open_tryon"]).catch("view"),
});

/** Sets of clothes that go together (B7 4-3, UC31), each item a variant. */
export const outfitCardSchema = z.object({
  type: z.literal("outfit"),
  outfit_id: z.string(),
  sets: z.array(
    z.object({
      index: z.int(),
      reason: z.string(),
      items: z.array(
        z.object({
          variant_id: z.string(),
          product_slug: z.string(),
          name: z.string(),
          color: z.string(),
          price: vnd,
          image_url: z.string(),
          in_stock: z.boolean(),
          try_on_enabled: z.boolean().default(false),
        }),
      ),
    }),
  ),
});

/** A write the assistant waits to have confirmed (B5 5-2): `summary` is all it says of it. */
export const pendingActionSchema = z.object({
  action_id: z.string().min(1),
  tool: z.string(),
  summary: z.string(),
  expires_at: z.string(),
});

/** How a confirmation ended (B5 5-2, ADR 0021). */
export const actionResultSchema = z.object({
  action_id: z.string().min(1),
  status: z.enum(["CONFIRMED", "REJECTED", "EXPIRED"]),
  /** The write ran and core-api accepted it. */
  ok: z.boolean(),
  summary: z.string(),
});

export type MessageData = z.infer<typeof messageListSchema>[number];
/** The back office's tables (ADR 0043): `list_orders` and `low_stock` rows. */
export const ordersCardSchema = z.object({
  type: z.literal("orders"),
  items: z.array(
    z.object({
      id: z.string(),
      code: z.string(),
      status: orderStatusSchema,
      created_at: z.string(),
      total: vnd,
      item_count: z.int().nonnegative(),
      receiver_name: z.string(),
      receiver_phone: z.string(),
      payment_method: z.string(),
      payment_status: z.string(),
      is_guest: z.boolean(),
      /** A guest's COD order that must be phoned before it is confirmed (BR13). */
      needs_call: z.boolean(),
    }),
  ),
  /** Every order the filter matches, not only the rows. */
  total: z.int().nonnegative(),
  status: z.string().nullish(),
  q: z.string().nullish(),
});

export const stockCardSchema = z.object({
  type: z.literal("stock"),
  items: z.array(
    z.object({
      variant_id: z.string(),
      product_id: z.string(),
      sku: z.string(),
      product_name: z.string(),
      color: z.string(),
      size: z.string(),
      stock: z.int().nonnegative(),
    }),
  ),
  total: z.int().nonnegative(),
});

export type ProductsCard = z.infer<typeof productsCardSchema>;
export type ProductCardItem = ProductsCard["items"][number];
export type OutfitCard = z.infer<typeof outfitCardSchema>;
export type OutfitSet = OutfitCard["sets"][number];
export type OutfitItem = OutfitSet["items"][number];
export type OrdersCard = z.infer<typeof ordersCardSchema>;
export type StockCard = z.infer<typeof stockCardSchema>;
export type ChatCard = ProductsCard | OutfitCard | OrdersCard | StockCard;
export type PendingAction = z.infer<typeof pendingActionSchema>;
export type ActionResult = z.infer<typeof actionResultSchema>;

export type ChatEvent =
  | { type: "token"; text: string }
  /** The output check replaced what was said (B7 6-5). */
  | { type: "message.replace"; text: string }
  | { type: "tool.start"; tool: string }
  | { type: "tool.end" }
  | { type: "card.products"; card: ProductsCard }
  | { type: "card.outfit"; card: OutfitCard }
  | { type: "card.orders"; card: OrdersCard }
  | { type: "card.stock"; card: StockCard }
  /** The assistant waits for a confirmation; the stream ends with it. */
  | { type: "action.pending"; action: PendingAction }
  | { type: "action.result"; result: ActionResult }
  | { type: "error"; code: string }
  /** The stream is complete. */
  | { type: "end" };

const textData = z.object({ text: z.string() });
const toolData = z.object({ tool: z.string() });
const errorData = z.object({ code: z.string() });

/**
 * The event of one frame; `null` for those the chat has nothing to do with (`message.start`,
 * anything newer). Data that does not fit its event throws.
 */
export function readEvent({ event, data }: SseFrame): ChatEvent | null {
  const body = (): unknown => JSON.parse(data);
  switch (event) {
    case "token":
    case "message.replace":
      return { type: event, text: textData.parse(body()).text };
    case "tool.start":
      return { type: event, tool: toolData.parse(body()).tool };
    case "tool.end":
      return { type: event };
    case "card.products":
      return { type: event, card: productsCardSchema.parse(body()) };
    case "card.outfit":
      return { type: event, card: outfitCardSchema.parse(body()) };
    case "card.orders":
      return { type: event, card: ordersCardSchema.parse(body()) };
    case "card.stock":
      return { type: event, card: stockCardSchema.parse(body()) };
    case "action.pending":
      return { type: event, action: pendingActionSchema.parse(body()) };
    case "action.result":
      return { type: event, result: actionResultSchema.parse(body()) };
    case "error":
      return { type: event, code: errorData.parse(body()).code };
    case "message.end":
      return { type: "end" };
    default:
      return null;
  }
}
