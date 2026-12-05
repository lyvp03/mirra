"use client";

import { useMutation } from "@tanstack/react-query";
import { LogOut, MapPin, Package, Shirt, User, UserRound } from "lucide-react";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { DropdownMenu } from "radix-ui";

import { Button } from "@/components/ui/button";
import { errorMessage } from "@/lib/api";
import { useAuth, useSession } from "@/lib/auth/context";

// On mobile only the icon shows; the text stays readable for screen readers.
const ENTRY = "h-11 min-w-11 px-2";
const ENTRY_TEXT = "sr-only md:not-sr-only md:max-w-48 md:truncate";
const ITEM =
  "flex cursor-pointer items-center gap-2 px-3 py-2 text-small outline-none data-disabled:opacity-50 data-highlighted:bg-surface";

/** The header's way in: a link for a guest, a menu with sign-out for a signed-in user. */
export function AccountMenu() {
  const t = useTranslations("account");
  const errors = useTranslations("errors");
  const { session } = useAuth();
  const { status, user } = useSession();
  const logout = useMutation({ mutationFn: () => session.logout() });

  // Nothing until we know, so a signed-in user never sees the sign-in link flash by.
  if (status === "restoring") return <span aria-hidden className="size-11" />;

  if (!user) {
    return (
      <Button asChild variant="ghost" className={ENTRY}>
        <Link href="/login">
          <User aria-hidden className="size-5" />
          <span className={ENTRY_TEXT}>{t("signIn")}</span>
        </Link>
      </Button>
    );
  }

  return (
    <div className="relative">
      <DropdownMenu.Root modal={false} onOpenChange={(open) => open && logout.reset()}>
        <DropdownMenu.Trigger asChild>
          <Button variant="ghost" className={ENTRY}>
            <User aria-hidden className="size-5" />
            <span className={ENTRY_TEXT}>{user.full_name}</span>
          </Button>
        </DropdownMenu.Trigger>
        <DropdownMenu.Portal>
          <DropdownMenu.Content
            align="end"
            sideOffset={4}
            className="z-20 w-60 bg-background py-2 shadow-float"
          >
            <DropdownMenu.Label className="px-3 py-2 text-small">
              <span className="block truncate font-medium">{user.full_name}</span>
              <span className="block truncate text-caption text-muted">{user.email}</span>
            </DropdownMenu.Label>
            <DropdownMenu.Separator className="my-1 h-px bg-border" />
            <DropdownMenu.Item asChild className={ITEM}>
              <Link href="/account/profile">
                <UserRound aria-hidden className="size-4" />
                {t("profile")}
              </Link>
            </DropdownMenu.Item>
            {/* Addresses, orders and try-on are a Customer's (B5 3-1, 3-2, 4-1). */}
            {user.role === "CUSTOMER" ? (
              <>
                <DropdownMenu.Item asChild className={ITEM}>
                  <Link href="/account/addresses">
                    <MapPin aria-hidden className="size-4" />
                    {t("addresses")}
                  </Link>
                </DropdownMenu.Item>
                <DropdownMenu.Item asChild className={ITEM}>
                  <Link href="/account/orders">
                    <Package aria-hidden className="size-4" />
                    {t("orders")}
                  </Link>
                </DropdownMenu.Item>
                <DropdownMenu.Item asChild className={ITEM}>
                  <Link href="/account/try-on">
                    <Shirt aria-hidden className="size-4" />
                    {t("tryOn")}
                  </Link>
                </DropdownMenu.Item>
              </>
            ) : null}
            <DropdownMenu.Item
              disabled={logout.isPending}
              onSelect={() => logout.mutate()}
              className={ITEM}
            >
              <LogOut aria-hidden className="size-4" />
              {t("signOut")}
            </DropdownMenu.Item>
          </DropdownMenu.Content>
        </DropdownMenu.Portal>
      </DropdownMenu.Root>
      {logout.error ? (
        <p
          role="alert"
          className="absolute top-full right-0 z-10 w-60 bg-danger-soft px-3 py-2 text-caption text-danger"
        >
          {t("signOutFailed")} {errorMessage(errors, logout.error)}
        </p>
      ) : null}
    </div>
  );
}
