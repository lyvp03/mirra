"use client";

import { useQueryClient } from "@tanstack/react-query";
import { Check, Copy } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useTranslations } from "next-intl";
import { useEffect, useRef, useState, type ReactNode } from "react";

import { CancelOrder } from "@/components/orders/cancel-order";
import { orderHref } from "@/components/orders/order-list";
import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { ApiError, errorMessage } from "@/lib/api";
import { useSession } from "@/lib/auth/context";
import { formatVnd } from "@/lib/catalog/format";
import { orderKey, useOrdersApi, usePayment } from "@/lib/orders/api";
import type { PaymentEvent, PaymentOut } from "@/lib/orders/schemas";
import { tokenKey, useSessionItem } from "@/lib/orders/storage";
import { useHydrated } from "@/lib/use-hydrated";

import { QrImage } from "./qr-image";

/** Past the deadline the payment is read again this often, until core-api says `CANCELLED`. */
export const EXPIRED_POLL_MS = 10_000;
/** Screen readers hear the countdown this often; the visible timer ticks every second. */
export const ANNOUNCE_EVERY_MS = 10_000;
/** How long "Đã sao chép" stays on the copy button. */
const COPIED_MS = 2_000;

/**
 * Screen S08 (UC08, UC29): the VietQR payment of an order just placed, or opened again from
 * S09, S17, S18 or S10 while the order waits. The QR is drawn from the payload, the status comes
 * over the stream (B5 6-3), and the countdown runs to `expires_at`. `PAID` leads to S09; the
 * order cancelled, by the buyer here or by the shop's clock, says so. "Đổi sang COD" of B8 is not
 * offered (ADR 0026 D4).
 */
export function PaymentScreen({
  code,
  fromPayos = false,
  pollMs = EXPIRED_POLL_MS,
}: {
  code: string;
  /** `?from=payos`: payOS sent the buyer back (D5); the stream, not the address, says if paid. */
  fromPayos?: boolean;
  /** Tests shorten it. */
  pollMs?: number;
}) {
  const t = useTranslations("payment");
  const orders = useTranslations("orders");
  const errors = useTranslations("errors");
  const router = useRouter();
  const queryClient = useQueryClient();
  const api = useOrdersApi();
  const { status, user } = useSession();
  const hydrated = useHydrated();
  const stored = useSessionItem(tokenKey(code));
  const customer = status === "signedIn" && user?.role === "CUSTOMER";
  const staff = status === "signedIn" && !customer;
  // A guest without the token of this tab has no way to ask (B5 2-3).
  const guestWithout = hydrated && status === "guest" && stored === null;
  // Who asks: a Customer with the session, a guest with the token; nobody until that is known.
  const orderToken =
    !hydrated || status === "restoring" || staff || guestWithout
      ? undefined
      : customer
        ? null
        : stored!;

  const [latest, setLatest] = useState<PaymentEvent | null>(null);
  const [now, setNow] = useState(() => Date.now());

  // Either source may be ahead of the other; a final state is final whoever said it first.
  const read = (payment: PaymentOut | undefined) => ({
    paid: latest?.status === "PAID" || payment?.status === "PAID",
    cancelled: latest?.order_status === "CANCELLED" || payment?.order_status === "CANCELLED",
    // A payment that landed after the order was cancelled and found no stock (plan C6 rule 7).
    refundDue: latest?.status === "REFUND_REQUIRED" || payment?.status === "REFUND_REQUIRED",
    expiresAt: latest?.expires_at ?? payment?.expires_at ?? null,
  });
  // Past the deadline the shop's clock cancels the order within a minute: read until it did.
  const [expiredBefore, setExpiredBefore] = useState(false);
  const payment = usePayment(code, orderToken, expiredBefore ? pollMs : false);
  const { paid, cancelled, refundDue, expiresAt } = read(payment.data);
  const vietqr = payment.data?.method === "VIETQR";
  const waiting = vietqr && !paid && !cancelled;
  const remainingMs = expiresAt ? Math.max(0, Date.parse(expiresAt) - now) : null;
  const expired = waiting && remainingMs === 0;
  if (expired !== expiredBefore) setExpiredBefore(expired); // a render-time update, no effect

  // The visible timer ticks every second while the order waits.
  const ticking = waiting && remainingMs !== null && remainingMs > 0;
  useEffect(() => {
    if (!ticking) return;
    const timer = setInterval(() => setNow(Date.now()), 1_000);
    return () => clearInterval(timer);
  }, [ticking]);

  // The stream, while there is something to wait for.
  const initialExpiry = payment.data?.expires_at ?? null;
  useEffect(() => {
    if (!waiting || orderToken === undefined) return;
    const controller = new AbortController();
    void api.openPaymentStream(code, orderToken, setLatest, controller.signal, {
      expiresAt: initialExpiry,
    });
    return () => controller.abort();
  }, [api, code, orderToken, waiting, initialExpiry]);

  // Paid: S09 shows it (the detail is read again there). Cancelled: the detail must not be stale.
  useEffect(() => {
    if (!paid && !cancelled) return;
    void queryClient.invalidateQueries({ queryKey: orderKey(code) });
    if (paid) router.replace(`/checkout/success/${encodeURIComponent(code)}`);
  }, [paid, cancelled, code, queryClient, router]);

  const orderLink = customer ? orderHref(code) : `/orders/${encodeURIComponent(code)}`;
  const viewOrder = (
    <Button asChild variant="outline">
      <Link href={orderLink}>{t("viewOrder")}</Link>
    </Button>
  );

  let body: ReactNode;
  if (staff) {
    body = <Banner tone="info">{orders("customersOnly")}</Banner>;
  } else if (guestWithout) {
    body = (
      <>
        <Banner tone="info">{t("missingToken")}</Banner>
        {viewOrder}
      </>
    );
  } else if (payment.isPending) {
    body = (
      <p role="status" className="text-small text-muted">
        {t("loading")}
      </p>
    );
  } else if (payment.error) {
    // Another customer's order, or none: the same answer (plan C5 rule 6).
    const missing = payment.error instanceof ApiError && payment.error.status === 404;
    body = (
      <>
        <Banner tone={missing ? "info" : "danger"}>
          {missing ? t("notFound") : `${t("loadFailed")} ${errorMessage(errors, payment.error)}`}
        </Banner>
        {missing ? null : (
          <Button variant="outline" onClick={() => void payment.refetch()}>
            {t("retry")}
          </Button>
        )}
      </>
    );
  } else if (!vietqr) {
    body = (
      <>
        <Banner tone="info">{t("notVietqr")}</Banner>
        {viewOrder}
      </>
    );
  } else if (paid) {
    body = (
      <p role="status" className="text-small text-success">
        {t("paid")}
      </p>
    );
  } else if (cancelled) {
    body = (
      <>
        <Banner tone="info">{t("cancelled")}</Banner>
        {refundDue && payment.data ? (
          <p className="text-small">{t("refundDue", { amount: formatVnd(payment.data.amount) })}</p>
        ) : null}
        <div className="flex flex-col gap-3 sm:flex-row">
          {viewOrder}
          <Button asChild variant="outline">
            <Link href="/products" prefetch={false}>
              {t("backToShop")}
            </Link>
          </Button>
        </div>
      </>
    );
  } else if (expired) {
    body = (
      <>
        <Banner tone="danger">{t("expired")}</Banner>
        {viewOrder}
      </>
    );
  } else {
    body = (
      <Waiting
        code={code}
        payment={payment.data}
        orderToken={orderToken ?? null}
        remainingMs={remainingMs}
        checking={fromPayos && latest === null}
        onRetry={() => void payment.refetch()}
        onChanged={() => void payment.refetch()}
      />
    );
  }

  return (
    <div className="mx-auto flex w-full max-w-md flex-col gap-6 py-6 md:py-10">
      <header className="flex flex-col gap-1">
        <h1 className="text-title-mobile md:text-title">{t("title")}</h1>
        <p className="text-small text-muted">{t("order", { code })}</p>
      </header>
      {body}
    </div>
  );
}

/** The order waits for its money: the QR, the amounts, the account, the countdown, the cancel. */
function Waiting({
  code,
  payment,
  orderToken,
  remainingMs,
  checking,
  onRetry,
  onChanged,
}: {
  code: string;
  payment: PaymentOut;
  orderToken: string | null;
  remainingMs: number | null;
  /** Back from payOS and nothing heard yet (D5). */
  checking: boolean;
  /** "Thử lại": the payment is read again, which re-creates the link (B6 5-1). */
  onRetry: () => void;
  /** After a cancel, or its refusal. */
  onChanged: () => void;
}) {
  const t = useTranslations("payment");
  const errors = useTranslations("errors");
  const payosHref =
    payment.checkout_url && /^https?:\/\//.test(payment.checkout_url) ? payment.checkout_url : null;
  const payos = payosHref ? (
    <Button asChild variant="outline" className="w-full">
      <a href={payosHref}>{t("openPayos")}</a>
    </Button>
  ) : null;
  return (
    <div className="flex flex-col gap-6">
      {checking ? (
        <p role="status" className="text-small text-info">
          {t("checking")}
        </p>
      ) : null}
      <section aria-label={t("title")} className="flex flex-col items-center gap-4 bg-surface p-4 md:p-6">
        {payment.qr_code ? (
          <>
            <QrImage
              value={payment.qr_code}
              alt={t("qrAlt", { code })}
              className="size-56"
              placeholder={
                <p role="status" className="grid size-56 place-items-center text-small text-muted">
                  {t("qrLoading")}
                </p>
              }
              fallback={<Banner tone="danger">{t("linkFailed")}</Banner>}
            />
            <p className="text-center text-caption text-muted">{t("scanHint")}</p>
          </>
        ) : (
          <div className="flex w-full flex-col gap-3">
            <Banner tone="danger">
              {t("linkFailed")}
              {payment.link_error ? ` ${errorMessage(errors, new ApiError(payment.link_error, 502))}` : null}
            </Banner>
            <Button variant="outline" className="w-full" onClick={onRetry}>
              {t("retry")}
            </Button>
          </div>
        )}
        {remainingMs !== null ? <Countdown remainingMs={remainingMs} /> : null}
      </section>

      <dl className="flex flex-col gap-3 text-small">
        <div className="flex items-baseline justify-between gap-3">
          <dt className="text-muted">{t("amount")}</dt>
          <dd className="text-subtitle font-semibold">{formatVnd(payment.amount)}</dd>
        </div>
        <div className="flex items-center justify-between gap-3">
          <dt className="text-muted">{t("content")}</dt>
          <dd className="flex flex-wrap items-center justify-end gap-2">
            <span className="font-semibold">{code}</span>
            <CopyButton text={code} />
          </dd>
        </div>
        {payment.account ? (
          <div className="flex flex-col gap-2 border-t border-border pt-3">
            <dt className="font-medium">{t("account")}</dt>
            <dd>
              <dl className="flex flex-col gap-1">
                <Row label={t("bankBin")}>{payment.account.bin}</Row>
                <Row label={t("accountNumber")}>{payment.account.account_number}</Row>
                <Row label={t("accountName")}>{payment.account.account_name}</Row>
              </dl>
            </dd>
          </div>
        ) : null}
      </dl>
      <p className="text-caption text-muted">{t("deadline", { minutes: payment.deadline_minutes })}</p>

      <div className="flex flex-col gap-3">
        {payos}
        <CancelOrder code={code} orderToken={orderToken} onCancelled={onChanged} onRefused={onChanged} />
      </div>
    </div>
  );
}

function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex items-baseline justify-between gap-3">
      <dt className="text-muted">{label}</dt>
      <dd className="wrap-anywhere text-right">{children}</dd>
    </div>
  );
}

/** mm:ss to the deadline; announced every ten seconds only, so a reader is not drowned. */
function Countdown({ remainingMs }: { remainingMs: number }) {
  const t = useTranslations("payment");
  const seconds = Math.ceil(remainingMs / 1_000);
  const coarse = Math.floor(remainingMs / ANNOUNCE_EVERY_MS) * (ANNOUNCE_EVERY_MS / 1_000);
  return (
    <div className="flex flex-col items-center gap-1">
      <span className="text-caption text-muted">{t("countdown")}</span>
      <span aria-hidden className="text-section tabular-nums">
        {pad(Math.floor(seconds / 60))}:{pad(seconds % 60)}
      </span>
      <span aria-live="polite" className="sr-only">
        {t("remaining", { minutes: Math.floor(coarse / 60), seconds: coarse % 60 })}
      </span>
    </div>
  );
}

const pad = (value: number) => String(value).padStart(2, "0");

/**
 * Puts `text` on the clipboard: the async clipboard first, else the old command on a selection
 * (in-app browsers, a page without the permission). `false` when neither worked.
 */
async function copyText(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    // Refused or missing: the fallback below.
  }
  try {
    const area = document.createElement("textarea");
    area.value = text;
    area.setAttribute("readonly", "");
    area.setAttribute("aria-hidden", "true");
    area.style.position = "fixed";
    area.style.opacity = "0";
    document.body.append(area);
    area.select();
    const done = document.execCommand("copy");
    area.remove();
    return done;
  } catch {
    return false;
  }
}

/**
 * Copies `text`; says "Đã sao chép" on the button and to screen readers for a moment, or that
 * it could not (the code stays on the screen to copy by hand).
 */
function CopyButton({ text }: { text: string }) {
  const t = useTranslations("payment");
  const [outcome, setOutcome] = useState<"copied" | "failed" | null>(null);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  useEffect(() => () => void (timer.current && clearTimeout(timer.current)), []);
  async function copy() {
    const done = await copyText(text);
    setOutcome(done ? "copied" : "failed");
    if (timer.current) clearTimeout(timer.current);
    timer.current = setTimeout(() => setOutcome(null), COPIED_MS);
  }
  const copied = outcome === "copied";
  return (
    <>
      {/* The default height (44 px) is the touch target; the small text keeps the row tidy. */}
      <Button variant="outline" className="px-3 text-small" aria-label={t("copyOf")} onClick={() => void copy()}>
        {copied ? <Check aria-hidden className="size-4" /> : <Copy aria-hidden className="size-4" />}
        {copied ? t("copied") : t("copy")}
      </Button>
      <span role="status" className={outcome === "failed" ? "text-caption text-danger" : "sr-only"}>
        {outcome === "copied" ? t("copied") : outcome === "failed" ? t("copyFailed") : null}
      </span>
    </>
  );
}
