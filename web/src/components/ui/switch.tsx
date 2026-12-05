import type { ComponentProps } from "react";

import { cn } from "@/lib/utils";

/**
 * An on/off switch (`role="switch"`): a square track with a square knob (B8: square corners).
 * Its name comes from `aria-label` or `aria-labelledby`; `aria-describedby` says why it is off.
 */
export function Switch({
  checked,
  onCheckedChange,
  className,
  ...props
}: Omit<ComponentProps<"button">, "onClick" | "role" | "type"> & {
  checked: boolean;
  onCheckedChange: (checked: boolean) => void;
}) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      onClick={() => onCheckedChange(!checked)}
      className={cn(
        "relative inline-flex h-6 w-11 shrink-0 items-center border transition-colors",
        "disabled:cursor-not-allowed disabled:opacity-50",
        checked ? "border-foreground bg-foreground" : "border-border bg-surface",
        className,
      )}
      {...props}
    >
      <span
        aria-hidden
        className={cn(
          "absolute top-0.5 size-4.5 bg-background shadow-float transition-[left]",
          checked ? "left-[calc(100%-1.25rem)]" : "left-0.5",
        )}
      />
    </button>
  );
}
