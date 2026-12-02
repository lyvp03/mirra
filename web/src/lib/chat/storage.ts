// What brings the chat back after a reload: the guest session and its conversation. Kept for
// this tab only and gone when it closes, as the session id opens the conversation to whoever has
// it. Storage may be blocked or hold anything; the chat then simply starts afresh next time.
import { z } from "zod";

const KEY = "mirra.chat";

const savedSchema = z.object({
  session: z.string().min(1),
  conversation: z.string().min(1).nullable(),
  /** The product the conversation was started about, and its name if ai-service knew it. */
  product: z.string().nullable(),
  productName: z.string().nullable(),
  /** The end of a used-up message limit (`reset_at`). */
  limitUntil: z.string().nullable(),
});

export type SavedChat = z.infer<typeof savedSchema>;

export type ChatStorage = {
  read(): SavedChat | null;
  write(value: SavedChat | null): void;
};

export const tabStorage: ChatStorage = {
  read() {
    try {
      const text = window.sessionStorage.getItem(KEY);
      if (text === null) return null;
      return savedSchema.safeParse(JSON.parse(text)).data ?? null;
    } catch {
      return null; // blocked, or not what was written
    }
  },
  write(value) {
    try {
      if (value) window.sessionStorage.setItem(KEY, JSON.stringify(value));
      else window.sessionStorage.removeItem(KEY);
    } catch {
      // Not kept for a reload; the chat itself holds it in memory.
    }
  },
};
