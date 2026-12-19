import type { ReactNode } from "react";

import { cn } from "@/lib/utils";

const TONES = {
  danger: "bg-danger-soft text-danger",
  info: "bg-info-soft text-info",
};

/** A message about what just happened; a danger one is announced at once. */
export function Banner({ tone, children }: { tone: keyof typeof TONES; children: ReactNode }) {
  return (
    <div
      role={tone === "danger" ? "alert" : "status"}
      // A refused form moves the focus here (`useShowProblem`).
      tabIndex={tone === "danger" ? -1 : undefined}
      className={cn("px-4 py-3 text-small wrap-anywhere", TONES[tone])}
    >
      {children}
    </div>
  );
}
