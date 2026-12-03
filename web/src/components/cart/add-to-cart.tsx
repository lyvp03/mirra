"use client";

import { useMutation } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { ApiError, errorMessage } from "@/lib/api";
import { useSession } from "@/lib/auth/context";
import { useCart, useCartActions } from "@/lib/cart/context";
import { LINE_LIMIT } from "@/lib/cart/guest";
import { LINE_MAX } from "@/lib/cart/schemas";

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
 * The quantity and "Thêm vào giỏ" of S04 (UC06.1). "Mua ngay" comes with checkout (C5). Staff and
 * Admin have no cart, so nothing is shown to them.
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
  const [quantity, setQuantity] = useState(1);
  const [missingSize, setMissingSize] = useState(false);
  const add = useMutation({
    mutationFn: (input: { id: string; color: string; size: string; quantity: number }) =>
      actions.add({ variant_id: input.id, product_slug: product.slug, quantity: input.quantity }),
    onSuccess: (_answer, input) => {
      setQuantity(1);
      actions.showAdded({ name: product.name, color: input.color, size: input.size });
    },
  });

  // While the session is restored the place is kept; Staff and Admin never get it.
  if (status === "restoring") return <div aria-hidden className="h-26" />;
  if (mode === "none") return null;

  function submit() {
    if (!variant) {
      setMissingSize(true);
      add.reset();
      return;
    }
    setMissingSize(false);
    add.mutate({ ...variant, quantity });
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
      <Button className="w-full" disabled={add.isPending} onClick={submit}>
        {add.isPending ? t("adding") : t("addToCart")}
      </Button>
      {/* Always there, so a screen reader hears the message appear. */}
      <p role="alert" className="text-caption text-danger empty:hidden">
        {missingSize && !variant
          ? t("pickSize")
          : add.error
            ? problemText(add.error)
            : null}
      </p>
    </div>
  );
}
