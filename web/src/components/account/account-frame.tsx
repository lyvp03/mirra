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

/** "Nguyễn Thu Hà" is greeted as "Thu Hà": the family name comes first. */
export function givenName(fullName: string): string {
  const words = fullName.trim().split(/\s+/);
  return words.length > 1 ? words.slice(1).join(" ") : fullName.trim();
}

/**
 * The frame of the account screens (S15, S16). The session lives in the browser only, so the
 * guard is here, after it has been restored (ADR 0015); core-api checks every request again.
 */
export function AccountFrame({ children }: { children: ReactNode }) {
  const t = useTranslations("account");
  const catalog = useTranslations("catalog");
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

  const onAddresses = pathname.startsWith("/account/addresses");
  return (
    <div className="flex flex-col gap-4 pt-4 pb-12 md:gap-6">
      <Breadcrumb
        crumbs={[
          { label: catalog("home"), href: "/" },
          onAddresses ? { label: t("title"), href: "/account/profile" } : { label: t("title") },
          ...(onAddresses ? [{ label: t("addresses") }] : []),
        ]}
      />
      <div className="grid gap-6 md:grid-cols-[15rem_minmax(0,1fr)] md:gap-12">
        <AccountNav user={user} pathname={pathname} />
        <div className="min-w-0">{children}</div>
      </div>
    </div>
  );
}

const ITEM = "flex min-h-11 shrink-0 items-center px-3 text-small hover:bg-surface";

function AccountNav({ user, pathname }: { user: User; pathname: string }) {
  const t = useTranslations("account");
  const errors = useTranslations("errors");
  const { session } = useAuth();
  const logout = useMutation({ mutationFn: () => session.logout() });
  const links = [
    { href: "/account/profile", label: t("profile") },
    // Addresses are a Customer's (B5 3-1); Staff and Admin have none.
    ...(user.role === "CUSTOMER" ? [{ href: "/account/addresses", label: t("addresses") }] : []),
  ];
  return (
    <nav aria-label={t("menu")} className="flex min-w-0 flex-col gap-2">
      <p className="px-3 text-small">
        {t("hello", { name: givenName(user.full_name) })}
      </p>
      <ul className="flex gap-1 overflow-x-auto md:flex-col">
        {links.map((link) => {
          const current = pathname === link.href;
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
