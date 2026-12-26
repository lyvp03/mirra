// The bubbles of the chat. What the assistant says is text from a model: it is written into the
// page as text, never read as HTML or turned into links.
import { useTranslations } from "next-intl";
import { useId, useState, type ReactNode } from "react";

import { ApiError, errorMessage } from "@/lib/api";
import type { ProductsCard } from "@/lib/chat/schemas";
import { INTERRUPTED, type AssistantEntry, type Entry } from "@/lib/chat/store";

import { Highlighted, namesIn } from "./highlight";
import { OutfitCardView } from "./outfit-card";
import { ProductsCardView } from "./products-card";
import { OrdersCardView, StockCardView } from "./staff-cards";

const BUBBLE = "max-w-[82%] rounded-chat px-3 py-2 text-small wrap-anywhere whitespace-pre-wrap";
const TOOLS = [
  "search_products",
  "get_product",
  "faq_policy",
  "recommend_size",
  "add_to_cart",
  "suggest_outfit",
  "get_my_orders",
  // The back office's (ADR 0042).
  "list_orders",
  "update_order_status",
  "low_stock",
  "sales_report",
] as const;

export function AssistantBubble({ children }: { children: ReactNode }) {
  const t = useTranslations("chat");
  return (
    <p className={`${BUBBLE} self-start rounded-bl-badge bg-ai-light`}>
      <span className="sr-only">{t("title")}: </span>
      {children}
    </p>
  );
}

export function Message({
  entry,
  steps = false,
  onLeave,
}: {
  entry: Entry;
  /**
   * The turn ended with a confirmation card: the products it looked up on the way were steps
   * towards it, so they fold into one line (owner's decision 2026-12-03). Outfits never fold.
   */
  steps?: boolean;
  onLeave: () => void;
}) {
  const t = useTranslations("chat");
  if (entry.role === "user") {
    return (
      <p
        data-turn="user"
        className={`${BUBBLE} self-end rounded-br-badge bg-foreground text-white`}
      >
        <span className="sr-only">{t("you")}: </span>
        {entry.text}
      </p>
    );
  }
  const folded = steps ? entry.cards.filter((card) => card.type === "products") : [];
  return (
    <>
      {entry.text ? (
        <AssistantBubble>
          <Highlighted text={entry.text} names={namesIn(entry.cards)} />
        </AssistantBubble>
      ) : null}
      {entry.cards.map((card, index) =>
        card.type === "outfit" ? (
          <OutfitCardView key={index} card={card} onLeave={onLeave} />
        ) : card.type === "orders" ? (
          <OrdersCardView key={index} card={card} onLeave={onLeave} />
        ) : card.type === "stock" ? (
          <StockCardView key={index} card={card} onLeave={onLeave} />
        ) : steps || (entry.pending && card.action === "view") ? null : (
          // A search brings back more than the answer names, so its card waits for the whole
          // answer: shown before, it would drop from five products to one under the reader's eyes.
          // An `open_tryon` card has one product and opens the box as soon as it is here.
          <ProductsCardView
            key={index}
            card={card}
            onLeave={onLeave}
            said={entry.pending ? undefined : entry.text}
            // Only an answer streamed in this tab has a local id; a saved one never opens the box.
            live={entry.id.startsWith("local-")}
          />
        ),
      )}
      {folded.length ? <Lookups cards={folded} onLeave={onLeave} /> : null}
      {entry.pending ? <Working entry={entry} /> : null}
      {entry.error ? <Failure code={entry.error} /> : null}
    </>
  );
}

/**
 * The products cards of a turn that went on to a confirmation, as one quiet line with the number
 * of products looked up; a press shows the cards where they were, another hides them again. The
 * line stays once the action is decided: the lookup was only a step either way.
 */
function Lookups({ cards, onLeave }: { cards: ProductsCard[]; onLeave: () => void }) {
  const t = useTranslations("chat.card");
  const [expanded, setExpanded] = useState(false);
  const id = useId();
  const count = cards.reduce((sum, card) => sum + card.items.length, 0);
  return (
    <>
      <button
        type="button"
        aria-expanded={expanded}
        aria-controls={id}
        onClick={() => setExpanded((open) => !open)}
        className="min-h-9 self-start px-1 py-1 text-left text-caption text-muted hover:text-foreground"
      >
        {t("lookedUp", { count })}
        {" · "}
        <span className="underline underline-offset-4">
          {t(expanded ? "collapse" : "expand")}
        </span>
      </button>
      <div id={id} hidden={!expanded} className={expanded ? "flex flex-col gap-3" : undefined}>
        {expanded
          ? cards.map((card, index) => (
              <ProductsCardView key={index} card={card} onLeave={onLeave} />
            ))
          : null}
      </div>
    </>
  );
}

/** What the assistant is busy with; dots while there is nothing to read yet. */
function Working({ entry }: { entry: AssistantEntry }) {
  const t = useTranslations("chat");
  const tool = TOOLS.find((name) => name === entry.tool);
  if (!entry.tool && entry.text) return null;
  return (
    <p className="flex items-center gap-2 self-start rounded-chat rounded-bl-badge bg-ai-light px-3 py-2 text-caption text-ai-dark">
      <span aria-hidden className="flex gap-1">
        {[0, 150, 300].map((delay) => (
          <span
            key={delay}
            className="size-1.5 animate-pulse rounded-full bg-ai-dark"
            style={{ animationDelay: `${delay}ms` }}
          />
        ))}
      </span>
      <span className={entry.tool ? undefined : "sr-only"}>
        {entry.tool ? t(`tools.${tool ?? "other"}`) : t("typing")}
      </span>
    </p>
  );
}

function Failure({ code }: { code: string }) {
  const t = useTranslations("chat");
  const errors = useTranslations("errors");
  return (
    <p role="alert" className="max-w-[82%] self-start px-1 text-caption text-danger">
      {code === INTERRUPTED ? t("interrupted") : errorMessage(errors, new ApiError(code, 0))}
    </p>
  );
}
