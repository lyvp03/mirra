"use client";

import { ShoppingBag } from "lucide-react";
import Link from "next/link";
import { useTranslations } from "next-intl";

import { Button } from "@/components/ui/button";
import { Drawer } from "@/components/ui/drawer";
import { useSession } from "@/lib/auth/context";
import { useCart, useCartActions, useMiniCart } from "@/lib/cart/context";
import { formatVnd } from "@/lib/catalog/format";
import type { FreeRule } from "@/lib/catalog/settings";

import { CartLineView } from "./cart-line";
import { FreeShippingLine } from "./free-shipping-line";
import { SkippedNotice } from "./skipped-notice";

/**
 * The cart in the header, with its count (S01 "số giỏ"), and the mini-cart it opens (S05).
 * Staff and Admin have no cart (B5 3-2: Customer).
 */
export function CartButton({ freeRules }: { freeRules: FreeRule[] | null }) {
  const t = useTranslations("cart");
  const { status } = useSession();
  const { mode, cart } = useCart();
  const mini = useMiniCart();
  const actions = useCartActions();

  // Nothing until the session is known, so a staff member never sees it flash by.
  if (status === "restoring") return <span aria-hidden className="size-11" />;
  if (mode === "none") return null;

  const count = cart?.items.length ?? 0;
  return (
    <>
      <Button
        variant="ghost"
        size="icon"
        aria-label={t("open", { count })}
        aria-haspopup="dialog"
        onClick={() => actions.showAdded(null)}
        className="relative"
      >
        <ShoppingBag aria-hidden className="size-5" />
        {count ? (
          <span
            aria-hidden
            className="absolute top-1.5 right-1 grid min-w-4 place-items-center rounded-full bg-foreground px-1 text-micro font-semibold text-white"
          >
            {count}
          </span>
        ) : null}
      </Button>
      <MiniCart open={mini.open} freeRules={freeRules} onClose={actions.closeMini} />
    </>
  );
}

function MiniCart({
  open,
  freeRules,
  onClose,
}: {
  open: boolean;
  freeRules: FreeRule[] | null;
  onClose: () => void;
}) {
  const t = useTranslations("cart");
  const { cart, isPending, error, refetch } = useCart();
  const { added } = useMiniCart();
  const items = cart?.items ?? [];
  const pieces = items.reduce((sum, line) => sum + line.quantity, 0);

  return (
    <Drawer
      open={open}
      onOpenChange={(next) => !next && onClose()}
      title={t("title", { count: items.length })}
      side="right"
      footer={
        items.length ? (
          <div className="flex flex-col gap-2">
            <p className="flex items-baseline justify-between gap-3 text-small">
              <span>{t("subtotal", { count: pieces })}</span>
              <span className="font-semibold">{formatVnd(cart?.subtotal ?? 0)}</span>
            </p>
            <p className="text-caption text-muted">{t("shippingNote")}</p>
            {/* "Thanh toán" comes with checkout (C5). */}
            <Button asChild variant="outline" className="mt-1 w-full">
              <Link href="/cart" prefetch={false} onClick={onClose}>
                {t("view")}
              </Link>
            </Button>
          </div>
        ) : null
      }
    >
      <div className="flex flex-col gap-3">
        {cart ? <FreeShippingLine subtotal={cart.subtotal} rules={freeRules} /> : null}
        {added ? (
          <p role="status" className="bg-success px-4 py-3 text-small text-white">
            {t("added", added)}
          </p>
        ) : null}
        <SkippedNotice />
        {isPending ? <p className="text-small text-muted">{t("loading")}</p> : null}
        {error && !cart ? (
          <p role="alert" className="text-small text-danger">
            {t("loadFailed")}{" "}
            <button type="button" className="underline" onClick={refetch}>
              {t("retry")}
            </button>
          </p>
        ) : null}
        {cart && !items.length ? <p className="text-small text-muted">{t("empty")}</p> : null}
        {items.length ? (
          <div aria-label={t("lines")} role="list" className="-mt-4 flex flex-col">
            {items.map((line) => (
              <div role="listitem" key={line.variant_id}>
                <CartLineView line={line} compact onLeave={onClose} />
              </div>
            ))}
          </div>
        ) : null}
      </div>
    </Drawer>
  );
}
