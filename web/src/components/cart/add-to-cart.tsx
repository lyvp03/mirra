"use client";

import { useMutation } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useTranslations } from "next-intl";
import { useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import { ApiError, errorMessage } from "@/lib/api";
import { useSession } from "@/lib/auth/context";
import { useCart, useCartActions } from "@/lib/cart/context";
import { LINE_LIMIT } from "@/lib/cart/guest";
import { LINE_MAX } from "@/lib/cart/schemas";
import { writeSelection } from "@/lib/orders/storage";
import { useBottomBar } from "@/lib/use-bottom-bar";

import { QuantityStepper } from "./quantity-stepper";

/**
 * The text of a refused add, by code. The cap says how many are in the bag already: refused,
 * never cut down (owner, C4). Shared with the product card's quick add.
 */
export function useAddProblemText(): (error: unknown) => string {
  const t = useTranslations("product");
  const errors = useTranslations("errors");
  return (error) => {
    const count = error instanceof ApiError ? error.problem.count : null;
    if (error instanceof ApiError && error.code === LINE_LIMIT && typeof count === "number" && count) {
      return t("lineLimit", { count, max: LINE_MAX });
    }
    return errorMessage(errors, error);
  };
}

/**
 * The quantity, "Thêm vào giỏ" (UC06.1) and "Mua ngay" of S04: the latter adds the line too and
 * opens the checkout with that line alone chosen (plan C5 section 5). Staff and Admin have no
 * cart, so nothing is shown to them.
 */
export function AddToCart({
  product,
  variant,
}: {
  product: { slug: string; name: string };
  /** The colour and size chosen; `null` while no size is. */
  variant: { id: string; color: string; size: string } | null;
}) {
  const t = useTranslations("product");
  const problemText = useAddProblemText();
  const { status } = useSession();
  const { mode } = useCart();
  const actions = useCartActions();
  const router = useRouter();
  const [quantity, setQuantity] = useState(1);
  const [missingSize, setMissingSize] = useState(false);
  type Input = { id: string; color: string; size: string; quantity: number };
  const addLine = (input: Input) =>
    actions.add({ variant_id: input.id, product_slug: product.slug, quantity: input.quantity });
  const add = useMutation({
    mutationFn: addLine,
    onSuccess: (_answer, input) => {
      setQuantity(1);
      actions.showAdded({ name: product.name, color: input.color, size: input.size });
    },
  });
  const buy = useMutation({
    mutationFn: async (input: Input) => {
      await addLine(input);
      writeSelection([input.id]);
    },
    onSuccess: () => router.push("/checkout"),
  });
  const busy = add.isPending || buy.isPending;
  // On a phone the buttons sit in a bar fixed to the bottom; the chat button stands above it.
  const bar = useRef<HTMLDivElement>(null);
  // The bar is not there while the session is restored or for Staff, so the hook is told when it is.
  useBottomBar(bar, status !== "restoring" && mode !== "none");

  // While the session is restored the place is kept; Staff and Admin never get it.
  if (status === "restoring") return <div aria-hidden className="h-26" />;
  if (mode === "none") return null;

  function submit(action: typeof add | typeof buy) {
    if (!variant) {
      setMissingSize(true);
      add.reset();
      buy.reset();
      return;
    }
    setMissingSize(false);
    action.mutate({ ...variant, quantity });
  }

  return (
    <div className="flex flex-col gap-3">
      <div className="flex items-center gap-4">
        <span className="text-small">{t("quantity")}</span>
        <QuantityStepper
          value={quantity}
          max={LINE_MAX}
          label={t("quantity")}
          size="sm"
          onChange={setQuantity}
        />
      </div>
      {/* One set of buttons: a bar fixed to the bottom below md, in the page from md. */}
      <div
        ref={bar}
        className="max-md:fixed max-md:inset-x-0 max-md:bottom-0 max-md:z-20 max-md:border-t max-md:border-border max-md:bg-background max-md:p-4 max-md:pb-[max(1rem,env(safe-area-inset-bottom))]"
      >
        <div className="grid grid-cols-2 gap-3">
          <Button variant="outline" disabled={busy} onClick={() => submit(add)}>
            {add.isPending ? t("adding") : t("addToCart")}
          </Button>
          <Button disabled={busy} onClick={() => submit(buy)}>
            {buy.isPending ? t("buying") : t("buyNow")}
          </Button>
        </div>
        {/* Always there, so a screen reader hears the message appear. */}
        <p role="alert" className="text-caption text-danger empty:hidden max-md:mt-2 md:mt-3">
          {missingSize && !variant
            ? t("pickSize")
            : (add.error ?? buy.error)
              ? problemText(add.error ?? buy.error)
              : null}
        </p>
      </div>
    </div>
  );
}
