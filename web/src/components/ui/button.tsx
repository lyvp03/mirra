import { cva, type VariantProps } from "class-variance-authority";
import { Slot } from "radix-ui";
import type { ComponentProps } from "react";

import { cn } from "@/lib/utils";

const buttonVariants = cva(
  "inline-flex items-center justify-center gap-2 whitespace-nowrap font-medium " +
    "transition-colors disabled:pointer-events-none disabled:opacity-50",
  {
    variants: {
      variant: {
        default: "bg-foreground text-white hover:bg-foreground/85",
        outline: "border border-foreground bg-background hover:bg-surface",
        ghost: "hover:bg-surface",
        link: "text-wine underline-offset-4 hover:underline",
      },
      size: {
        default: "h-11 px-6 text-small",
        sm: "h-8 px-3 text-caption",
        icon: "size-11",
      },
    },
    defaultVariants: { variant: "default", size: "default" },
  },
);

type ButtonProps = ComponentProps<"button"> &
  VariantProps<typeof buttonVariants> & { asChild?: boolean };

export function Button({ className, variant, size, asChild, type, ...props }: ButtonProps) {
  const classes = cn(buttonVariants({ variant, size }), className);
  if (asChild) {
    return <Slot.Root className={classes} {...props} />;
  }
  // A button inside a form submits it unless told otherwise.
  return <button type={type ?? "button"} className={classes} {...props} />;
}
