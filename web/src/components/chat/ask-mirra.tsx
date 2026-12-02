"use client";

import { Sparkles } from "lucide-react";
import { useTranslations } from "next-intl";

import { Button } from "@/components/ui/button";
import { useChat, useChatAvailable } from "@/lib/chat/context";
import { cn } from "@/lib/utils";

/** A way into the chat from within a page; nothing for those who do not see the chat. */
export function AskMirra({
  text,
  label,
  onAsk,
  className,
}: {
  text: string;
  /** The words of the button, "Ask Mirra" otherwise. */
  label?: string;
  /** Instead of opening the chat at once, e.g. to leave a dialog first. */
  onAsk?: () => void;
  className?: string;
}) {
  const t = useTranslations("chat");
  const chat = useChat();
  if (!useChatAvailable()) return null;
  return (
    <div className={cn("flex flex-col items-start gap-2 bg-ai-light p-4 text-small", className)}>
      <p>{text}</p>
      <Button
        size="sm"
        className="bg-ai text-foreground hover:bg-ai/80"
        onClick={onAsk ?? (() => chat.open(null))}
      >
        <Sparkles aria-hidden className="size-4 text-ai-dark" />
        {label ?? t("launch")}
      </Button>
    </div>
  );
}
