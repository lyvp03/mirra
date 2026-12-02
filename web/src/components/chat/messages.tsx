// The bubbles of the chat. What the assistant says is text from a model: it is written into the
// page as text, never read as HTML or turned into links.
import { useTranslations } from "next-intl";
import type { ReactNode } from "react";

import { ApiError, errorMessage } from "@/lib/api";
import { INTERRUPTED, type AssistantEntry, type Entry } from "@/lib/chat/store";

import { OutfitCardView } from "./outfit-card";
import { ProductsCardView } from "./products-card";

const BUBBLE = "max-w-[82%] rounded-chat px-3 py-2 text-small wrap-anywhere whitespace-pre-wrap";
const TOOLS = [
  "search_products",
  "get_product",
  "faq_policy",
  "recommend_size",
  "add_to_cart",
  "suggest_outfit",
  "get_my_orders",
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

export function Message({ entry, onLeave }: { entry: Entry; onLeave: () => void }) {
  const t = useTranslations("chat");
  if (entry.role === "user") {
    return (
      <p className={`${BUBBLE} self-end rounded-br-badge bg-foreground text-white`}>
        <span className="sr-only">{t("you")}: </span>
        {entry.text}
      </p>
    );
  }
  return (
    <>
      {entry.text ? <AssistantBubble>{entry.text}</AssistantBubble> : null}
      {entry.cards.map((card, index) =>
        card.type === "outfit" ? (
          <OutfitCardView key={index} card={card} onLeave={onLeave} />
        ) : (
          <ProductsCardView key={index} card={card} onLeave={onLeave} />
        ),
      )}
      {entry.pending ? <Working entry={entry} /> : null}
      {entry.error ? <Failure code={entry.error} /> : null}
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
