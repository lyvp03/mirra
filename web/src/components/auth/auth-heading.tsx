import type { ReactNode } from "react";

/** The head of the sign-in and register forms (S11, S12). */
export function AuthHeading({ title, subtitle }: { title: ReactNode; subtitle: ReactNode }) {
  return (
    <div className="flex flex-col items-center gap-1 text-center">
      <span aria-hidden className="font-logo text-section font-bold text-wine">
        Mirra
      </span>
      <h1 className="text-title-mobile md:text-title">{title}</h1>
      <p className="text-small text-muted">{subtitle}</p>
    </div>
  );
}
