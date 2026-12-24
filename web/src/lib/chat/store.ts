/**
 * The chat of this tab (S24, B5 5-2): the session, the conversation and the answer on its way.
 * It lives outside the panel, so closing the panel or changing pages loses nothing. The session
 * and the conversation are shared with the other tabs of the browser through the storage: a
 * change in one is followed by the others, and only one tab answers a message at a time.
 *
 * A guest's chat has a guest session (B5 2-3). A signed-in Customer's chat (plan C4) carries on
 * with the account's newest conversation and may end in an action to confirm, whose card is kept
 * in the storage until it expires, since the saved messages do not carry it.
 */
import { ApiError } from "@/lib/api/errors";

import type { ChatApi, Decision } from "./api";
import {
  ordersCardSchema,
  outfitCardSchema,
  productsCardSchema,
  stockCardSchema,
  readEvent,
  type ActionResult,
  type ChatCard,
  type MessageData,
  type PendingAction,
} from "./schemas";
import { readSse } from "./sse";
import type { ChatStorage, SavedAction, SavedChat, Turn } from "./storage";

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
  cards: ChatCard[];
  /** The tool at work, for the status line. */
  tool: string | null;
  /** The answer is still on its way. */
  pending: boolean;
  /** Why it did not arrive. */
  error: string | null;
};
export type Entry = UserEntry | AssistantEntry;

/** Whether an entry shows anything, as the saved messages would: where action cards stand. */
export const isShown = (entry: Entry) =>
  entry.role === "user" || entry.text !== "" || entry.cards.length > 0 || entry.error !== null;

/**
 * A write of the assistant waiting for the user's word (B5 5-2). `deciding`: the word is on its
 * way; `decided`: someone decided it, but not here (another tab), or the outcome was lost.
 */
export type ActionStatus =
  | "pending"
  | "deciding"
  | "confirmed"
  | "failed"
  | "rejected"
  | "expired"
  | "decided";

export type ActionCard = {
  id: string;
  tool: string;
  summary: string;
  expiresAt: string;
  /** How many shown entries come before the card. */
  at: number;
  status: ActionStatus;
  /** What ai-service said of the outcome. */
  result: string | null;
  /** Why the last word was not taken; the card can be used again. */
  error: string | null;
  /** Expired because a new message was sent. */
  superseded: boolean;
};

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
  /** The confirmation cards of this conversation, in order. */
  actions: ActionCard[];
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
  /** The replaced conversation is still known: `goBack` shows it again. */
  canGoBack: boolean;
  /** Another tab is waiting for an answer: nothing can be sent from here until it is in. */
  elsewhere: boolean;
};

export const CLOSED_CHAT: ChatState = {
  open: false,
  status: "idle",
  topic: null,
  messages: [],
  actions: [],
  busy: false,
  block: null,
  error: null,
  draft: "",
  askingSize: false,
  renewed: false,
  canGoBack: false,
  elsewhere: false,
};

export type Chat = {
  getState(): ChatState;
  subscribe(listener: () => void): () => void;
  /** Opens the panel. `page` is the product page the visitor is on. */
  open(page: string | null): void;
  /** Opens the panel to ask about this product, in a conversation about it. */
  askAbout(product: string, options?: { size?: boolean }): void;
  /** The page under the open panel: a conversation with nothing said yet follows it. */
  visit(page: string | null): void;
  close(): void;
  setDraft(draft: string): void;
  /** Sends `text`, or what is typed. Never fails; the state says what happened. */
  send(text?: string): Promise<void>;
  /** Confirms or rejects a waiting action. Never fails; the card says what happened. */
  decide(action: string, decision: Decision): Promise<void>;
  /** After a failed connection. */
  retry(page: string | null): void;
  /** A new conversation, after one that expired or closed. */
  restart(page: string | null): void;
  /** Leaves a conversation with messages for a new one; nothing happens during an answer. */
  renew(page: string | null): void;
  /** Back to the conversation the last one replaced, while nothing was said in the new one. */
  goBack(): void;
  /** Drops everything, the stored session included: someone signed in, or out. */
  forget(): void;
  /**
   * The support code of the conversation on screen (ADR 0046), for the panel to show. Fails with
   * the refusal's `ApiError`; `NOT_FOUND` when there is no conversation yet.
   */
  supportCode(): Promise<string>;
};

export type ChatOptions = {
  now?: () => number;
  stallMs?: number;
  /** How long a turn lasts without being renewed, how often it is, and the wait for a rival. */
  leaseMs?: number;
  renewMs?: number;
  settleMs?: number;
  /** A confirmed action has ended, e.g. to read the cart again after `add_to_cart`. */
  onActionResult?: (tool: string, result: ActionResult) => void;
};

const sleep = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms));

export const hasSaid = (state: ChatState) => state.messages.some(({ role }) => role === "user");

/** What the turn of one request does besides reading the stream. */
type TurnSteps = {
  session: string;
  conversation: string;
  /** The assistant entry the stream fills. */
  reply: string;
  request(signal: AbortSignal): Promise<Response>;
  /** Another tab took the turn at the same moment; nothing was sent. */
  rival(): void;
  /** The request was refused before a stream opened. */
  refused(error: unknown): void;
  /** ai-service took the request. */
  accepted(): void;
};

export function createChat(api: ChatApi, storage: ChatStorage, options: ChatOptions = {}): Chat {
  const {
    now = Date.now,
    stallMs = STALL_MS,
    leaseMs = LEASE_MS,
    renewMs = RENEW_MS,
    settleMs = SETTLE_MS,
    onActionResult,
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
  let previous: SavedChat | null = null; // the conversation with messages that was replaced last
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
    // An empty conversation in between does not count as the one to go back to.
    if (!renewed) previous = null;
    else if (!state.renewed || hasSaid(state)) previous = load();
    const mine = begin();
    again = null;
    const topic = product ? { slug: product, name: null } : null;
    publish({
      status: "connecting",
      topic,
      messages: [],
      actions: [],
      busy: false,
      block: null,
      error: null,
      renewed,
      canGoBack: false,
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
      remember({
        conversation: conversation.id,
        product,
        productName: name,
        said: undefined,
        action: undefined,
      });
      publish({
        status: "ready",
        topic: product ? { slug: product, name } : null,
        block: limit(),
        canGoBack: Boolean(previous?.conversation) && previous?.session === session,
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
      actions: [],
      busy: false,
      block: null,
      error: null,
      renewed: false,
      canGoBack: false,
    });
    try {
      const history = await api.listMessages(session, conversation);
      if (mine !== run) return;
      publish({
        status: "ready",
        messages: fromHistory(history),
        actions: waitingAction(),
        block: limit(),
      });
    } catch (error) {
      if (mine !== run) return;
      if (codeOf(error) === "NOT_FOUND") return start(product);
      fail(error, () => void resume(chat));
    }
  }

  /** A signed-in chat carries on with the account's newest conversation, if there is one. */
  async function carryOn(page: string | null) {
    const latest = api.latestConversation;
    if (!latest) return start(page);
    const mine = begin();
    again = null;
    publish({
      status: "connecting",
      topic: null,
      messages: [],
      actions: [],
      busy: false,
      block: null,
      error: null,
      renewed: false,
    });
    try {
      const session = await guestSession();
      if (mine !== run) return;
      const conversation = await latest(session);
      if (mine !== run) return;
      if (!conversation) return start(page);
      remember({ conversation, product: null, productName: null, said: undefined, action: undefined });
      const stored = load();
      if (stored) void resume(stored);
    } catch (error) {
      if (mine === run) fail(error, () => void carryOn(page));
    }
  }

  function connect(page: string | null) {
    if (again) return again();
    const stored = load();
    if (stored?.conversation) void resume(stored);
    else void carryOn(page);
  }

  // ---------------------------------------------------------------- confirmation cards

  /** The stored action of the conversation, while it can still be decided. */
  function waitingAction(): ActionCard[] {
    const action = load()?.action;
    if (!action) return [];
    if (Date.parse(action.expires_at) <= now()) {
      remember({ action: undefined });
      return [];
    }
    return [cardOf(action)];
  }

  function setAction(id: string, change: Partial<ActionCard>) {
    publish({
      actions: state.actions.map((action) => (action.id === id ? { ...action, ...change } : action)),
    });
  }

  function dropStoredAction(id: string) {
    if (load()?.action?.id === id) remember({ action: undefined });
  }

  /** A new message: the assistant no longer waits for the actions before it (B7 2-6). */
  function supersede() {
    for (const action of state.actions) {
      if (action.status === "pending") setAction(action.id, { status: "expired", superseded: true });
    }
    if (load()?.action) remember({ action: undefined });
  }

  /** The card a new `action.pending` shows, kept until it expires. */
  function propose(action: PendingAction) {
    const stored: SavedAction = {
      id: action.action_id,
      tool: action.tool,
      summary: action.summary,
      expires_at: action.expires_at,
      at: state.messages.filter(isShown).length,
    };
    publish({ actions: [...state.actions.filter((item) => item.id !== stored.id), cardOf(stored)] });
    remember({ action: stored });
  }

  function conclude(result: ActionResult) {
    const action = state.actions.find((item) => item.id === result.action_id);
    const status: ActionStatus =
      result.status === "REJECTED"
        ? "rejected"
        : result.status === "EXPIRED"
          ? "expired"
          : result.ok
            ? "confirmed"
            : "failed";
    setAction(result.action_id, { status, result: result.summary, error: null });
    dropStoredAction(result.action_id);
    if (action && result.status === "CONFIRMED") onActionResult?.(action.tool, result);
  }

  /** Another tab may have decided the card, or shown a new one. */
  function followAction() {
    const stored = load()?.action;
    const known = state.actions.some((action) => action.id === stored?.id);
    let actions = state.actions.map((action) =>
      action.status === "pending" && action.id !== stored?.id
        ? { ...action, status: "decided" as const }
        : action,
    );
    if (stored && !known && Date.parse(stored.expires_at) > now()) {
      actions = [...actions, cardOf(stored)];
    }
    publish({ actions });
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
      return;
    }
    if (before.limitUntil !== next.limitUntil) publish({ block: limit() });
    if (before.action?.id !== next.action?.id) followAction();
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
    if (moved && page && page !== state.topic?.slug && !hasSaid(state)) {
      void start(page, state.renewed);
    }
  }

  // ---------------------------------------------------------------- one turn

  /** Sends one request whose answer is a stream, and reads it into `reply`. */
  async function runTurn(mine: number, steps: TurnSteps): Promise<void> {
    const { session, conversation, reply } = steps;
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
        steps.rival();
        watchTurn();
        return;
      }
      renewal = setInterval(claim, renewMs);
      watch();
      let response: Response;
      try {
        response = await steps.request(controller.signal);
      } catch (error) {
        if (mine === run) steps.refused(error);
        return;
      }
      steps.accepted();
      let complete = false;
      try {
        if (!response.body) throw new Error("The answer has no body");
        const frames = readSse(response.body, { signal: controller.signal, onChunk: watch });
        for await (const frame of frames) {
          if (mine !== run) return;
          const event = readEvent(frame);
          if (!event) continue;
          switch (event.type) {
            case "end":
              update(reply, () => ({ pending: false, tool: null }));
              complete = true;
              break;
            case "error":
              update(reply, () => ({ pending: false, tool: null, error: event.code }));
              complete = true;
              break;
            case "action.pending":
              // The last event of a stream: the assistant now waits for the user's word.
              update(reply, () => ({ pending: false, tool: null }));
              propose(event.action);
              complete = true;
              break;
            case "action.result":
              conclude(event.result);
              break;
            case "token":
              update(reply, (entry) => ({ text: entry.text + event.text, tool: null }));
              break;
            case "message.replace":
              update(reply, () => ({ text: event.text }));
              break;
            case "tool.start":
              update(reply, () => ({ tool: event.tool }));
              break;
            case "tool.end":
              update(reply, () => ({ tool: null }));
              break;
            case "card.products":
            case "card.orders":
            case "card.stock":
              update(reply, (entry) => ({ cards: [...entry.cards, event.card] }));
              break;
            case "card.outfit":
              if (event.card.sets.length) {
                update(reply, (entry) => ({ cards: [...entry.cards, event.card] }));
              }
              break;
          }
          if (complete) break;
        }
      } catch (error) {
        if (mine !== run) return;
        console.error("Chat stream failed", error);
      }
      if (!complete && mine === run) await recover(session, conversation, reply, mine);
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
    const added = [question.id, reply.id];
    publish({
      messages: [...state.messages, question, reply],
      busy: true,
      error: null,
      askingSize: false,
      renewed: false,
      draft: text === undefined ? "" : state.draft,
    });
    const takeBack = () =>
      publish({
        messages: state.messages.filter((entry) => !added.includes(entry.id)),
        draft: state.draft || content,
      });
    await runTurn(mine, {
      session,
      conversation,
      reply: reply.id,
      request: (signal) => api.send(session, conversation, content, signal),
      rival: takeBack,
      refused: (error) => refused(error, takeBack),
      accepted() {
        markSaid(conversation);
        supersede();
      },
    });
  }

  async function decide(id: string, decision: Decision): Promise<void> {
    const action = state.actions.find((item) => item.id === id);
    const stored = load();
    if (!api.decide || action?.status !== "pending") return;
    if (state.status !== "ready" || state.busy || !stored?.conversation) return;
    if (Date.parse(action.expiresAt) <= now()) {
      setAction(id, { status: "expired" });
      return dropStoredAction(id);
    }
    watchTurn();
    if (state.elsewhere) return;
    const { session, conversation } = stored;
    const mine = run;
    const reply = answer(`local-${++entries}`);
    const takeBack = () =>
      publish({ messages: state.messages.filter((entry) => entry.id !== reply.id) });
    publish({ messages: [...state.messages, reply], busy: true, error: null });
    setAction(id, { status: "deciding", error: null });
    await runTurn(mine, {
      session,
      conversation,
      reply: reply.id,
      request: (signal) => api.decide!(session, id, decision, signal),
      rival() {
        takeBack();
        setAction(id, { status: "pending" });
      },
      refused(error) {
        takeBack();
        const code = codeOf(error);
        if (code === "ACTION_EXPIRED" || code === "NOT_FOUND") {
          setAction(id, { status: "expired" });
          dropStoredAction(id);
        } else if (code === "ACTION_ALREADY_DECIDED") {
          setAction(id, { status: "decided", error: code });
          dropStoredAction(id);
        } else {
          setAction(id, { status: "pending", error: code });
        }
      },
      // The word is recorded once the stream opens (ai-service's ActionService).
      accepted: () => dropStoredAction(id),
    });
    // A stream that ended without saying how the action went.
    if (state.actions.find((item) => item.id === id)?.status === "deciding") {
      setAction(id, { status: "decided" });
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
  function refused(error: unknown, takeBack: () => void) {
    takeBack();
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
        remember({ conversation: null, action: undefined });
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
    decide,
    retry(page) {
      publish({ block: null, error: null });
      connect(page);
    },
    restart(page) {
      void start(page ?? state.topic?.slug ?? null);
    },
    renew(page) {
      if (state.status !== "ready" || state.busy || state.block || otherTurn()) return;
      publish({ askingSize: false });
      void start(page, hasSaid(state));
    },
    goBack() {
      const stored = load();
      if (!state.canGoBack || state.busy || hasSaid(state) || !stored || !previous) return;
      const { conversation, product, productName, said, action } = previous;
      const chat = { ...stored, conversation, product, productName, said, action };
      save(chat);
      publish({ askingSize: false });
      void resume(chat);
    },
    forget() {
      owner += 1;
      previous = null;
      asking = null;
      again = null;
      begin();
      clearTimeout(waiting);
      save(null);
      publish(CLOSED_CHAT);
    },
    async supportCode() {
      const stored = load();
      if (!stored?.conversation) throw new ApiError("NOT_FOUND", 404);
      try {
        return await api.supportCode(stored.session, stored.conversation);
      } catch (error) {
        // The panel says why; the chat itself must also stop using a session the server dropped.
        if (codeOf(error) === "GUEST_SESSION_INVALID") expire();
        throw error;
      }
    },
  };
}

function cardOf(action: SavedAction): ActionCard {
  return {
    id: action.id,
    tool: action.tool,
    summary: action.summary,
    expiresAt: action.expires_at,
    at: action.at,
    status: "pending",
    result: null,
    error: null,
    superseded: false,
  };
}

function answer(id: string): AssistantEntry {
  return { id, role: "assistant", text: "", cards: [], tool: null, pending: true, error: null };
}

const CARD_SCHEMAS = {
  products: productsCardSchema,
  outfit: outfitCardSchema,
  orders: ordersCardSchema,
  stock: stockCardSchema,
} as const;

function fromHistory(history: MessageData[]): Entry[] {
  return history.map((message): Entry => {
    if (message.role === "USER") return { id: message.id, role: "user", text: message.content };
    // Kinds of card the chat does not show are left out.
    const cards = (message.cards ?? []).flatMap((card): ChatCard[] => {
      if (!Object.hasOwn(CARD_SCHEMAS, card.type)) return [];
      const schema = CARD_SCHEMAS[card.type as keyof typeof CARD_SCHEMAS];
      const read = schema.safeParse(card);
      if (!read.success) console.error("Unreadable chat card", read.error);
      if (!read.success) return [];
      return read.data.type === "outfit" && !read.data.sets.length ? [] : [read.data];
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
