import { clsx, type ClassValue } from "clsx";
import { extendTailwindMerge } from "tailwind-merge";

// tailwind-merge must know the B8 type scale, or it takes `text-small` for a color and drops
// `text-white` next to it.
const twMerge = extendTailwindMerge({
  extend: {
    theme: {
      text: [
        "micro",
        "caption",
        "small",
        "body",
        "section",
        "subtitle",
        "logo-mobile",
        "logo",
        "title-mobile",
        "title",
        "hero-mobile",
        "hero",
      ],
      radius: ["badge", "chat"],
    },
  },
});

export function cn(...inputs: ClassValue[]): string {
  return twMerge(clsx(inputs));
}
