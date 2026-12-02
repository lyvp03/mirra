// The chat answers of ai-service (B5 4-1, 5-2). They mirror `ai_service/schemas/chat.py`, the
// cards of `domain/cards.py` and the stream events of `services/turn.py` and `agent/runner.py`.
// Everything in them comes from the model or from tool data: it is shown as text only.
import { z } from "zod";

import type { SseFrame } from "./sse";

export const guestSessionSchema = z.object({ guest_session_id: z.string().min(1) });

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
    }),
  ),
});

export type MessageData = z.infer<typeof messageListSchema>[number];
export type ProductsCard = z.infer<typeof productsCardSchema>;
export type ProductCardItem = ProductsCard["items"][number];

export type ChatEvent =
  | { type: "token"; text: string }
  /** The output check replaced what was said (B7 6-5). */
  | { type: "message.replace"; text: string }
  | { type: "tool.start"; tool: string }
  | { type: "tool.end" }
  | { type: "card.products"; card: ProductsCard }
  | { type: "error"; code: string }
  /** The stream is complete. A guest gets no action to confirm, but it would end it too. */
  | { type: "end" };

const textData = z.object({ text: z.string() });
const toolData = z.object({ tool: z.string() });
const errorData = z.object({ code: z.string() });

/**
 * The event of one frame; `null` for those the guest chat has nothing to do with
 * (`message.start`, outfit cards, anything newer). Data that does not fit its event throws.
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
    case "error":
      return { type: event, code: errorData.parse(body()).code };
    case "message.end":
    case "action.pending":
      return { type: "end" };
    default:
      return null;
  }
}
