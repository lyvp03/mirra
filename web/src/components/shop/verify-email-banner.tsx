"use client";

import { usePathname } from "next/navigation";
import { useTranslations } from "next-intl";

import { ResendVerification } from "@/components/auth/resend-verification";
import { useSession } from "@/lib/auth/context";

// These screens are about the verification already.
const SILENT_ON = ["/register", "/verify-email"];

/** Reminds a signed-in customer to verify the e-mail address (UC01). */
export function VerifyEmailBanner() {
  const t = useTranslations("verifyBanner");
  const resend = useTranslations("resend");
  const pathname = usePathname();
  const { user } = useSession();

  if (!user || user.role !== "CUSTOMER" || user.email_verified) return null;
  if (SILENT_ON.includes(pathname)) return null;
  return (
    <aside aria-label={t("label")} className="bg-info-soft text-info">
      <div className="container-page flex flex-wrap items-center justify-center gap-x-4 gap-y-1 py-2.5 text-center text-small">
        <p>{t("text")}</p>
        {/* Keyed: another account starts without this one's "sent" note. */}
        <ResendVerification
          key={user.id}
          label={resend("action")}
          variant="link"
          size="inline"
          className="text-info underline"
        />
      </div>
    </aside>
  );
}
