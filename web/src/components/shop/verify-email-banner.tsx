"use client";

import { usePathname } from "next/navigation";
import { useTranslations } from "next-intl";

import {
  ResendButton,
  useResendVerification,
} from "@/components/auth/resend-verification";
import { useSession } from "@/lib/auth/context";
import type { User } from "@/lib/auth/schemas";

// These screens are about the verification already.
const SILENT_ON = ["/register", "/verify-email"];

/** Reminds a signed-in customer to verify the e-mail address (UC01). */
export function VerifyEmailBanner() {
  const { user } = useSession();
  // Keyed: another account starts without this one's "sent" note.
  return user?.role === "CUSTOMER" ? <Reminder key={user.id} user={user} /> : null;
}

function Reminder({ user }: { user: User }) {
  const t = useTranslations("verifyBanner");
  const resend = useTranslations("resend");
  const pathname = usePathname();
  // The sending lives here: once the account turns out to be verified, the banner must still be
  // there to say so, on the page where it was asked.
  const resending = useResendVerification(pathname);
  const toldHere =
    resending.data?.result === "verified" && resending.data.about === pathname;

  if (user.email_verified && !resending.isPending && !toldHere) return null;
  if (SILENT_ON.includes(pathname)) return null;
  return (
    <aside aria-label={t("label")} className="bg-info-soft text-info">
      <div className="container-page flex flex-wrap items-center justify-center gap-x-4 gap-y-1 py-2.5 text-center text-small">
        {user.email_verified ? null : <p>{t("text")}</p>}
        <ResendButton
          resend={resending}
          label={resend("action")}
          variant="link"
          size="inline"
          className="text-info underline"
        />
      </div>
    </aside>
  );
}
