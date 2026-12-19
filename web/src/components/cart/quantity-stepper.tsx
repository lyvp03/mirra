"use client";

import { Minus, Plus } from "lucide-react";
import { useTranslations } from "next-intl";

import { cn } from "@/lib/utils";

/** − n +, between `min` and `max`. The number is read out when it changes. */
export function QuantityStepper({
  value,
  onChange,
  min = 1,
  max,
  label,
  disabled = false,
  /** Raising is not offered, e.g. on a line already above the stock. */
  noIncrease = false,
  size = "default",
}: {
  value: number;
  onChange: (value: number) => void;
  min?: number;
  max: number;
  label: string;
  disabled?: boolean;
  noIncrease?: boolean;
  size?: "default" | "sm";
}) {
  const t = useTranslations("cart");
  const box = size === "sm" ? "size-11 md:size-9" : "size-11";
  const button = cn(
    "grid place-items-center hover:bg-surface disabled:pointer-events-none disabled:opacity-40",
    box,
  );
  return (
    <div role="group" aria-label={label} className="inline-flex items-center border border-border">
      <button
        type="button"
        className={button}
        aria-label={t("decrease")}
        disabled={disabled || value <= min}
        onClick={() => onChange(value - 1)}
      >
        <Minus aria-hidden className="size-4" />
      </button>
      {/* Not an <output>: its "status" role would compete with the page's own status line. */}
      <span
        aria-live="polite"
        className={cn("grid place-items-center border-x border-border text-small", box)}
      >
        {value}
      </span>
      <button
        type="button"
        className={button}
        aria-label={t("increase")}
        disabled={disabled || noIncrease || value >= max}
        onClick={() => onChange(value + 1)}
      >
        <Plus aria-hidden className="size-4" />
      </button>
    </div>
  );
}
