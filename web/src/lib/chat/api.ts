// The chat routes of ai-service (B5 2-3, 4-1, 5-2): as a guest calls them, with the guest session
// in a header, and as a signed-in Customer does, with the access token.
import type { ApiClient } from "@/lib/api/client";
import { supportCodeSchema } from "@/lib/support/schemas";

import {
  conversationListSchema,
  conversationSchema,
  guestSessionSchema,
  messageListSchema,
  type MessageData,
} from "./schemas";

/** Long enough for the first conversation, which builds the assistant. */
const TIMEOUT_MS = 30_000;

export type Conversation = {
  id: string;
  page_context?: { product_slug: string; product_name: string } | null;
};

export type Decision = "confirm" | "reject";

/**
 * What the chat store needs of ai-service. `session` is the guest session; a signed-in chat has
 * none and passes the account's id, which no route reads.
 */
export type ChatApi = {
  createSession(): Promise<string>;
  /** @param product The slug of the product page the chat was opened on. */
  createConversation(session: string, product: string | null): Promise<Conversation>;
  listMessages(session: string, conversation: string): Promise<MessageData[]>;
  /** Sends a message; the answer is a stream (`readSse`). */
  send(session: string, conversation: string, content: string, signal: AbortSignal): Promise<Response>;
  /**
   * The code that lets Staff read the conversation (ADR 0046): the owner's only, the same each
   * time, formatted `XXXX-XXXX`.
   */
  supportCode(session: string, conversation: string): Promise<string>;
  /** Signed in only: the account's newest conversation, to carry on with. */
  latestConversation?(session: string): Promise<string | null>;
  /** Signed in only: confirms or rejects a waiting action; the answer is a stream. */
  decide?(session: string, action: string, decision: Decision, signal: AbortSignal): Promise<Response>;
};

const messages = (conversation: string) =>
  `/chat/conversations/${encodeURIComponent(conversation)}/messages`;
const supportCode = (conversation: string) =>
  `/chat/conversations/${encodeURIComponent(conversation)}/support-code`;

/** @param client ai-service without an access token: a guest is who the session header says. */
export function createChatApi(client: ApiClient): ChatApi {
  const as = (session: string) => ({ "X-Guest-Session": session });
  return {
    async createSession() {
      const answer = await client.request("/chat/guest-sessions", {
        method: "POST",
        schema: guestSessionSchema,
        signal: AbortSignal.timeout(TIMEOUT_MS),
      });
      return answer.guest_session_id;
    },
    createConversation(session, product) {
      return client.request("/chat/conversations", {
        method: "POST",
        body: product ? { context: { product_slug: product } } : {},
        headers: as(session),
        schema: conversationSchema,
        signal: AbortSignal.timeout(TIMEOUT_MS),
      });
    },
    listMessages(session, conversation) {
      return client.request(messages(conversation), {
        headers: as(session),
        schema: messageListSchema,
        signal: AbortSignal.timeout(TIMEOUT_MS),
      });
    },
    send(session, conversation, content, signal) {
      return client.request<Response>(messages(conversation), {
        method: "POST",
        body: { content },
        headers: { ...as(session), Accept: "text/event-stream" },
        signal,
        raw: true,
      });
    },
    async supportCode(session, conversation) {
      const answer = await client.request(supportCode(conversation), {
        method: "POST",
        headers: as(session),
        schema: supportCodeSchema,
        signal: AbortSignal.timeout(TIMEOUT_MS),
      });
      return answer.code;
    },
  };
}

/**
 * @param client ai-service with the session's access token, which `authorize` refreshes once
 *   on `UNAUTHENTICATED` before a stream opens.
 * @param account The id of the signed-in Customer; the store keeps it in place of a session.
 */
export function createUserChatApi(client: ApiClient, account: string): ChatApi {
  return {
    createSession: () => Promise.resolve(account),
    createConversation(_session, product) {
      return client.request("/chat/conversations", {
        method: "POST",
        body: product ? { context: { product_slug: product } } : {},
        schema: conversationSchema,
        signal: AbortSignal.timeout(TIMEOUT_MS),
      });
    },
    listMessages(_session, conversation) {
      return client.request(messages(conversation), {
        schema: messageListSchema,
        signal: AbortSignal.timeout(TIMEOUT_MS),
      });
    },
    send(_session, conversation, content, signal) {
      return client.request<Response>(messages(conversation), {
        method: "POST",
        body: { content },
        headers: { Accept: "text/event-stream" },
        signal,
        raw: true,
      });
    },
    async supportCode(_session, conversation) {
      const answer = await client.request(supportCode(conversation), {
        method: "POST",
        schema: supportCodeSchema,
        signal: AbortSignal.timeout(TIMEOUT_MS),
      });
      return answer.code;
    },
    async latestConversation() {
      const list = await client.request("/chat/conversations", {
        schema: conversationListSchema,
        signal: AbortSignal.timeout(TIMEOUT_MS),
      });
      return list[0]?.id ?? null;
    },
    decide(_session, action, decision, signal) {
      return client.request<Response>(
        `/chat/actions/${encodeURIComponent(action)}/${decision}`,
        { method: "POST", headers: { Accept: "text/event-stream" }, signal, raw: true },
      );
    },
  };
}
