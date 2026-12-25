"use client";

import { useMutation } from "@tanstack/react-query";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useTranslations } from "next-intl";
import { useEffect, useRef, type ReactNode } from "react";

import { errorMessage } from "@/lib/api";
import { canRefund, isStaff } from "@/lib/admin/forms";
import { useAuth, useSession } from "@/lib/auth/context";
import { loginHref } from "@/lib/auth/next";
import type { User } from "@/lib/auth/schemas";
import { setShopNotice } from "@/lib/shop-notice";
import { cn } from "@/lib/utils";

/**
 * The frame of the back office (A01–A07; B8 "Admin nav"): a sidebar and the page. The session
 * lives in the browser only, so the role is checked here once it is restored (ADR 0015): a guest
 * goes to the sign-in screen and comes back, a Customer goes to the shop, which says why. No data depends on this
 * check; core-api verifies every request again (B5 2-6). Desktop only (B8): at least 1024 px,
 * narrower windows scroll sideways.
 */
export function AdminFrame({ children }: { children: ReactNode }) {
  const t = useTranslations("admin");
  const { status, user } = useSession();
  const router = useRouter();
  const pathname = usePathname();
  const signedInHere = useRef(false);

  useEffect(() => {
    if (status === "signedIn") signedInHere.current = true;
    if (status === "guest") router.replace(signedInHere.current ? "/" : loginHref(pathname));
    if (status === "signedIn" && !isStaff(user)) {
      setShopNotice("staffOnly");
      router.replace("/");
    }
  }, [status, user, router, pathname]);

  if (!isStaff(user)) {
    return (
      <p role="status" className="py-16 text-center text-small text-muted">
        {t("loading")}
      </p>
    );
  }
  return (
    <div className="flex min-h-screen min-w-256">
      <Sidebar user={user} pathname={pathname} />
      <main className="min-w-0 flex-1 px-9 py-8">{children}</main>
    </div>
  );
}

const HOME = "/admin";
const ITEM = "flex min-h-11 items-center px-4 text-small hover:bg-background/60";

function Sidebar({ user, pathname }: { user: User; pathname: string }) {
  const t = useTranslations("admin");
  const errors = useTranslations("errors");
  const { session } = useAuth();
  const logout = useMutation({ mutationFn: () => session.logout() });
  const admin = user.role === "ADMIN";
  const links = [
    { href: HOME, label: t("dashboardNav") }, // ADR 0052
    { href: "/admin/orders", label: t("orders") },
    // Mirra AI for the back office (UC15, ADR 0042).
    { href: "/admin/assistant", label: t("assistantNav") },
    // A conversation a customer handed over by its support code (ADR 0046).
    { href: "/admin/support", label: t("supportNav") },
    // A08: Staff read customers, Admin also locks them (plan C9 D1).
    { href: "/admin/customers", label: t("customersNav") },
    { href: "/admin/products", label: t("productsNav") },
    ...(canRefund(user) ? [{ href: "/admin/refunds", label: t("refunds") }] : []),
    { href: "/admin/inventory", label: t("inventory") },
    { href: "/admin/inventory/ledger", label: t("ledger") },
    { href: "/admin/faqs", label: t("faqsNav") },
    // A09-A12 are the Admin's (B5 3-4, UC25-UC28); core and ai-service refuse anyone else.
    ...(admin
      ? [
          { href: "/admin/reports", label: t("reportsNav") },
          { href: "/admin/staff", label: t("staffNav") },
          { href: "/admin/settings", label: t("settingsNav") },
          { href: "/admin/traces", label: t("tracesNav") },
        ]
      : []),
  ];
  return (
    <aside className="flex w-60 shrink-0 flex-col border-r border-border bg-surface">
      <div className="flex h-16 items-center border-b border-border px-4">
        <Link href="/" className="font-logo text-logo-mobile font-bold text-wine">
          Mirra
        </Link>
        <span className="ml-2 text-caption text-muted uppercase">{t("title")}</span>
      </div>
      <nav aria-label={t("nav")} className="flex flex-1 flex-col gap-1 py-4">
        <ul className="flex flex-col">
          {links.map((link) => {
            const current =
              pathname === link.href ||
              // Every page is under the dashboard's address, and none belongs to it. The ledger is
              // its own entry, not a page under the inventory.
              (link.href !== HOME &&
                pathname.startsWith(`${link.href}/`) &&
                !links.some((o) => o !== link && o.href !== HOME && pathname.startsWith(o.href)));
            return (
              <li key={link.href}>
                <Link
                  href={link.href}
                  aria-current={current ? "page" : undefined}
                  className={cn(ITEM, current && "bg-background font-semibold")}
                >
                  {link.label}
                </Link>
              </li>
            );
          })}
        </ul>
      </nav>
      <div className="flex flex-col gap-2 border-t border-border p-4 text-small">
        <p className="wrap-anywhere font-medium">{user.full_name}</p>
        <p className="text-caption text-muted">{t(`role.${user.role === "ADMIN" ? "ADMIN" : "STAFF"}`)}</p>
        <Link href="/" className="underline underline-offset-4">
          {t("backToShop")}
        </Link>
        <button
          type="button"
          disabled={logout.isPending}
          onClick={() => logout.mutate()}
          className="text-left underline underline-offset-4 disabled:opacity-50"
        >
          {t("signOut")}
        </button>
        {logout.error ? (
          <p role="alert" className="bg-danger-soft px-3 py-2 text-caption text-danger">
            {t("signOutFailed")} {errorMessage(errors, logout.error)}
          </p>
        ) : null}
      </div>
    </aside>
  );
}
