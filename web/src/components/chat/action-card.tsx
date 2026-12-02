"use client";

// The card of a write the assistant waits to have confirmed (S24 ConfirmCard, B5 5-2). Only
// `summary` describes it (plan C4 section 9); it comes from the model's tool call and is shown as
// text.
import Link from "next/link";
import { useTranslations } from "next-intl";
import { useEffect, useState } from "react";

import { Button } from "@/components/ui/button";
import { ApiError, errorMessage } from "@/lib/api";
import type { Decision } from "@/lib/chat/api";
import type { ActionCard } from "@/lib/chat/store";

/** The clock, ticking each second while `running`. */
function useNow(running: boolean): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!running) return;
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [running]);
  return now;
}

export function ActionCardView({
  action,
  disabled,
  onDecide,
  onLeave,
}: {
  action: ActionCard;
  /** Nothing can be sent right now (an answer on its way, a block). */
  disabled: boolean;
  onDecide: (decision: Decision) => void;
  /** A page of the shop is about to open. */
  onLeave: () => void;
}) {
  const t = useTranslations("chat.action");
  const errors = useTranslations("errors");
  const waiting = action.status === "pending";
  const now = useNow(waiting);
  const left = Date.parse(action.expiresAt) - now;
  const timedOut = waiting && !(left > 0);
  const open = waiting && !timedOut;

  function outcome(): string | null {
    if (timedOut) return errors("ACTION_EXPIRED");
    switch (action.status) {
      case "pending":
        return null;
      case "deciding":
        return t("deciding");
      case "confirmed":
        return t("confirmed");
      case "failed":
        return t("failed");
      case "rejected":
        return t("rejected");
      case "expired":
        return action.superseded ? t("superseded") : errors("ACTION_EXPIRED");
      case "decided":
        return errors("ACTION_ALREADY_DECIDED");
    }
  }
  const said = outcome();

  return (
    <section
      aria-label={t("title")}
      className="shrink-0 overflow-hidden rounded-chat border border-border text-small"
    >
      <div className="flex items-center justify-between gap-3 border-b border-border px-3 py-2 text-caption">
        <span className="font-semibold text-ai-dark">{t("title")}</span>
        {open ? (
          <span className="text-muted">
            {left >= 60_000
              ? t("expiresMinutes", { count: Math.ceil(left / 60_000) })
              : t("expiresSeconds", { count: Math.ceil(left / 1000) })}
          </span>
        ) : null}
      </div>
      <div className="flex flex-col gap-3 p-3">
        <p className="wrap-anywhere whitespace-pre-wrap">{action.summary}</p>
        {open ? (
          <div className="grid grid-cols-2 gap-2">
            <Button variant="outline" size="sm" disabled={disabled} onClick={() => onDecide("reject")}>
              {t("reject")}
            </Button>
            <Button size="sm" disabled={disabled} onClick={() => onDecide("confirm")}>
              {t("confirm")}
            </Button>
          </div>
        ) : null}
        {open && action.error ? (
          <p role="alert" className="text-caption text-danger">
            {errorMessage(errors, new ApiError(action.error, 0))}
          </p>
        ) : null}
        <div role="status" className="empty:hidden">
          {said ? (
            <p
              className={
                action.status === "confirmed"
                  ? "text-caption text-success"
                  : action.status === "failed"
                    ? "text-caption text-danger"
                    : "text-caption text-muted"
              }
            >
              {said}
            </p>
          ) : null}
        </div>
        {action.status === "confirmed" && action.tool === "add_to_cart" ? (
          <Link
            href="/cart"
            prefetch={false}
            onClick={onLeave}
            className="self-start text-caption underline underline-offset-4"
          >
            {t("viewCart")}
          </Link>
        ) : null}
      </div>
    </section>
  );
}
