// The chat routes of ai-service as a guest calls them (B5 2-3, 4-1).
import type { ApiClient } from "@/lib/api/client";

import { conversationSchema, guestSessionSchema, messageListSchema } from "./schemas";

/** Long enough for the first conversation, which builds the assistant. */
const TIMEOUT_MS = 30_000;

export type ChatApi = ReturnType<typeof createChatApi>;

/** @param client ai-service without an access token: a guest is who the session header says. */
export function createChatApi(client: ApiClient) {
  const as = (session: string) => ({ "X-Guest-Session": session });
  const messages = (conversation: string) =>
    `/chat/conversations/${encodeURIComponent(conversation)}/messages`;
  return {
    async createSession(): Promise<string> {
      const answer = await client.request("/chat/guest-sessions", {
        method: "POST",
        schema: guestSessionSchema,
        signal: AbortSignal.timeout(TIMEOUT_MS),
      });
      return answer.guest_session_id;
    },
    /** @param product The slug of the product page the chat was opened on. */
    createConversation(session: string, product: string | null) {
      return client.request("/chat/conversations", {
        method: "POST",
        body: product ? { context: { product_slug: product } } : {},
        headers: as(session),
        schema: conversationSchema,
        signal: AbortSignal.timeout(TIMEOUT_MS),
      });
    },
    listMessages(session: string, conversation: string) {
      return client.request(messages(conversation), {
        headers: as(session),
        schema: messageListSchema,
        signal: AbortSignal.timeout(TIMEOUT_MS),
      });
    },
    /** Sends a message; the answer is a stream (`readSse`). */
    send(session: string, conversation: string, content: string, signal: AbortSignal) {
      return client.request<Response>(messages(conversation), {
        method: "POST",
        body: { content },
        headers: { ...as(session), Accept: "text/event-stream" },
        signal,
        raw: true,
      });
    },
  };
}
