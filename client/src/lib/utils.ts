import { type ClassValue, clsx } from "clsx";
import { extendTailwindMerge } from "tailwind-merge";

// tailwind-merge must know the DESIGN.md token scale names, otherwise e.g.
// "text-body-sm text-ink-muted" is treated as a conflict and the font size is dropped.
const twMerge = extendTailwindMerge({
  extend: {
    theme: {
      text: [
        "display-xl",
        "display-lg",
        "display-md",
        "headline",
        "card-title",
        "subhead",
        "body-lg",
        "body",
        "body-sm",
        "caption",
        "button",
        "eyebrow",
        "mono",
      ],
      spacing: ["xxs", "xs", "sm", "md", "lg", "xl", "xxl", "section"],
      radius: ["xs", "sm", "md", "lg", "xl", "2xl", "pill"],
    },
  },
});

export function cn(...inputs: ClassValue[]): string {
  return twMerge(clsx(inputs));
}
