import { Sparkles } from "lucide-react";
import type { ReactNode } from "react";

import { cn } from "@/lib/utils";

const TONES = {
  product: "bg-badge text-white",
  sale: "bg-sale text-white", // a promotion's percentage: the loudest thing on a card
  new: "bg-wine text-white", // the newest products
  ai: "bg-ai text-foreground", // anything Mirra AI does (B8)
};

export function Badge({
  tone = "product",
  className,
  children,
}: {
  tone?: keyof typeof TONES;
  className?: string;
  children: ReactNode;
}) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded-badge px-1.5 py-0.5 text-micro font-semibold",
        TONES[tone],
        className,
      )}
    >
      {tone === "ai" ? <Sparkles aria-hidden className="size-3" /> : null}
      {children}
    </span>
  );
}
