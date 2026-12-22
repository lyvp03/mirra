import type { ReactNode } from "react";

import type { ChatCard } from "@/lib/chat/schemas";

/** An amount as the shop writes it ("1.190.000đ") and a list of sizes ("size S, M, L"). */
const FACTS = String.raw`\d{1,3}(?:\.\d{3})+\s?đ|[Ss]ize\s+(?:XXS|XS|S|M|L|XL|XXL|\d{2})(?:(?:,|\s+và|\s+hoặc)\s+(?:XXS|XS|S|M|L|XL|XXL|\d{2}))*`;
const AMOUNT_OR_SIZE = new RegExp(`^(?:${FACTS})$`);

/** The names of the products a turn shows in its cards: the only names it may emphasise. */
export function namesIn(cards: ChatCard[]): string[] {
  const names = new Set<string>();
  for (const card of cards) {
    if (card.type === "products") for (const item of card.items) names.add(item.name);
    if (card.type === "outfit")
      for (const set of card.sets) for (const item of set.items) names.add(item.name);
  }
  return [...names].filter((name) => name.trim() !== "");
}

const escape = (text: string) => text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

/**
 * The text of an answer with what a customer looks for in it set in bold: the product names shown
 * in the cards under it, the amounts and the sizes. The text is the model's and stays text: nothing
 * in it is read as markup. Only strings that this code matched (a card's name, a number with its
 * "đ", a size) are wrapped, so the model cannot make anything bold on its own.
 */
export function Highlighted({ text, names }: { text: string; names: string[] }): ReactNode {
  const longestFirst = [...names].sort((a, b) => b.length - a.length).map(escape);
  const pattern = new RegExp(`(${[...longestFirst, FACTS].join("|")})`, "gi");
  const known = new Set(names.map((name) => name.toLowerCase()));
  return text.split(pattern).map((part, index) => {
    // `split` with one group puts the matches at the odd places.
    if (index % 2 === 0) return part;
    if (known.has(part.toLowerCase())) {
      return (
        <strong key={index} className="font-semibold text-ai-dark">
          {part}
        </strong>
      );
    }
    return AMOUNT_OR_SIZE.test(part) ? (
      <strong key={index} className="font-semibold">
        {part}
      </strong>
    ) : (
      part
    );
  });
}

/**
 * The products of a card that the answer names, in the order it names them; all of them when it
 * names none, or while it is still being written. A search brings back eight and the stylist picks
 * two: the card shows what was said, not the whole search.
 */
export function named<T extends { name: string }>(items: T[], text: string | undefined): T[] {
  if (!text) return items;
  const lower = text.toLowerCase();
  const at = (item: T) => lower.indexOf(item.name.toLowerCase());
  const picked = items.filter((item) => item.name.trim() !== "" && at(item) >= 0);
  return picked.length ? picked.sort((a, b) => at(a) - at(b)) : items;
}
