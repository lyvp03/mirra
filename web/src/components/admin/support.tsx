"use client";

// "Hỗ trợ khách" (ADR 0046): Staff and Admin type the support code a customer handed over and read
// that one conversation: who it was, the facts taken from stored data (products, sets, cart
// actions, order codes), then the messages, read only. No spans, prompts, costs or flags: those
// stay with A12. Everything in a message came from a person or a model: it is shown as text only.
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useTranslations } from "next-intl";
import { useId, useState, type FormEvent, type ReactNode } from "react";

import { useOrderDate } from "@/components/orders/order-detail-view";
import { Pill } from "@/components/orders/status-badge";
import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { supportHref, useSupportLookup } from "@/lib/admin/support";
import { ApiError, errorMessage } from "@/lib/api";
import { productHref } from "@/lib/chat/links";
import type { Tone } from "@/lib/orders/status";
import { normaliseSupportCode } from "@/lib/support/code";
import {
  cardNames,
  noFacts,
  type SupportFacts,
  type SupportLookup,
} from "@/lib/support/schemas";
import { cn } from "@/lib/utils";

import { PageHeader } from "./table";

const STATUS_TONE: Record<SupportFacts["cart_actions"][number]["status"], Tone> = {
  PENDING: "info",
  CONFIRMED: "success",
  REJECTED: "neutral",
  EXPIRED: "neutral",
};

/** @param code The code in the address, as typed; checked here before anything is asked. */
export function SupportScreen({ code }: { code: string }) {
  const t = useTranslations("admin.support");
  const wanted = code ? normaliseSupportCode(code) : null;
  const lookup = useSupportLookup(wanted);

  return (
    <div className="flex flex-col gap-4">
      <PageHeader title={t("title")} subtitle={t("subtitle")} />
      {/* A new code from the address starts the field again. */}
      <CodeForm key={code} initial={wanted ?? code} invalidInAddress={Boolean(code) && !wanted} />
      {wanted ? (
        lookup.isPending ? (
          <p role="status" className="py-6 text-small text-muted">
            {t("loading")}
          </p>
        ) : lookup.error ? (
          <LookupError error={lookup.error} onRetry={() => void lookup.refetch()} />
        ) : (
          <Result data={lookup.data} />
        )
      ) : null}
    </div>
  );
}

function CodeForm({ initial, invalidInAddress }: { initial: string; invalidInAddress: boolean }) {
  const t = useTranslations("admin.support");
  const router = useRouter();
  const id = useId();
  const [typed, setTyped] = useState(initial);
  const [invalid, setInvalid] = useState(invalidInAddress);

  function submit(event: FormEvent) {
    event.preventDefault();
    const code = normaliseSupportCode(typed);
    // Never asked: ai-service would only refuse it (VALIDATION_ERROR).
    if (!code) {
      setInvalid(true);
      return;
    }
    setInvalid(false);
    setTyped(code);
    router.push(supportHref(code));
  }

  return (
    <form onSubmit={submit} aria-label={t("form")} noValidate className="flex flex-wrap items-start gap-3">
      <div className="flex flex-col gap-1">
        <label htmlFor={`${id}-code`} className="text-caption font-medium">
          {t("codeLabel")}
        </label>
        <input
          id={`${id}-code`}
          value={typed}
          onChange={(event) => setTyped(event.target.value)}
          aria-invalid={invalid || undefined}
          aria-describedby={invalid ? `${id}-error` : undefined}
          placeholder={t("codeHint")}
          autoComplete="off"
          spellCheck={false}
          maxLength={20}
          className="h-9 w-60 border border-border bg-background px-2 font-mono text-small uppercase aria-invalid:border-danger"
        />
        {invalid ? (
          <p id={`${id}-error`} className="text-caption text-danger">
            {t("invalid")}
          </p>
        ) : null}
      </div>
      <Button type="submit" size="sm" variant="outline" className="mt-5">
        {t("find")}
      </Button>
    </form>
  );
}

/** `NOT_FOUND` here means the code is unknown; the rest are said as everywhere else. */
function LookupError({ error, onRetry }: { error: unknown; onRetry: () => void }) {
  const t = useTranslations("admin.support");
  const a = useTranslations("admin");
  const errors = useTranslations("errors");
  if (error instanceof ApiError && error.code === "NOT_FOUND") {
    return <Banner tone="info">{t("notFound")}</Banner>;
  }
  if (error instanceof ApiError && error.code === "VALIDATION_ERROR") {
    return <Banner tone="info">{t("invalid")}</Banner>;
  }
  return (
    <div className="flex flex-col items-start gap-2">
      <Banner tone="danger">
        {a("loadFailed")} {errorMessage(errors, error)}
      </Banner>
      <button type="button" onClick={onRetry} className="text-small underline underline-offset-4">
        {a("retry")}
      </button>
    </div>
  );
}

function Result({ data }: { data: SupportLookup }) {
  const t = useTranslations("admin.support");
  const date = useOrderDate();
  const { conversation } = data;
  return (
    <>
      <section aria-labelledby="support-who" className="flex flex-col gap-2 border border-border p-4">
        <h2 id="support-who" className="text-subtitle">
          {t("codeTitle", { code: data.code })}
        </h2>
        <dl className="grid grid-cols-[auto_1fr] gap-x-6 gap-y-1 text-small">
          <dt className="text-muted">{t("role")}</dt>
          <dd>
            <span>{t(`roles.${conversation.actor_role}`)}</span>
            {conversation.actor_role === "CUSTOMER" && conversation.user_id ? (
              <>
                {" · "}
                <Link
                  href={`/admin/customers/${encodeURIComponent(conversation.user_id)}`}
                  className="underline underline-offset-4"
                >
                  {t("customer")}
                </Link>
              </>
            ) : null}
          </dd>
          <dt className="text-muted">{t("started")}</dt>
          <dd>{date(conversation.created_at)}</dd>
          <dt className="text-muted">{t("lastMessage")}</dt>
          <dd>{conversation.last_message_at ? date(conversation.last_message_at) : "—"}</dd>
          <dt className="text-muted">{t("messageCount")}</dt>
          <dd>{conversation.message_count}</dd>
        </dl>
      </section>
      <Facts facts={data.facts} />
      <Messages messages={data.messages} />
    </>
  );
}

function Facts({ facts }: { facts: SupportFacts }) {
  const t = useTranslations("admin.support");
  return (
    <section aria-labelledby="support-facts" className="flex flex-col gap-3">
      <h2 id="support-facts" className="text-subtitle">
        {t("facts")}
      </h2>
      <p className="text-caption text-muted">{t("factsNote")}</p>
      {noFacts(facts) ? <p className="text-small text-muted">{t("noFacts")}</p> : null}
      {facts.products.length ? (
        <FactGroup title={t("products")}>
          {facts.products.map((product, index) => (
            <li key={`${product.slug}-${product.color ?? ""}-${index}`}>
              <ProductName slug={product.slug} name={product.name} />
              {product.color ? <span className="text-muted"> · {product.color}</span> : null}
            </li>
          ))}
        </FactGroup>
      ) : null}
      {facts.outfits.length ? (
        <FactGroup title={t("outfits")}>
          {facts.outfits.map((outfit, index) => (
            <li key={index}>
              <span className="text-muted">{t("setOf", { number: index + 1 })}: </span>
              {outfit.items.map((item, at) => (
                <span key={`${item.slug}-${at}`}>
                  {at ? " + " : null}
                  <ProductName slug={item.slug} name={item.name} />
                  {item.color ? <span className="text-muted"> ({item.color})</span> : null}
                </span>
              ))}
            </li>
          ))}
        </FactGroup>
      ) : null}
      {facts.cart_actions.length ? (
        <FactGroup title={t("cartActions")}>
          {facts.cart_actions.map((action, index) => (
            <li key={index} className="flex flex-wrap items-center gap-2">
              <span>
                <ProductName slug={action.slug} name={action.name ?? action.slug} />
                <span className="text-muted">
                  {" · "}
                  {t("cartLine", { color: action.color, size: action.size, quantity: action.quantity })}
                </span>
              </span>
              <Pill tone={STATUS_TONE[action.status]}>{t(`status.${action.status}`)}</Pill>
            </li>
          ))}
        </FactGroup>
      ) : null}
      {facts.order_codes.length ? (
        <FactGroup title={t("orderCodes")}>
          {facts.order_codes.map((code) => (
            <li key={code}>
              <Link
                href={`/admin/orders?${new URLSearchParams({ q: code })}`}
                className="font-mono underline underline-offset-4"
              >
                {code}
              </Link>
            </li>
          ))}
        </FactGroup>
      ) : null}
    </section>
  );
}

function FactGroup({ title, children }: { title: string; children: ReactNode }) {
  const id = useId();
  return (
    <div className="flex flex-col gap-1">
      <h3 id={id} className="text-small font-medium">
        {title}
      </h3>
      <ul aria-labelledby={id} className="flex flex-col gap-1 text-small">
        {children}
      </ul>
    </div>
  );
}

/** A product's name, a link to its shop page when the slug is one. */
function ProductName({ slug, name }: { slug: string; name: string }) {
  const href = productHref(slug);
  return href ? (
    <Link href={href} className="underline underline-offset-4">
      {name}
    </Link>
  ) : (
    <>{name}</>
  );
}

function Messages({ messages }: { messages: SupportLookup["messages"] }) {
  const t = useTranslations("admin.support");
  const date = useOrderDate();
  return (
    <section aria-labelledby="support-messages" className="flex flex-col gap-3">
      <h2 id="support-messages" className="text-subtitle">
        {t("messages")}
      </h2>
      {messages.length ? null : <p className="text-small text-muted">{t("noMessages")}</p>}
      <ol aria-labelledby="support-messages" className="flex max-w-3xl flex-col gap-2">
        {messages.map((message) => {
          const user = message.role === "USER";
          const cards = cardNames(message.cards);
          return (
            <li key={message.id} className={cn("flex flex-col gap-1", user ? "items-end" : "items-start")}>
              <p className="text-caption text-muted">
                <span className="font-semibold text-foreground">{t(`messageRoles.${message.role}`)}</span>
                {" · "}
                {date(message.created_at)}
              </p>
              {message.content ? (
                <p
                  className={cn(
                    "max-w-[82%] rounded-chat px-3 py-2 text-small whitespace-pre-wrap wrap-anywhere",
                    user ? "rounded-br-badge bg-foreground text-white" : "rounded-bl-badge bg-ai-light",
                  )}
                >
                  {message.content}
                </p>
              ) : null}
              {cards.map((names, index) => (
                <p key={index} className="max-w-[82%] border border-border px-3 py-1 text-caption">
                  {t("cardLine", { names: names.join(", ") })}
                </p>
              ))}
            </li>
          );
        })}
      </ol>
    </section>
  );
}
