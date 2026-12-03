"use client";

import { useMutation } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useTranslations } from "next-intl";
import { useEffect, useState, type FormEvent } from "react";
import { z } from "zod";

import { Breadcrumb } from "@/components/shop/breadcrumb";
import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { TextField } from "@/components/ui/text-field";
import { ApiError, errorMessage } from "@/lib/api";
import { useSession } from "@/lib/auth/context";
import { check, emailSchema, type ValidationKey } from "@/lib/auth/forms";
import { useOrder, useOrdersApi } from "@/lib/orders/api";
import { readToken, rememberToken, tokenKey, useSessionItem } from "@/lib/orders/storage";
import { useHydrated } from "@/lib/use-hydrated";

import { CancelArea } from "./cancel-area";
import { OrderDetailView } from "./order-detail-view";
import { orderHref } from "./order-list";

/** The codes after which a new link is the only way on (UC09 1a). */
const LINK_PROBLEMS = ["NOT_FOUND", "ORDER_TOKEN_EXPIRED", "UNAUTHENTICATED"];

/**
 * Screen S10 (UC09, UC10 for a guest): the order behind the e-mail link. The token of `?token=`
 * is kept in this tab per code and taken out of the address, then sent as `X-Order-Token`
 * (B5 2-3). A signed-in Customer without a token is sent to S18: the link of their own orders
 * carries none.
 */
export function GuestTracking({
  code,
  tokenFromUrl,
}: {
  code: string;
  /** `?token=` as the server saw it; `null` once stripped. */
  tokenFromUrl: string | null;
}) {
  const t = useTranslations("orders");
  const errors = useTranslations("errors");
  const catalog = useTranslations("catalog");
  const router = useRouter();
  const { status, user } = useSession();
  const stored = useSessionItem(tokenKey(code));
  // Until hydration there is no storage to read: nothing is asked meanwhile.
  const hydrated = useHydrated();
  useEffect(() => {
    if (tokenFromUrl && readToken(code) !== tokenFromUrl) rememberToken(code, tokenFromUrl);
    if (tokenFromUrl) router.replace(`/orders/${encodeURIComponent(code)}`);
  }, [code, router, tokenFromUrl]);
  // Storage may be blocked: the token of the address then serves this page view.
  const token = hydrated ? (stored ?? tokenFromUrl) : undefined;

  const customer = status === "signedIn" && user?.role === "CUSTOMER";
  const toAccount = customer && token === null;
  useEffect(() => {
    if (toAccount) router.replace(orderHref(code));
  }, [code, router, toAccount]);

  // Asked only with a token: without one a guest gets the form, a Customer goes to S18.
  const order = useOrder(code, toAccount || status === "restoring" || !token ? undefined : token);
  const refused =
    order.error instanceof ApiError && LINK_PROBLEMS.includes(order.error.code)
      ? order.error.code
      : null;

  return (
    <div className="flex flex-col gap-4 pt-4 pb-12 md:gap-6">
      <Breadcrumb
        crumbs={[{ label: catalog("home"), href: "/" }, { label: t("track.title") }]}
      />
      {token === undefined || toAccount || (token && order.isPending) ? (
        <p role="status" className="text-small text-muted">
          {t("loading")}
        </p>
      ) : order.data ? (
        <OrderDetailView detail={order.data}>
          <CancelArea
            detail={order.data}
            orderToken={token}
            onChanged={() => void order.refetch()}
          />
        </OrderDetailView>
      ) : (
        <div className="flex max-w-xl flex-col gap-4">
          <h1 className="text-title-mobile md:text-title">{t("code", { code })}</h1>
          {refused || token === null ? (
            <ResendLink code={code} reason={token === null ? "missing" : "expired"} />
          ) : (
            <div className="flex flex-col items-start gap-2">
              <Banner tone="danger">
                {t("loadFailed")} {errorMessage(errors, order.error)}
              </Banner>
              <Button variant="outline" size="sm" onClick={() => void order.refetch()}>
                {t("retry")}
              </Button>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

const emailForm = z.object({ email: emailSchema });

/** UC09 1a: the e-mail of the order gets a new link; the answer never says whether it matched. */
function ResendLink({ code, reason }: { code: string; reason: "missing" | "expired" }) {
  const t = useTranslations("orders.track");
  const auth = useTranslations("auth.validation");
  const errors = useTranslations("errors");
  const api = useOrdersApi();
  const [email, setEmail] = useState("");
  const [invalid, setInvalid] = useState<ValidationKey | null>(null);
  const send = useMutation({ mutationFn: (value: string) => api.requestTrackingLink(code, value) });

  function submit(event: FormEvent) {
    event.preventDefault();
    if (send.isPending) return;
    const checked = check(emailForm, { email });
    setInvalid((checked.errors?.email as ValidationKey | undefined) ?? null);
    if (checked.data) send.mutate(checked.data.email);
  }

  return (
    <form
      noValidate
      onSubmit={submit}
      aria-labelledby="resend-title"
      className="flex flex-col gap-4 border border-border p-4 md:p-6"
    >
      <Banner tone="info">{t(reason)}</Banner>
      <h2 id="resend-title" className="text-subtitle">
        {t("resendTitle")}
      </h2>
      {send.isSuccess ? (
        <p role="status" className="text-small text-success">
          {t("resent")}
        </p>
      ) : (
        <>
          <TextField
            label={t("email")}
            type="email"
            name="email"
            autoComplete="email"
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            error={invalid ? auth(invalid) : undefined}
          />
          {send.error ? <Banner tone="danger">{errorMessage(errors, send.error)}</Banner> : null}
          <Button type="submit" disabled={send.isPending} aria-busy={send.isPending}>
            {send.isPending ? t("sending") : t("resend")}
          </Button>
        </>
      )}
    </form>
  );
}
