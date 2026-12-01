import { useTranslations } from "next-intl";

import { formatVnd } from "@/lib/catalog/format";
import { cn } from "@/lib/utils";

/** The price a customer pays; beside it the price before a promotion, struck through. */
export function Price({
  price,
  salePrice,
  className,
}: {
  price: number;
  salePrice: number | null;
  className?: string;
}) {
  const t = useTranslations("catalog");
  if (salePrice === null || salePrice >= price) {
    return <p className={cn("text-small", className)}>{formatVnd(price)}</p>;
  }
  return (
    <p className={cn("flex flex-wrap items-baseline gap-x-2 text-small", className)}>
      <span className="text-sale">
        <span className="sr-only">{t("salePrice")} </span>
        {formatVnd(salePrice)}
      </span>
      <span className="text-[0.85em] text-muted">
        <span className="sr-only">{t("originalPrice")} </span>
        <s>{formatVnd(price)}</s>
      </span>
    </p>
  );
}
