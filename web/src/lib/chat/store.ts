/**
 * The guest chat of this tab (S24, B5 5-2): the guest session, the conversation and the answer on
 * its way. It lives outside the panel, so closing the panel or changing pages loses nothing. The
 * session and the conversation are shared with the other tabs of the browser through the
 * storage: a change in one is followed by the others, and only one tab answers a message at a
 * time.
 */
import { ApiError } from "@/lib/api/errors";

import type { ChatApi } from "./api";
import { productsCardSchema, readEvent, type MessageData, type ProductsCard } from "./schemas";
import { readSse } from "./sse";
import type { ChatStorage, SavedChat, Turn } from "./storage";

/** The longest message the assistant reads (guardrail R1, B7 6-3). */
export const MESSAGE_LIMIT = 2000;
/** A stream silent for this long is lost: the server pings every 15 seconds (B5 6-1). */
const STALL_MS = 45_000;
/** Not a server code: the stream ended before the answer did. */
export const INTERRUPTED = "INTERRUPTED";
/** A guest session lasts 24 hours (B5 2-3). */
export const SESSION_MS = 24 * 60 * 60 * 1000;
// The turn of a tab is a lease: renewed while it waits for an answer, over soon after the tab is
// gone. `SETTLE_MS` lets a turn taken by two tabs at once be seen by both before either goes on.
const LEASE_MS = 10_000;
const RENEW_MS = 2_000;
const SETTLE_MS = 40;

export type UserEntry = { id: string; role: "user"; text: string };
export type AssistantEntry = {
  id: string;
  role: "assistant";
  text: string;
  cards: ProductsCard[];
  /** The tool at work, for the status line. */
  tool: string | null;
  /** The answer is still on its way. */
  pending: boolean;
  /** Why it did not arrive. */
  error: string | null;
};
export type Entry = UserEntry | AssistantEntry;

/** Why nothing can be sent. */
export type Block =
  | { kind: "limit"; until: string | null }
  | { kind: "expired" }
  | { kind: "closed" }
  | { kind: "disabled" };

export type ChatState = {
  open: boolean;
  /** `idle`: nothing has been asked of ai-service yet. */
  status: "idle" | "connecting" | "ready" | "failed";
  /** The product the conversation was started about. */
  topic: { slug: string; name: string | null } | null;
  messages: Entry[];
  /** A message is being answered. */
  busy: boolean;
  block: Block | null;
  /** The code of a failed connection or sending; trying again may work. */
  error: string | null;
  draft: string;
  /** Opened to ask for a size: the panel asks for the measurements. */
  askingSize: boolean;
  /** A conversation that had messages was replaced by this one. */
  renewed: boolean;
  /** Another tab is waiting for an answer: nothing can be sent from here until it is in. */
  elsewhere: boolean;
};

export const CLOSED_CHAT: ChatState = {
  open: false,
  status: "idle",
  topic: null,
  messages: [],
  busy: false,
  block: null,
  error: null,
  draft: "",
  askingSize: false,
  renewed: false,
  elsewhere: false,
};

export type Chat = {
  getState(): ChatState;
  subscribe(listener: () => void): () => void;
  /** Opens the panel. `page` is the product page the guest is on. */
  open(page: string | null): void;
  /** Opens the panel to ask about this product, in a conversation about it. */
  askAbout(product: string, options?: { size?: boolean }): void;
  /** The page under the open panel: a conversation with nothing said yet follows it. */
  visit(page: string | null): void;
  close(): void;
  setDraft(draft: string): void;
  /** Sends `text`, or what is typed. Never fails; the state says what happened. */
  send(text?: string): Promise<void>;
  /** After a failed connection. */
  retry(page: string | null): void;
  /** A new conversation, after one that expired or closed. */
  restart(page: string | null): void;
  /** Drops everything, the stored session included: someone signed in. */
  forget(): void;
};

export type ChatOptions = {
  now?: () => number;
  stallMs?: number;
  /** How long a turn lasts without being renewed, how often it is, and the wait for a rival. */
  leaseMs?: number;
  renewMs?: number;
  settleMs?: number;
};

const sleep = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms));

export const hasSaid = (state: ChatState) => state.messages.some(({ role }) => role === "user");

export function createChat(api: ChatApi, storage: ChatStorage, options: ChatOptions = {}): Chat {
  const {
    now = Date.now,
    stallMs = STALL_MS,
    leaseMs = LEASE_MS,
    renewMs = RENEW_MS,
    settleMs = SETTLE_MS,
  } = options;
  const tab = Math.random().toString(36).slice(2);
  const listeners = new Set<() => void>();
  let state = CLOSED_CHAT;
  let saved: SavedChat | null | undefined; // read from the storage when first needed
  let run = 0; // answers of an abandoned conversation are ignored
  let owner = 0; // and those of a forgotten guest
  let asking: Promise<string> | null = null; // the guest session being asked for
  let stream: AbortController | null = null;
  let again: (() => void) | null = null; // the connection to try once more
  let entries = 0;
  let waiting: ReturnType<typeof setTimeout> | undefined; // when another tab's turn runs out
  let missed = false; // another tab changed the chat while an answer was on its way
  let visited: string | null | undefined; // the last page this tab showed with the chat open

  function publish(change: Partial<ChatState>) {
    state = { ...state, ...change };
    listeners.forEach((listener) => listener());
  }

  function load(): SavedChat | null {
    if (saved === undefined) {
      const found = storage.read();
      // The server has dropped that session by now: nothing to resume.
      const over = found && now() - found.created >= SESSION_MS;
      if (over) storage.write(null);
      saved = over ? null : found;
    }
    return saved;
  }
  function save(value: SavedChat | null) {
    saved = value;
    storage.write(value);
  }
  function remember(change: Partial<SavedChat>) {
    const current = load();
    if (current) save({ ...current, ...change });
  }

  /** Leaves whatever is going on and starts something new. */
  function begin(): number {
    run += 1;
    stream?.abort();
    stream = null;
    return run;
  }

  function limit(): Block | null {
    const until = load()?.limitUntil ?? null;
    return until && Date.parse(until) > now() ? { kind: "limit", until } : null;
  }

  /** The guest session of this tab; asked for once, however many callers (B5 2-3). */
  function guestSession(): Promise<string> {
    const known = load()?.session;
    if (known) return Promise.resolve(known);
    const mine = owner;
    asking ??= api
      .createSession()
      .then((session) => {
        if (mine === owner) {
          save({
            session,
            conversation: null,
            product: null,
            productName: null,
            limitUntil: null,
            created: now(),
          });
        }
        return session;
      })
      .finally(() => {
        asking = null;
      });
    return asking;
  }

  function expire() {
    save(null);
    publish({ status: "failed", block: { kind: "expired" }, busy: false });
  }

  /** What a failed connection leaves behind; `repeat` asks the same once more. */
  function fail(error: unknown, repeat: () => void) {
    again = repeat;
    const code = codeOf(error);
    if (code === "GUEST_SESSION_INVALID") return expire();
    publish(
      code === "FEATURE_DISABLED"
        ? { status: "failed", block: { kind: "disabled" } }
        : { status: "failed", error: code },
    );
  }

  /** A new conversation about `product`, or about nothing in particular. */
  async function start(product: string | null, renewed = false): Promise<void> {
    const mine = begin();
    again = null;
    const topic = product ? { slug: product, name: null } : null;
    publish({
      status: "connecting",
      topic,
      messages: [],
      busy: false,
      block: null,
      error: null,
      renewed,
    });
    try {
      const stored = Boolean(load()?.session);
      let session = await guestSession();
      if (mine !== run) return;
      let conversation;
      try {
        conversation = await api.createConversation(session, product);
      } catch (error) {
        // A session kept from long ago has nothing to show for itself: take a new one.
        if (!stored || codeOf(error) !== "GUEST_SESSION_INVALID" || mine !== run) throw error;
        save(null);
        session = await guestSession();
        if (mine !== run) return;
        conversation = await api.createConversation(session, product);
      }
      if (mine !== run) return;
      const name = conversation.page_context?.product_name ?? null;
      remember({ conversation: conversation.id, product, productName: name, said: undefined });
      publish({
        status: "ready",
        topic: product ? { slug: product, name } : null,
        block: limit(),
      });
    } catch (error) {
      if (mine === run) fail(error, () => void start(product, renewed));
    }
  }

  /** The conversation of before a reload. */
  async function resume(chat: SavedChat) {
    const { session, conversation, product, productName } = chat;
    if (!conversation) return start(product);
    const mine = begin();
    again = null;
    const topic = product ? { slug: product, name: productName } : null;
    publish({
      status: "connecting",
      topic,
      messages: [],
      busy: false,
      block: null,
      error: null,
      renewed: false,
    });
    try {
      const history = await api.listMessages(session, conversation);
      if (mine !== run) return;
      publish({ status: "ready", messages: fromHistory(history), block: limit() });
    } catch (error) {
      if (mine !== run) return;
      if (codeOf(error) === "NOT_FOUND") return start(product);
      fail(error, () => void resume(chat));
    }
  }

  function connect(page: string | null) {
    if (again) return again();
    const stored = load();
    void (stored?.conversation ? resume(stored) : start(page));
  }

  // ---------------------------------------------------------------- the other tabs

  /** The tab answering a message, if it is not this one and its turn has not run out. */
  function otherTurn(): Turn | null {
    const turn = storage.readTurn();
    return turn && turn.tab !== tab && turn.until > now() ? turn : null;
  }

  /** Locks while another tab waits for an answer, and unlocks when its turn is over or lapses. */
  function watchTurn() {
    clearTimeout(waiting);
    const turn = otherTurn();
    if (turn) waiting = setTimeout(watchTurn, turn.until - now() + 20);
    if (turn && !state.elsewhere) publish({ elsewhere: true });
    if (!turn && state.elsewhere) {
      publish({ elsewhere: false });
      void refresh(); // what was said meanwhile is saved
    }
  }

  /** Loads the conversation again, quietly. */
  async function refresh() {
    const stored = load();
    if (state.status !== "ready" || state.busy || !stored?.conversation) return;
    const mine = run;
    try {
      const history = await api.listMessages(stored.session, stored.conversation);
      if (mine === run && !state.busy) publish({ messages: fromHistory(history) });
    } catch (error) {
      if (mine !== run) return;
      if (codeOf(error) === "GUEST_SESSION_INVALID") expire();
      else publish({ error: codeOf(error) });
    }
  }

  /**
   * A message of this tab was accepted: other pages and tabs must know the conversation is not
   * empty. Read fresh, not from the copy in memory: another tab may have moved to a new
   * conversation while the answer was on its way, and that must not be written over.
   */
  function markSaid(conversation: string) {
    const current = storage.read();
    if (current?.conversation === conversation) storage.write({ ...current, said: true });
    if (saved?.conversation === conversation) saved = { ...saved, said: true };
  }

  /** The chat in the storage is no longer what this tab shows: show that one. */
  function follow() {
    missed = false;
    const before = saved;
    saved = undefined;
    const next = load();
    if (state.status === "idle") return;
    const moved =
      !next || !before || before.session !== next.session || before.conversation !== next.conversation;
    if (moved) {
      // Nothing is asked of ai-service for a panel that is closed.
      begin();
      again = null;
      publish({ ...CLOSED_CHAT, open: state.open, draft: state.draft, elsewhere: state.elsewhere });
      if (state.open) connect(next?.product ?? null);
    } else if (before.limitUntil !== next.limitUntil) {
      publish({ block: limit() });
    }
  }

  function outside(what: "chat" | "turn") {
    if (what === "turn") watchTurn();
    else if (state.busy) missed = true; // an answer on its way is not cut off
    else follow();
  }
  storage.watch(outside);

  function visit(page: string | null) {
    const idle = state.open && state.status === "ready" && !state.busy && !state.block;
    if (!idle) return;
    // Only a page this tab moved to counts. A conversation another tab opened on its own page
    // is shown as it is: taking it back would make the two tabs replace each other's for ever.
    const moved = page !== visited;
    visited = page;
    if (moved && page && page !== state.topic?.slug && !hasSaid(state)) void start(page);
  }

  async function send(text?: string): Promise<void> {
    const content = (text ?? state.draft).replaceAll("\u0000", "").trim().slice(0, MESSAGE_LIMIT);
    const stored = load();
    if (!content || state.status !== "ready" || state.busy || state.block) return;
    if (!stored?.conversation) return;
    watchTurn();
    if (state.elsewhere) return;
    const { session, conversation } = stored;
    const mine = run;
    const question: UserEntry = { id: `local-${++entries}`, role: "user", text: content };
    const reply = answer(`local-${++entries}`);
    publish({
      messages: [...state.messages, question, reply],
      busy: true,
      error: null,
      askingSize: false,
      renewed: false,
      draft: text === undefined ? "" : state.draft,
    });

    const controller = new AbortController();
    stream = controller;
    let renewal: ReturnType<typeof setInterval> | undefined;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const watch = () => {
      clearTimeout(timer);
      timer = setTimeout(
        () => controller.abort(new DOMException("The stream stalled", "TimeoutError")),
        stallMs,
      );
    };
    const claim = () => storage.writeTurn({ tab, until: now() + leaseMs });
    try {
      // Take the turn; if another tab took it at the same moment, it keeps it.
      claim();
      await sleep(settleMs);
      const holder = storage.readTurn();
      if (mine !== run) return;
      if (holder && holder.tab !== tab) {
        publish({
          messages: state.messages.filter((entry) => ![question.id, reply.id].includes(entry.id)),
          draft: state.draft || content,
        });
        watchTurn();
        return;
      }
      renewal = setInterval(claim, renewMs);
      watch();
      let response: Response;
      try {
        response = await api.send(session, conversation, content, controller.signal);
      } catch (error) {
        if (mine === run) refused(error, [question.id, reply.id], content);
        return;
      }
      markSaid(conversation);
      let complete = false;
      try {
        if (!response.body) throw new Error("The answer has no body");
        const frames = readSse(response.body, { signal: controller.signal, onChunk: watch });
        for await (const frame of frames) {
          if (mine !== run) return;
          const event = readEvent(frame);
          if (!event) continue;
          if (event.type === "end") {
            update(reply.id, () => ({ pending: false, tool: null }));
            complete = true;
          } else if (event.type === "error") {
            update(reply.id, () => ({ pending: false, tool: null, error: event.code }));
            complete = true;
          } else {
            update(reply.id, (entry) => {
              switch (event.type) {
                case "token":
                  return { text: entry.text + event.text, tool: null };
                case "message.replace":
                  return { text: event.text };
                case "tool.start":
                  return { tool: event.tool };
                case "tool.end":
                  return { tool: null };
                case "card.products":
                  return { cards: [...entry.cards, event.card] };
              }
            });
          }
          if (complete) break;
        }
      } catch (error) {
        if (mine !== run) return;
        console.error("Chat stream failed", error);
      }
      if (!complete && mine === run) await recover(session, conversation, reply.id, mine);
    } finally {
      clearTimeout(timer);
      clearInterval(renewal);
      // Only a turn that is ours is ended: the other tab's is not ours to give back.
      if (storage.readTurn()?.tab === tab) storage.writeTurn(null);
      if (mine === run) {
        stream = null;
        publish({ busy: false });
        if (missed) follow();
      }
    }
  }

  function update(id: string, change: (entry: AssistantEntry) => Partial<AssistantEntry>) {
    publish({
      messages: state.messages.map((entry) =>
        entry.id === id && entry.role === "assistant" ? { ...entry, ...change(entry) } : entry,
      ),
    });
  }

  /** The message was not taken: it goes back to the input, and the reason is shown. */
  function refused(error: unknown, added: string[], content: string) {
    publish({
      messages: state.messages.filter((entry) => !added.includes(entry.id)),
      draft: state.draft || content,
    });
    const code = codeOf(error);
    switch (code) {
      case "CHAT_LIMIT_REACHED": {
        const reset = (error as ApiError).problem.reset_at;
        const until = typeof reset === "string" ? reset : null;
        remember({ limitUntil: until });
        return publish({ block: { kind: "limit", until } });
      }
      case "GUEST_SESSION_INVALID":
        return expire();
      case "CONVERSATION_CLOSED":
      case "NOT_FOUND":
        remember({ conversation: null });
        return publish({ block: { kind: "closed" } });
      case "FEATURE_DISABLED":
        again = null; // opening the chat again reloads this conversation
        return publish({ block: { kind: "disabled" } });
      default:
        return publish({ error: code });
    }
  }

  /** A lost stream is not joined again: the saved answer is loaded instead (B5 6-1). */
  async function recover(session: string, conversation: string, reply: string, mine: number) {
    try {
      const history = await api.listMessages(session, conversation);
      if (mine !== run) return;
      const messages = fromHistory(history);
      if (messages.at(-1)?.role !== "assistant") {
        messages.push({ ...answer(reply), pending: false, error: INTERRUPTED });
      }
      publish({ messages });
    } catch (error) {
      if (mine !== run) return;
      update(reply, () => ({ pending: false, tool: null, error: INTERRUPTED }));
      if (codeOf(error) === "GUEST_SESSION_INVALID") expire();
    }
  }

  return {
    getState: () => state,
    subscribe(listener) {
      listeners.add(listener);
      return () => {
        listeners.delete(listener);
      };
    },
    open(page) {
      publish({ open: true, askingSize: false });
      watchTurn();
      const { status, block, error } = state;
      if (status === "idle" || block?.kind === "disabled" || (status === "failed" && error)) {
        connect(page);
      } else {
        visit(page);
      }
    },
    askAbout(product, { size = false } = {}) {
      publish({ open: true, askingSize: size });
      watchTurn();
      // With the limit used up there is nothing to ask: what was said stays on the screen.
      if (state.block?.kind === "limit") return;
      const going = state.status === "ready" || state.status === "connecting";
      if (going && state.topic?.slug === product && !state.block) return;
      const stored = load();
      const resumable = state.status === "idle" && stored?.conversation;
      if (resumable && (stored.product === product || limit())) void resume(stored);
      // A conversation with messages is replaced; after a reload only the storage knows it.
      else void start(product, hasSaid(state) || stored?.said === true);
    },
    visit,
    close() {
      publish({ open: false, askingSize: false });
    },
    setDraft(draft) {
      publish({ draft });
    },
    send,
    retry(page) {
      publish({ block: null, error: null });
      connect(page);
    },
    restart(page) {
      void start(page ?? state.topic?.slug ?? null);
    },
    forget() {
      owner += 1;
      asking = null;
      again = null;
      begin();
      clearTimeout(waiting);
      save(null);
      publish(CLOSED_CHAT);
    },
  };
}

function answer(id: string): AssistantEntry {
  return { id, role: "assistant", text: "", cards: [], tool: null, pending: true, error: null };
}

function fromHistory(history: MessageData[]): Entry[] {
  return history.map((message): Entry => {
    if (message.role === "USER") return { id: message.id, role: "user", text: message.content };
    // Kinds of card the guest chat does not show yet are left out.
    const cards = (message.cards ?? [])
      .filter((card) => card.type === "products")
      .flatMap((card) => {
        const read = productsCardSchema.safeParse(card);
        if (!read.success) console.error("Unreadable product card", read.error);
        return read.success ? [read.data] : [];
      });
    return { ...answer(message.id), text: message.content, cards, pending: false };
  });
}

/** The code to show. Anything that is not an answer of the API is logged. */
function codeOf(error: unknown): string {
  if (error instanceof ApiError) return error.code;
  console.error("Chat request failed", error);
  return "INTERNAL_ERROR";
}
