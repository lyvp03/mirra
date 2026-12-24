"use client";

// "Liên hệ nhân viên" (ADR 0046): the shop's contact channels that are set, and the support code
// that lets Staff read this conversation. Asking for the code is the customer's choice: nothing is
// fetched until the button is pressed, and the panel says who can read the conversation with it.
import { useMutation } from "@tanstack/react-query";
import { Copy, Headset, X } from "lucide-react";
import { useTranslations } from "next-intl";
import { Dialog } from "radix-ui";
import { useId, useState } from "react";

import { Button } from "@/components/ui/button";
import { errorMessage } from "@/lib/api";
import type { SupportChannels } from "@/lib/catalog/settings";
import { useChat } from "@/lib/chat/context";
import { contactChannels, supportMailto } from "@/lib/support/channels";

/** The header button of the shop's chat and the panel it opens. */
export function SupportControl({
  channels,
  disabled,
}: {
  /** `null`: core-api could not say which channels are set. */
  channels: SupportChannels | null;
  disabled?: boolean;
}) {
  const t = useTranslations("chat.support");
  return (
    <Dialog.Root>
      <Dialog.Trigger asChild>
        <Button variant="ghost" size="icon" aria-label={t("open")} title={t("open")} disabled={disabled}>
          <Headset aria-hidden className="size-5" />
        </Button>
      </Dialog.Trigger>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-40 bg-foreground/30" />
        <Dialog.Content className="fixed right-0 bottom-0 z-40 flex max-h-[85dvh] w-full flex-col overflow-y-auto rounded-t-chat bg-background shadow-float md:max-w-110">
          <SupportPanel channels={channels} />
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

function SupportPanel({ channels }: { channels: SupportChannels | null }) {
  const t = useTranslations("chat.support");
  const errors = useTranslations("errors");
  const chat = useChat();
  // Mounted while the panel is open: closing it forgets the code, the next press asks again
  // (ai-service answers the same code).
  const code = useMutation({ mutationFn: () => chat.supportCode() });
  const listed = channels ? contactChannels(channels) : [];
  const mailto =
    code.data && channels?.email ? supportMailto(channels.email, t("mailSubject", { code: code.data })) : null;

  return (
    <>
      <div className="flex items-start gap-3 border-b border-border px-4 py-3">
        <div className="min-w-0 flex-1">
          <Dialog.Title className="text-small font-medium">{t("title")}</Dialog.Title>
          <Dialog.Description className="text-caption text-muted">{t("intro")}</Dialog.Description>
        </div>
        <Dialog.Close asChild>
          <Button variant="ghost" size="icon" aria-label={t("close")}>
            <X aria-hidden className="size-5" />
          </Button>
        </Dialog.Close>
      </div>

      <div className="flex flex-col gap-4 p-4 text-small">
        {channels === null ? (
          <p className="text-muted">{t("unknown")}</p>
        ) : listed.length ? (
          <dl aria-label={t("channels")} className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-2">
            {listed.map((channel) => (
              <div key={channel.kind} className="contents">
                <dt className="text-muted">{t(channel.kind)}</dt>
                <dd className="min-w-0 wrap-anywhere">
                  {channel.href ? (
                    <a
                      href={channel.href}
                      {...(channel.kind === "zalo" ? { target: "_blank", rel: "noopener noreferrer" } : {})}
                      className="text-wine underline underline-offset-4"
                    >
                      {channel.text}
                    </a>
                  ) : (
                    channel.text
                  )}
                </dd>
              </div>
            ))}
          </dl>
        ) : (
          <p className="text-muted">{t("none")}</p>
        )}

        <p className="bg-ai-light px-3 py-2 text-caption">{t("warning")}</p>

        {code.data ? (
          <CodeView code={code.data} mailto={mailto} />
        ) : (
          <Button
            variant="outline"
            size="sm"
            className="self-start"
            disabled={code.isPending}
            onClick={() => code.mutate()}
          >
            {code.isPending ? t("getting") : t("get")}
          </Button>
        )}
        {code.error ? (
          <p role="alert" className="bg-danger-soft px-3 py-2 text-caption text-danger">
            {errorMessage(errors, code.error)}
          </p>
        ) : null}
      </div>
    </>
  );
}

function CodeView({ code, mailto }: { code: string; mailto: string | null }) {
  const t = useTranslations("chat.support");
  const [copy, setCopy] = useState<"idle" | "copied" | "failed">("idle");
  const label = useId();

  async function copyCode() {
    try {
      // Missing outside a secure context; the code stays on screen to copy by hand.
      if (!navigator.clipboard) throw new Error("no clipboard");
      await navigator.clipboard.writeText(code);
      setCopy("copied");
    } catch {
      setCopy("failed");
    }
  }

  return (
    <div className="flex flex-col gap-2">
      <p className="text-caption text-muted" id={label}>
        {t("code")}
      </p>
      <p aria-labelledby={label} className="font-mono text-title font-semibold tracking-widest select-all">
        {code}
      </p>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <Button variant="outline" size="sm" onClick={() => void copyCode()}>
          <Copy aria-hidden className="size-4" />
          {t("copy")}
        </Button>
        {mailto ? (
          <a href={mailto} className="text-wine underline underline-offset-4">
            {t("mail")}
          </a>
        ) : null}
      </div>
      <p role="status" className="text-caption text-muted">
        {copy === "copied" ? t("copied") : copy === "failed" ? t("copyFailed") : null}
      </p>
    </div>
  );
}
