// What the tabs of one browser share about the guest chat: the guest session and its conversation
// (B5 2-3: one session of 24 hours with its message counter, so a second tab does not get a
// second allowance), and which tab is answering a message right now. Kept in localStorage, so a
// closed tab does not end the chat; the store drops it when its session has run out, and when
// someone signs in. The session id opens the conversation to whoever has it, like a cookie does.
// Storage may be blocked or hold anything; the chat then lives in memory, per tab.
import { z } from "zod";

const KEY = "mirra.chat";
const TURN_KEY = "mirra.chat.turn";

const savedSchema = z.object({
  session: z.string().min(1),
  conversation: z.string().min(1).nullable(),
  /** The product the conversation was started about, and its name if ai-service knew it. */
  product: z.string().nullable(),
  productName: z.string().nullable(),
  /** The end of a used-up message limit (`reset_at`). */
  limitUntil: z.string().nullable(),
  /** When the session began (milliseconds since 1970): it ends 24 hours later. */
  created: z.number(),
  /** The guest has written in this conversation, so replacing it is worth a word. */
  said: z.boolean().optional(),
});

const turnSchema = z.object({ tab: z.string(), until: z.number() });

export type SavedChat = z.infer<typeof savedSchema>;

/**
 * The tab answering a message, as a lease: it is renewed while the answer is on its way and runs
 * out `until` that time, so a tab that is closed in the middle of an answer holds nobody up.
 */
export type Turn = z.infer<typeof turnSchema>;

export type ChatStorage = {
  read(): SavedChat | null;
  write(value: SavedChat | null): void;
  readTurn(): Turn | null;
  writeTurn(turn: Turn | null): void;
  /** Tells when ANOTHER tab changed what this keeps. Returns what stops listening. */
  watch(listener: (what: "chat" | "turn") => void): () => void;
};

function readKey<T>(key: string, schema: z.ZodType<T>): T | null {
  try {
    const text = window.localStorage.getItem(key);
    if (text === null) return null;
    return schema.safeParse(JSON.parse(text)).data ?? null;
  } catch {
    return null; // blocked, or not what was written
  }
}

function writeKey(key: string, value: unknown): void {
  try {
    if (value) window.localStorage.setItem(key, JSON.stringify(value));
    else window.localStorage.removeItem(key);
  } catch {
    // Not shared with the other tabs; this one holds it in memory.
  }
}

export const browserStorage: ChatStorage = {
  read: () => readKey(KEY, savedSchema),
  write: (value) => writeKey(KEY, value),
  readTurn: () => readKey(TURN_KEY, turnSchema),
  writeTurn: (turn) => writeKey(TURN_KEY, turn),
  watch(listener) {
    if (typeof window === "undefined") return () => {};
    const onStorage = (event: StorageEvent) => {
      // `null`: everything was cleared.
      if (event.key === KEY || event.key === null) listener("chat");
      if (event.key === TURN_KEY || event.key === null) listener("turn");
    };
    window.addEventListener("storage", onStorage);
    return () => window.removeEventListener("storage", onStorage);
  },
};
