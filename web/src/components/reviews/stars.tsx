import { Star } from "lucide-react";

import { MAX_RATING } from "@/lib/reviews/schemas";
import { cn } from "@/lib/utils";

/**
 * Five stars, as many filled as `rating` rounds to. Decoration only: the caller says the rating
 * in words beside it (or in an `aria-label`).
 */
export function Stars({ rating, className }: { rating: number; className?: string }) {
  const filled = Math.round(rating);
  return (
    <span aria-hidden className={cn("inline-flex shrink-0 items-center gap-0.5", className)}>
      {Array.from({ length: MAX_RATING }, (_, index) => (
        <Star
          key={index}
          className={cn("size-3.5", index < filled ? "fill-foreground text-foreground" : "text-border")}
        />
      ))}
    </span>
  );
}
