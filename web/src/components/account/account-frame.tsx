"use client";

import { useMutation } from "@tanstack/react-query";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useTranslations } from "next-intl";
import { useEffect, useRef, type ReactNode } from "react";

import { Breadcrumb } from "@/components/shop/breadcrumb";
import { errorMessage } from "@/lib/api";
import { useAuth, useSession } from "@/lib/auth/context";
import { loginHref } from "@/lib/auth/next";
import type { User } from "@/lib/auth/schemas";
import { cn } from "@/lib/utils";

/**
 * "Nguyễn Thu Hà" is greeted as "Thu Hà": the family name comes first. The gender fillers "Thị"
 * and "Văn" are not part of the name people are called by ("Trần Thị Bảy" is "Bảy").
 */
export function givenName(fullName: string): string {
  const words = fullName.trim().split(/\s+/);
  if (words.length < 2) return fullName.trim();
  const given = words.slice(1);
  if (given.length > 1 && FILLERS.has(given[0].toLowerCase())) given.shift();
  return given.join(" ");
}

const FILLERS = new Set(["thị", "văn"]);

/**
 * The frame of the account screens (S15, S16). The session lives in the browser only, so the
 * guard is here, after it has been restored (ADR 0015); core-api checks every request again.
 */
export function AccountFrame({ children }: { children: ReactNode }) {
  const t = useTranslations("account");
  const catalog = useTranslations("catalog");
  const orders = useTranslations("orders");
  const { status, user } = useSession();
  const router = useRouter();
  const pathname = usePathname();
  const signedInHere = useRef(false);

  useEffect(() => {
    if (status === "signedIn") signedInHere.current = true;
    // Signed out from here: back to the shop; never signed in: to the sign-in screen.
    if (status === "guest") router.replace(signedInHere.current ? "/" : loginHref(pathname));
  }, [status, router, pathname]);

  if (!user) {
    return (
      <p role="status" className="py-16 text-center text-small text-muted">
        {t("loading")}
      </p>
    );
  }

  // The section after the account, and the order code below the orders (S18).
  const section = SECTIONS.find((item) => pathname.startsWith(item.href));
  const code = /^\/account\/orders\/([^/]+)$/.exec(pathname)?.[1];
  const crumbs = [
    { label: catalog("home"), href: "/" },
    section ? { label: t("title"), href: "/account/profile" } : { label: t("title") },
    ...(section
      ? [code ? { label: t(section.label), href: section.href } : { label: t(section.label) }]
      : []),
    ...(code ? [{ label: orders("code", { code: decodeURIComponent(code) }) }] : []),
  ];
  return (
    <div className="flex flex-col gap-4 pt-4 pb-12 md:gap-6">
      <Breadcrumb crumbs={crumbs} />
      <div className="grid gap-6 md:grid-cols-[15rem_minmax(0,1fr)] md:gap-12">
        <AccountNav user={user} pathname={pathname} />
        <div className="min-w-0">{children}</div>
      </div>
    </div>
  );
}

/** The sections beside the profile, which is where "Tài khoản" opens. */
const SECTIONS = [
  { href: "/account/addresses", label: "addresses" },
  { href: "/account/orders", label: "orders" },
  { href: "/account/try-on", label: "tryOn" },
] as const;

const ITEM = "flex min-h-11 shrink-0 items-center px-3 text-small hover:bg-surface";

function AccountNav({ user, pathname }: { user: User; pathname: string }) {
  const t = useTranslations("account");
  const errors = useTranslations("errors");
  const { session } = useAuth();
  const logout = useMutation({ mutationFn: () => session.logout() });
  const links = [
    { href: "/account/profile", label: t("profile") },
    // Addresses, orders and try-on are a Customer's (B5 3-1, 3-2, 4-1); Staff and Admin have none.
    ...(user.role === "CUSTOMER"
      ? [
          { href: "/account/addresses", label: t("addresses") },
          { href: "/account/orders", label: t("orders") },
          { href: "/account/try-on", label: t("tryOn") },
        ]
      : []),
  ];
  return (
    <nav aria-label={t("menu")} className="flex min-w-0 flex-col gap-2">
      <p className="text-small md:px-3">
        {t("hello", { name: givenName(user.full_name) })}
      </p>
      <ul className="flex gap-1 overflow-x-auto md:flex-col">
        {links.map((link) => {
          const current = pathname === link.href || pathname.startsWith(`${link.href}/`);
          return (
            <li key={link.href}>
              <Link
                href={link.href}
                aria-current={current ? "page" : undefined}
                className={cn(ITEM, current && "bg-surface font-semibold")}
              >
                {link.label}
              </Link>
            </li>
          );
        })}
        <li>
          <button
            type="button"
            disabled={logout.isPending}
            onClick={() => logout.mutate()}
            className={cn(ITEM, "w-full text-left disabled:opacity-50")}
          >
            {t("signOut")}
          </button>
        </li>
      </ul>
      {logout.error ? (
        <p role="alert" className="bg-danger-soft px-3 py-2 text-caption text-danger">
          {t("signOutFailed")} {errorMessage(errors, logout.error)}
        </p>
      ) : null}
    </nav>
  );
}
