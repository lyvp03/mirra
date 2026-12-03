"use client";

import { useMutation } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useTranslations } from "next-intl";
import { useEffect, useRef, useState, type ReactNode } from "react";

import { AskMirra } from "@/components/chat/ask-mirra";
import { Button } from "@/components/ui/button";
import { errorMessage } from "@/lib/api";
import { useSession } from "@/lib/auth/context";
import { loginHref } from "@/lib/auth/next";
import { useCart, useCartActions, useRetryMerge } from "@/lib/cart/context";
import { isSelectable, type CartLine } from "@/lib/cart/schemas";
import { formatVnd } from "@/lib/catalog/format";
import { useChat, useChatAvailable } from "@/lib/chat/context";
import type { FreeRule } from "@/lib/catalog/settings";
import { writeSelection } from "@/lib/orders/storage";
import { useBottomBar } from "@/lib/use-bottom-bar";

import { CartLineView } from "./cart-line";
import { FreeShippingLine } from "./free-shipping-line";
import { SkippedNotice } from "./skipped-notice";

/**
 * Screen S06 and M-Cart (UC06.2). The lines chosen for checkout are chosen here, in the browser
 * (plan C4 rule 10), and "Thanh toán (n)" takes them to S07 (C5).
 */
export function CartScreen({ freeRules }: { freeRules: FreeRule[] | null }) {
  const t = useTranslations("cart");
  const { status } = useSession();
  const { mode, cart, isPending, error, refetch } = useCart();
  // What was left out; every new line starts chosen.
  const [unchosen, setUnchosen] = useState<Set<string>>(() => new Set());
  // A merge that failed after the sign-in is tried again here (owner, C4).
  const retryMerge = useRetryMerge();
  useEffect(() => retryMerge(), [retryMerge]);

  if (status === "restoring" || (isPending && !cart)) {
    return <Frame count={null}>{<p className="text-small text-muted">{t("loading")}</p>}</Frame>;
  }
  if (mode === "none") {
    return (
      <Frame count={null}>
        <p className="text-small">{t("customersOnly")}</p>
      </Frame>
    );
  }
  if (!cart) {
    return (
      <Frame count={null}>
        <div role="alert" className="flex flex-col items-start gap-3 text-small">
          <p>{t("loadFailed")}</p>
          {error ? <ErrorText error={error} /> : null}
          <Button variant="outline" size="sm" onClick={refetch}>
            {t("retry")}
          </Button>
        </div>
      </Frame>
    );
  }
  if (!cart.items.length) {
    return (
      <Frame count={0}>
        <SkippedNotice />
        <Empty />
      </Frame>
    );
  }

  const selectable = cart.items.filter(isSelectable);
  const chosen = selectable.filter((line) => !unchosen.has(line.variant_id));
  const everything = chosen.length === selectable.length && selectable.length > 0;
  const choose = (line: CartLine, yes: boolean) =>
    setUnchosen((before) => {
      const next = new Set(before);
      if (yes) next.delete(line.variant_id);
      else next.add(line.variant_id);
      return next;
    });

  return (
    <Frame count={cart.items.length}>
      <SkippedNotice />
      <div className="grid gap-6 pb-28 md:grid-cols-[minmax(0,1fr)_20rem] md:items-start md:pb-0 page-xl:grid-cols-[minmax(0,1fr)_25rem] page-xl:gap-12">
        <section aria-label={t("lines")} className="min-w-0">
          <div className="md:hidden">
            <FreeShippingLine subtotal={subtotalOf(chosen)} rules={freeRules} scope="selected" />
          </div>
          <SelectionBar
            chosen={chosen}
            total={cart.items.length}
            everything={everything}
            disabled={!selectable.length}
            onAll={(yes) =>
              setUnchosen(yes ? new Set() : new Set(selectable.map((line) => line.variant_id)))
            }
          />
          <ul className="flex flex-col">
            {cart.items.map((line) => (
              <li key={line.variant_id}>
                <CartLineView
                  line={line}
                  selected={isSelectable(line) && !unchosen.has(line.variant_id)}
                  onSelect={(yes) => choose(line, yes)}
                />
              </li>
            ))}
          </ul>
          <Link
            href="/products"
            prefetch={false}
            className="mt-4 inline-block py-2 text-small underline underline-offset-4"
          >
            {t("continue")}
          </Link>
        </section>
        <Summary chosen={chosen} freeRules={freeRules} guest={mode === "guest"} />
      </div>
    </Frame>
  );
}

const subtotalOf = (lines: CartLine[]) =>
  lines.reduce((sum, line) => sum + (line.unit_price ?? 0) * line.quantity, 0);
const piecesOf = (lines: CartLine[]) => lines.reduce((sum, line) => sum + line.quantity, 0);

function Frame({ count, children }: { count: number | null; children: ReactNode }) {
  const t = useTranslations("cart");
  return (
    <div className="flex flex-col gap-6 py-6 md:py-8">
      <h1 className="text-section md:text-title">
        {count === null ? t("heading") : t("title", { count })}
      </h1>
      {children}
    </div>
  );
}

function SelectionBar({
  chosen,
  total,
  everything,
  disabled,
  onAll,
}: {
  chosen: CartLine[];
  total: number;
  everything: boolean;
  disabled: boolean;
  onAll: (yes: boolean) => void;
}) {
  const t = useTranslations("cart");
  const errors = useTranslations("errors");
  const actions = useCartActions();
  const remove = useMutation({
    mutationFn: (variants: string[]) => actions.remove(variants),
  });
  return (
    <div className="flex flex-col gap-1 bg-surface px-4 py-3 max-md:mt-4">
      <div className="flex items-center justify-between gap-3">
        <label className="flex cursor-pointer items-center gap-2 text-small">
          <input
            type="checkbox"
            checked={everything}
            disabled={disabled}
            onChange={(event) => onAll(event.target.checked)}
            className="size-4 accent-foreground"
          />
          {t("selectAll", { selected: chosen.length, total })}
        </label>
        {chosen.length ? (
          <button
            type="button"
            disabled={remove.isPending}
            onClick={() => remove.mutate(chosen.map((line) => line.variant_id))}
            className="min-h-9 text-small underline underline-offset-4 disabled:opacity-40"
          >
            {t("removeSelected")}
          </button>
        ) : null}
      </div>
      {remove.error ? (
        <p role="alert" className="text-caption text-danger">
          {errorMessage(errors, remove.error)}
        </p>
      ) : null}
    </div>
  );
}

function Summary({
  chosen,
  freeRules,
  guest,
}: {
  chosen: CartLine[];
  freeRules: FreeRule[] | null;
  guest: boolean;
}) {
  const t = useTranslations("cart");
  const router = useRouter();
  const subtotal = subtotalOf(chosen);
  // On a phone the summary is fixed to the bottom: the chat button must not cover the amount.
  const bar = useRef<HTMLElement>(null);
  useBottomBar(bar);
  // The chosen lines go to the checkout through this tab's storage (plan C5 section 5).
  const checkout = () => {
    writeSelection(chosen.map((line) => line.variant_id));
    router.push("/checkout");
  };
  return (
    <div className="flex flex-col gap-4 md:sticky md:top-4">
      <section
        ref={bar}
        aria-label={t("summary")}
        className="flex flex-col gap-3 bg-surface p-4 text-small max-md:fixed max-md:inset-x-0 max-md:bottom-0 max-md:z-10 max-md:border-t max-md:border-border max-md:bg-background md:p-6"
      >
        <div className="max-md:hidden">
          <FreeShippingLine subtotal={subtotal} rules={freeRules} scope="selected" />
        </div>
        <p className="flex items-baseline justify-between gap-3">
          <span>{t("subtotal", { count: piecesOf(chosen) })}</span>
          <span className="max-md:font-semibold">{formatVnd(subtotal)}</span>
        </p>
        <p className="flex items-baseline justify-between gap-3 max-md:hidden">
          <span>{t("shippingFee")}</span>
          <span className="text-muted">{t("shippingLater")}</span>
        </p>
        <p className="flex items-baseline justify-between gap-3 border-t border-border pt-3 max-md:hidden">
          <span className="text-body">{t("total")}</span>
          <span className="text-subtitle font-semibold">{formatVnd(subtotal)}</span>
        </p>
        <Button className="w-full" disabled={!chosen.length} onClick={checkout}>
          {t("checkout", { count: chosen.length })}
        </Button>
        {guest ? (
          <p className="text-caption text-muted max-md:hidden">
            {t.rich("guestHint", {
              login: (chunks) => (
                <Link href={loginHref("/cart")} className="text-foreground underline underline-offset-2">
                  {chunks}
                </Link>
              ),
            })}
          </p>
        ) : null}
      </section>
      <AskMirra text={t("ask")} label={t("askButton")} />
    </div>
  );
}

function Empty() {
  const t = useTranslations("cart");
  const words = useTranslations("chat");
  const chat = useChat();
  const withChat = useChatAvailable();
  return (
    <section
      aria-label={t("emptyTitle")}
      className="flex flex-col items-center gap-4 border border-border px-4 py-12 text-center"
    >
      <p className="text-subtitle">{t("emptyTitle")}</p>
      <p className="max-w-md text-small text-muted">{t("emptyText")}</p>
      <div className="flex flex-wrap justify-center gap-3">
        <Button asChild>
          <Link href="/products" prefetch={false}>
            {t("browseNew")}
          </Link>
        </Button>
        {withChat ? (
          <Button variant="outline" onClick={() => chat.open(null)}>
            {words("launch")}
          </Button>
        ) : null}
      </div>
    </section>
  );
}

function ErrorText({ error }: { error: unknown }) {
  const errors = useTranslations("errors");
  return <p className="text-muted">{errorMessage(errors, error)}</p>;
}
