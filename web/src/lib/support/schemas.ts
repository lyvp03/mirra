// The support routes of ai-service (ADR 0046, plan `support-code`): the code a customer hands to
// the shop, and what Staff read with it. Everything in a message came from a person or a model:
// it is shown as text only.
import { z } from "zod";

import { SUPPORT_CODE } from "./code";

const codeSchema = z.string().regex(SUPPORT_CODE);

/** `POST /chat/conversations/{id}/support-code`. */
export const supportCodeSchema = z.object({ code: codeSchema });

const productSchema = z.object({
  slug: z.string(),
  name: z.string(),
  color: z.string().nullish(),
});

export const CART_ACTION_STATUSES = ["PENDING", "CONFIRMED", "REJECTED", "EXPIRED"] as const;

/** `GET /support/conversations/{code}`: Staff and Admin only, checked again by ai-service. */
export const supportLookupSchema = z.object({
  code: codeSchema,
  conversation: z.object({
    /** Staff and Admin conversations never get a code. */
    actor_role: z.enum(["GUEST", "CUSTOMER"]),
    user_id: z.string().nullable(), // null for a guest
    created_at: z.string(),
    last_message_at: z.string().nullable(),
    message_count: z.int().nonnegative(),
  }),
  /** Read from stored data, not written by a model (ADR 0046 point 4). */
  facts: z.object({
    products: z.array(productSchema),
    outfits: z.array(z.object({ items: z.array(productSchema) })),
    cart_actions: z.array(
      z.object({
        slug: z.string(),
        name: z.string().nullable(),
        color: z.string(),
        size: z.string(),
        quantity: z.int().positive(),
        status: z.enum(CART_ACTION_STATUSES),
      }),
    ),
    /** Ten-digit numbers found in the messages: text, not proof (core checks each one). */
    order_codes: z.array(z.string().regex(/^\d{10}$/)),
  }),
  messages: z.array(
    z.object({
      id: z.string(),
      role: z.enum(["USER", "ASSISTANT"]),
      content: z.string(),
      cards: z.array(z.looseObject({ type: z.string() })).nullable(),
      created_at: z.string(),
    }),
  ),
});

export type SupportLookup = z.infer<typeof supportLookupSchema>;
export type SupportFacts = SupportLookup["facts"];
export type SupportMessage = SupportLookup["messages"][number];

const named = z.object({ name: z.string() });
const productsCard = z.object({ type: z.literal("products"), items: z.array(named) });
const outfitCard = z.object({
  type: z.literal("outfit"),
  sets: z.array(z.object({ items: z.array(named) })),
});

/**
 * The names a message's cards showed the customer: one line per products card or outfit set.
 * The cards' own views offer the shop's actions (add to cart, try on), which are not Staff's to
 * press, so the back office lists the names only. A card of another shape is left out.
 */
export function cardNames(cards: SupportMessage["cards"]): string[][] {
  const lines: string[][] = [];
  for (const card of cards ?? []) {
    const products = productsCard.safeParse(card);
    if (products.success) {
      lines.push(products.data.items.map((item) => item.name));
      continue;
    }
    const outfit = outfitCard.safeParse(card);
    if (outfit.success) {
      for (const set of outfit.data.sets) lines.push(set.items.map((item) => item.name));
    }
  }
  return lines.filter((line) => line.length > 0);
}

/** Whether the lookup found nothing worth listing above the messages. */
export function noFacts(facts: SupportFacts): boolean {
  return (
    !facts.products.length &&
    !facts.outfits.length &&
    !facts.cart_actions.length &&
    !facts.order_codes.length
  );
}
