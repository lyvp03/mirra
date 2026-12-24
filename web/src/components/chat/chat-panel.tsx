"use client";

import { Send, SquarePen, X } from "lucide-react";
import Link from "next/link";
import { useFormatter, useTranslations } from "next-intl";
import { Dialog } from "radix-ui";
import { useEffect, useLayoutEffect, useRef, type FormEvent, type ReactNode } from "react";

import { Button } from "@/components/ui/button";
import { ApiError, errorMessage } from "@/lib/api";
import { useSession } from "@/lib/auth/context";
import type { SupportChannels } from "@/lib/catalog/settings";
import { useChat, useChatState } from "@/lib/chat/context";
import { productHref } from "@/lib/chat/links";
import {
  hasSaid,
  isShown,
  MESSAGE_LIMIT,
  type ActionCard,
  type Block,
  type Entry,
} from "@/lib/chat/store";

import { ActionCardView } from "./action-card";
import { AssistantBubble, Message } from "./messages";
import { SupportControl } from "./support-panel";

/** The questions offered while nothing has been said, on a product or in general. */
const ABOUT_PRODUCT = ["product.stock", "product.size", "product.returns"] as const;
const IN_GENERAL = ["general.party", "general.size", "general.shipping"] as const;
/** For the back office (ADR 0042): what Staff ask most; the Admin also has the sales. */
const FOR_STAFF = ["staff.ask.pending", "staff.ask.lowStock", "staff.ask.failed"] as const;
const FOR_ADMIN = [...FOR_STAFF, "staff.ask.sales"] as const;

/** Close enough to the end to keep following the answer. */
const NEAR_END = 40;
/** The air left above the start of an answer that is longer than the box. */
const ABOVE_ANSWER = 8;

/**
 * Where to scroll the transcript to: the end while the answer still fits, but never past the start
 * of the answer, so a long one (text, then cards) is read from its first line instead of being
 * thrown down to its last card. The answer is whatever follows the visitor's last message.
 */
function scrollTarget(box: HTMLElement): number {
  const end = box.scrollHeight - box.clientHeight;
  const turns = box.querySelectorAll('[data-turn="user"]');
  const answer = turns[turns.length - 1]?.nextElementSibling;
  if (!answer) return end;
  const start =
    answer.getBoundingClientRect().top - box.getBoundingClientRect().top + box.scrollTop;
  return Math.max(0, Math.min(end, start - ABOVE_ANSWER));
}

/** What is inside the chat (S24, M-Chat). */
export function ChatPanel({
  page,
  onLeave,
  embedded = false,
  support = null,
}: {
  /** The product page under the chat. */
  page: string | null;
  onLeave: () => void;
  /** On a page of its own (the back office's assistant screen) instead of in the dialog. */
  embedded?: boolean;
  /** The shop's contact channels (ADR 0046); `null`: unknown. */
  support?: SupportChannels | null;
}) {
  const t = useTranslations("chat");
  const { user } = useSession();
  const role = user?.role === "ADMIN" ? "admin" : user?.role === "STAFF" ? "staff" : null;
  const errors = useTranslations("errors");
  const chat = useChat();
  const state = useChatState();
  const {
    status,
    topic,
    messages,
    actions,
    busy,
    block,
    error,
    draft,
    askingSize,
    renewed,
    canGoBack,
    elsewhere,
  } = state;
  const input = useRef<HTMLInputElement>(null);
  const transcript = useRef<HTMLDivElement>(null);
  const following = useRef(true);
  const refocus = useRef(false);

  const ready = status === "ready" && !block;
  const said = hasSaid(state);
  const canSend = ready && !busy && !elsewhere && draft.trim() !== "";
  const topicHref = topic ? productHref(topic.slug) : null;

  useLayoutEffect(() => {
    const box = transcript.current;
    if (box && following.current) box.scrollTop = scrollTarget(box);
  }, [messages, actions, askingSize, status]);

  // The input may be locked at the moment of the press; it gets the focus once it is free.
  useEffect(() => {
    const field = input.current;
    if (refocus.current && field && !field.disabled) {
      refocus.current = false;
      field.focus();
    }
  }, [block, status, busy]);

  /** For a button that disappears once pressed: the focus goes to the input. */
  const then = (action: () => void) => () => {
    following.current = true;
    refocus.current = true;
    action();
    if (input.current && !input.current.disabled) {
      refocus.current = false;
      input.current.focus();
    }
  };

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!canSend) return;
    following.current = true;
    void chat.send();
  }

  return (
    <>
      <div className="flex shrink-0 items-center gap-3 border-b border-border px-4 py-3">
        <span
          aria-hidden
          className="grid size-8 shrink-0 place-items-center rounded-full bg-ai font-logo text-subtitle font-bold text-wine"
        >
          M
        </span>
        <div className="min-w-0 flex-1">
          {embedded ? (
            <>
              <h1 className="text-subtitle font-medium">{t("staff.title")}</h1>
              <p className="text-caption text-muted">{t("staff.subtitle")}</p>
            </>
          ) : (
            <>
              <Dialog.Title className="text-small font-medium">{t("title")}</Dialog.Title>
              <Dialog.Description className="text-caption text-muted">
                {t(role ? "staff.subtitle" : "subtitle")}
              </Dialog.Description>
            </>
          )}
        </div>
        {/* A person to turn to, once there is something to hand over; never in the back office,
            whose Staff and Admin are those people (ADR 0046). */}
        {said && !embedded ? <SupportControl channels={support} /> : null}
        {ready && said ? (
          <Button
            variant="ghost"
            size="icon"
            aria-label={t("new")}
            title={t("new")}
            disabled={busy || elsewhere}
            onClick={then(() => chat.renew(page))}
          >
            <SquarePen aria-hidden className="size-5" />
          </Button>
        ) : null}
        {embedded ? null : (
          <Dialog.Close asChild>
            <Button variant="ghost" size="icon" aria-label={t("close")}>
              <X aria-hidden className="size-5" />
            </Button>
          </Dialog.Close>
        )}
      </div>
      {topic?.name ? (
        <p className="shrink-0 truncate border-b border-border px-4 py-2 text-caption text-muted">
          {t.rich("about", {
            name: topic.name,
            link: (chunks) =>
              topicHref ? (
                <Link
                  href={topicHref}
                  prefetch={false}
                  onClick={onLeave}
                  className="text-foreground underline underline-offset-2"
                >
                  {chunks}
                </Link>
              ) : (
                chunks
              ),
          })}
        </p>
      ) : null}

      <div
        ref={transcript}
        role="log"
        aria-label={t("transcript")}
        // An answer is read once it is whole, not word by word.
        aria-busy={busy}
        tabIndex={0}
        onScroll={(event) => {
          const { scrollHeight, scrollTop, clientHeight } = event.currentTarget;
          following.current = scrollHeight - scrollTop - clientHeight < NEAR_END;
        }}
        className="flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto overscroll-contain p-4"
      >
        <AssistantBubble>{t(role ? `staff.greeting.${role}` : "greeting")}</AssistantBubble>
        {renewed && status === "ready" ? (
          <div className="flex flex-col items-center text-center text-caption text-muted">
            <p role="status">
              {topic?.name ? t("renewedAbout", { product: topic.name }) : t("renewed")}
            </p>
            {canGoBack && !said ? (
              <NoticeButton onClick={then(() => chat.goBack())}>{t("goBack")}</NoticeButton>
            ) : null}
          </div>
        ) : null}
        {arranged(messages, actions).map((item) =>
          item.kind === "entry" ? (
            <Message key={item.entry.id} entry={item.entry} steps={item.steps} onLeave={onLeave} />
          ) : (
            <ActionCardView
              key={item.action.id}
              action={item.action}
              disabled={!ready || busy || elsewhere}
              onDecide={(decision) => {
                following.current = true;
                void chat.decide(item.action.id, decision);
              }}
              onLeave={onLeave}
            />
          ),
        )}
        {askingSize ? <AssistantBubble>{t("sizeHint")}</AssistantBubble> : null}
        {status === "connecting" ? (
          <p role="status" className="text-caption text-muted">
            {t("connecting")}
          </p>
        ) : null}
        {ready && !said && !askingSize ? (
          <ul aria-label={t("suggestions")} className="flex flex-wrap gap-2">
            {(role === "admin"
              ? FOR_ADMIN
              : role === "staff"
                ? FOR_STAFF
                : topic
                  ? ABOUT_PRODUCT
                  : IN_GENERAL
            ).map((key) => (
              <li key={key}>
                <button
                  type="button"
                  disabled={elsewhere}
                  onClick={then(() => void chat.send(t(key)))}
                  className="min-h-11 rounded-full border border-ai md:min-h-9 px-3 py-1.5 text-left text-small hover:bg-ai-light disabled:opacity-50"
                >
                  {t(key)}
                </button>
              </li>
            ))}
          </ul>
        ) : null}
      </div>

      <div className="shrink-0 border-t border-border">
        {ready && !busy && said && page && page !== topic?.slug ? (
          <Notice text={t("offerText")}>
            <NoticeButton onClick={then(() => chat.askAbout(page))}>{t("offer")}</NoticeButton>
          </Notice>
        ) : null}
        {elsewhere && !block ? <Notice text={t("elsewhere")} /> : null}
        {block ? (
          <Blocked
            block={block}
            onRestart={then(() => chat.restart(page))}
            onRetry={then(() => chat.retry(page))}
            onLeave={onLeave}
          />
        ) : null}
        {error && !block ? (
          <div role="alert" className="bg-danger-soft px-4 py-2 text-caption text-danger">
            <p>{errorMessage(errors, new ApiError(error, 0))}</p>
            {status === "failed" ? (
              <NoticeButton onClick={then(() => chat.retry(page))}>{t("retry")}</NoticeButton>
            ) : null}
          </div>
        ) : null}
        <form onSubmit={submit} className="flex items-center gap-2 px-4 py-3">
          <input
            ref={input}
            data-chat-input
            aria-label={t("field")}
            placeholder={askingSize ? t("sizePlaceholder") : t("placeholder")}
            maxLength={MESSAGE_LIMIT}
            autoComplete="off"
            enterKeyHint="send"
            disabled={Boolean(block) || elsewhere}
            value={draft}
            onChange={(event) => chat.setDraft(event.target.value)}
            className="h-11 min-w-0 flex-1 rounded-full border border-border px-4 text-body hover:border-muted disabled:bg-surface md:text-small"
          />
          <Button
            type="submit"
            size="icon"
            aria-label={t("send")}
            disabled={!canSend}
            className="shrink-0 rounded-full"
          >
            <Send aria-hidden className="size-5" />
          </Button>
        </form>
      </div>
    </>
  );
}

type Line =
  | {
      kind: "entry";
      entry: Entry;
      /** A confirmation card follows the entry at once: its turn ended in that action. */
      steps: boolean;
    }
  | { kind: "action"; action: ActionCard };

/**
 * The entries with the confirmation cards among them: a card stands after the shown entries
 * that came before it; one whose place is gone ends the list. The entry right before a card is
 * the turn that asked for it (`at` counts the shown entries up to and including it), whether
 * the entries came from the stream or were read back from the saved messages.
 */
function arranged(messages: Entry[], actions: ActionCard[]): Line[] {
  const lines: Line[] = [];
  const placed = new Set<string>();
  const cardsAt = (count: number) => {
    for (const action of actions) {
      if (action.at === count && !placed.has(action.id)) {
        placed.add(action.id);
        lines.push({ kind: "action", action });
      }
    }
  };
  let shown = 0;
  cardsAt(0);
  for (const entry of messages) {
    lines.push({ kind: "entry", entry, steps: false });
    if (isShown(entry)) cardsAt(++shown);
  }
  for (const action of actions) {
    if (!placed.has(action.id)) lines.push({ kind: "action", action });
  }
  for (const [index, line] of lines.entries()) {
    if (line.kind === "entry" && lines[index + 1]?.kind === "action") line.steps = true;
  }
  return lines;
}

function Notice({ text, children }: { text: string; children?: ReactNode }) {
  return (
    <div role="status" className="bg-ai-light px-4 py-2 text-caption">
      <p>{text}</p>
      {children}
    </div>
  );
}

function NoticeButton({ onClick, children }: { onClick: () => void; children: ReactNode }) {
  return (
    <Button variant="link" size="sm" className="px-0 text-current underline" onClick={onClick}>
      {children}
    </Button>
  );
}

/** Why nothing can be sent, and the way on if there is one. */
function Blocked({
  block,
  onRestart,
  onRetry,
  onLeave,
}: {
  block: Block;
  onRestart: () => void;
  onRetry: () => void;
  onLeave: () => void;
}) {
  const t = useTranslations("chat");
  const errors = useTranslations("errors");
  const format = useFormatter();
  switch (block.kind) {
    case "limit": {
      const until = block.until ? new Date(block.until) : null;
      return (
        <Notice
          text={
            until && !Number.isNaN(until.getTime())
              ? t("limitUntil", {
                  time: format.dateTime(until, {
                    hour: "2-digit",
                    minute: "2-digit",
                    hourCycle: "h23",
                    day: "2-digit",
                    month: "2-digit",
                  }),
                })
              : errors("CHAT_LIMIT_REACHED")
          }
        />
      );
    }
    case "expired":
    case "closed":
      return (
        <Notice
          text={errors(
            block.kind === "expired" ? "GUEST_SESSION_INVALID" : "CONVERSATION_CLOSED",
          )}
        >
          <NoticeButton onClick={onRestart}>{t("restart")}</NoticeButton>
        </Notice>
      );
    case "disabled":
      return (
        <Notice text={t("disabled")}>
          <div className="flex flex-wrap items-center gap-x-4">
            <NoticeButton onClick={onRetry}>{t("retry")}</NoticeButton>
            <Link
              href="/faq"
              prefetch={false}
              onClick={onLeave}
              className="py-2 text-small underline underline-offset-4"
            >
              {t("faq")}
            </Link>
          </div>
        </Notice>
      );
  }
}
