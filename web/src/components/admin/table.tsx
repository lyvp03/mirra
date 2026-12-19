"use client";

import Link from "next/link";
import { useTranslations } from "next-intl";
import type { ComponentProps, ReactNode } from "react";

import { Banner } from "@/components/ui/banner";
import { ApiError, errorMessage } from "@/lib/api";
import { cn } from "@/lib/utils";

/** The B8 `DataTable`: a grey header row, square, scrolling sideways when the window is narrow. */
export function DataTable({
  label,
  busy,
  className,
  children,
}: {
  label: string;
  busy?: boolean;
  className?: string;
  children: ReactNode;
}) {
  return (
    // `relative`: the sr-only headers are absolute and would widen the page instead of scrolling here.
    <div className="relative overflow-x-auto border border-border">
      <table aria-label={label} aria-busy={busy || undefined} className={cn("w-full text-small", className)}>
        {children}
      </table>
    </div>
  );
}

export function Th({ className, ...props }: ComponentProps<"th">) {
  return (
    <th
      scope="col"
      className={cn("bg-surface px-3 py-2 text-left text-small font-medium whitespace-nowrap text-muted", className)}
      {...props}
    />
  );
}

export function Td({ className, ...props }: ComponentProps<"td">) {
  return <td className={cn("border-t border-border px-3 py-2 align-top", className)} {...props} />;
}

/** The title line of an admin screen. */
export function PageHeader({ title, subtitle, children }: { title: string; subtitle?: string; children?: ReactNode }) {
  return (
    <header className="mb-6 flex flex-wrap items-end justify-between gap-4">
      <div className="flex flex-col gap-1">
        <h1 className="text-title">{title}</h1>
        {subtitle ? <p className="text-small text-muted">{subtitle}</p> : null}
      </div>
      {children}
    </header>
  );
}

/** The B8 `StatCard`: a label, a number, and a line under it; inside a `<dl>`. */
export function StatCard({
  label,
  value,
  note,
  tone,
}: {
  label: string;
  value: string;
  note?: ReactNode;
  tone?: "warning";
}) {
  return (
    <div className="flex flex-col gap-1 border border-border p-4">
      <dt className="text-caption text-muted">{label}</dt>
      <dd className="text-section font-medium">{value}</dd>
      {note ? <dd className={cn("text-caption", tone === "warning" ? "text-warning" : "text-muted")}>{note}</dd> : null}
    </div>
  );
}

/**
 * What a screen says while it has nothing to show: loading, "not there" (asking again would not
 * help), another refusal with a retry, or an empty list.
 */
export function ListState({
  pending,
  error,
  empty,
  onRetry,
}: {
  pending: boolean;
  error: unknown;
  /** The text for an empty answer; `null` when the answer has rows. */
  empty: string | null;
  onRetry: () => void;
}) {
  const t = useTranslations("admin");
  const errors = useTranslations("errors");
  if (pending) {
    return (
      <p role="status" className="py-6 text-small text-muted">
        {t("loading")}
      </p>
    );
  }
  if (error instanceof ApiError && error.status === 404) {
    return (
      <div className="py-4">
        <Banner tone="info">{errorMessage(errors, error)}</Banner>
      </div>
    );
  }
  if (error) {
    return (
      <div className="flex flex-col items-start gap-2 py-4">
        <Banner tone="danger">
          {t("loadFailed")} {errorMessage(errors, error)}
        </Banner>
        <button type="button" onClick={onRetry} className="text-small underline underline-offset-4">
          {t("retry")}
        </button>
      </div>
    );
  }
  if (empty !== null) {
    return <p className="py-6 text-small text-muted">{empty}</p>;
  }
  return null;
}

/** "Hiển thị 1–20 trong 41" with the previous and next page as links (the page is in the address). */
export function Pagination({
  page,
  pageSize,
  total,
  href,
}: {
  page: number;
  pageSize: number;
  total: number;
  href: (page: number) => string;
}) {
  const t = useTranslations("admin");
  const pages = Math.max(1, Math.ceil(total / pageSize));
  if (total === 0) return null;
  const from = (page - 1) * pageSize + 1;
  const to = Math.min(total, page * pageSize);
  return (
    <nav aria-label={t("pagination")} className="flex items-center justify-between gap-3 py-3 text-small">
      <span className="text-muted">{t("showing", { from, to, total })}</span>
      <div className="flex items-center gap-3">
        <PageLink href={href(page - 1)} disabled={page <= 1}>
          {t("previous")}
        </PageLink>
        <span>{t("page", { page, total: pages })}</span>
        <PageLink href={href(page + 1)} disabled={page >= pages}>
          {t("next")}
        </PageLink>
      </div>
    </nav>
  );
}

function PageLink({ href, disabled, children }: { href: string; disabled: boolean; children: string }) {
  if (disabled) {
    return (
      <span aria-disabled className="inline-flex min-h-9 items-center px-2 text-muted opacity-50">
        {children}
      </span>
    );
  }
  return (
    <Link href={href} className="inline-flex min-h-9 items-center px-2 underline underline-offset-4">
      {children}
    </Link>
  );
}

/** A row of filter tabs whose current one is in the address. */
export function FilterTabs<T extends string | undefined>({
  label,
  tabs,
  current,
}: {
  label: string;
  tabs: { value: T; label: string; href: string }[];
  current: T;
}) {
  return (
    <nav aria-label={label} className="overflow-x-auto">
      <ul className="flex gap-1 border-b border-border">
        {tabs.map((tab) => {
          const active = tab.value === current;
          return (
            <li key={tab.value ?? "all"}>
              <Link
                href={tab.href}
                aria-current={active ? "page" : undefined}
                className={cn(
                  "flex min-h-9 shrink-0 items-center border-b-2 px-3 text-small whitespace-nowrap",
                  active ? "border-foreground font-semibold" : "border-transparent text-muted hover:text-foreground",
                )}
              >
                {tab.label}
              </Link>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}
