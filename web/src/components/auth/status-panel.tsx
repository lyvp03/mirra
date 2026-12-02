import { CircleAlert, Check, Mail } from "lucide-react";
import Link from "next/link";
import type { ReactNode, Ref } from "react";

import { cn } from "@/lib/utils";

const TONES = {
  mail: { Icon: Mail, circle: "bg-surface" },
  success: { Icon: Check, circle: "bg-success-soft text-success" },
  danger: { Icon: CircleAlert, circle: "bg-danger-soft text-danger" },
};

/** A centered box saying where an e-mail link stands (S13, S14). */
export function StatusPanel({
  tone,
  title,
  titleRef,
  children,
}: {
  tone: keyof typeof TONES;
  title: ReactNode;
  /** For a panel that takes the focus when it appears. */
  titleRef?: Ref<HTMLHeadingElement>;
  children?: ReactNode;
}) {
  const { Icon, circle } = TONES[tone];
  return (
    <section
      className={cn(
        "mx-auto my-9 flex w-full max-w-md flex-col items-center gap-3.5 border border-border",
        "px-6 py-10 text-center md:my-12 md:px-8",
      )}
    >
      <span className={cn("grid size-14 place-items-center rounded-full", circle)}>
        <Icon aria-hidden className="size-5" />
      </span>
      <h1
        ref={titleRef}
        tabIndex={titleRef ? -1 : undefined}
        className="text-subtitle outline-none"
      >
        {title}
      </h1>
      {children}
    </section>
  );
}

export function PanelText({ children }: { children: ReactNode }) {
  return <p className="text-small text-muted">{children}</p>;
}

export function PanelLink({ href, children }: { href: string; children: ReactNode }) {
  return (
    <Link href={href} className="text-small underline underline-offset-4">
      {children}
    </Link>
  );
}
