// WTRY-08: the trace viewer A12 (UC28; plan C10 rule 19, ADR 0029 D11): Admin only, the
// conversations with their filters in the address, and one conversation with its messages,
// actions, costs, span tree, Langfuse link and the banner when Langfuse could not be read.
import { fireEvent, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { isUuid } from "@/lib/admin/params";
import { spanTree, traceQuery, tracesHref } from "@/lib/admin/traces";
import { ADMIN, STAFF } from "@/test/admin";
import { fakeCore, json, problem, signedInRoutes } from "@/test/core";
import { renderApp } from "@/test/render";

import vi_ from "../../../messages/vi.json";
import { TraceDetailScreen, TracesScreen } from "./traces";

const navigation = vi.hoisted(() => ({ push: vi.fn(), replace: vi.fn() }));
vi.mock("next/navigation", () => ({
  usePathname: () => "/admin/traces",
  useRouter: () => navigation,
}));

afterEach(() => navigation.push.mockReset());

const t = vi_.admin.traces;
const CONVERSATION = "00000000-0000-4000-8000-0000000000d1";
const USER = "5f0c1f0e-0000-4000-8000-000000000001";

const row = (change: Record<string, unknown> = {}) => ({
  id: CONVERSATION,
  actor_role: "CUSTOMER",
  user_id: USER,
  created_at: "2026-12-05T02:00:00Z",
  last_message_at: "2026-12-05T02:05:00Z",
  message_count: 4,
  cost_usd: 0.0123,
  guardrail_flags: ["INPUT_INJECTION"],
  ...change,
});

const span = (id: string, parent: string | null, change: Record<string, unknown> = {}) => ({
  id,
  parent_id: parent,
  type: "SPAN",
  name: id,
  started_at: "2026-12-05T02:00:00Z",
  latency_ms: 120,
  ...change,
});

const detail = (available = true) => ({
  conversation: row(),
  messages: [
    { id: "m1", role: "USER", content: "<b>Tìm đầm</b>", guardrail_flag: null, trace_id: null, cards: null, created_at: "2026-12-05T02:00:00Z" },
    { id: "m2", role: "ASSISTANT", content: "Mirra gợi ý…", guardrail_flag: "OUTPUT_UNVERIFIED_PRICE", trace_id: "tr-1", cards: [{ type: "products" }], created_at: "2026-12-05T02:00:05Z" },
  ],
  actions: [
    { id: "a1", tool_name: "add_to_cart", args: { variant_id: "v", quantity: 1 }, status: "CONFIRMED", expires_at: "2026-12-05T02:10:00Z", decided_at: "2026-12-05T02:01:00Z", created_at: "2026-12-05T02:00:30Z" },
  ],
  costs: [{ feature: "GUARDRAIL", units: 2, cost_usd: 0.0123 }],
  traces: available
    ? [
        {
          trace_id: "tr-1",
          url: "https://langfuse.test/trace/tr-1",
          spans: [
            span("agent", null, { type: "AGENT" }),
            span("llm", "agent", { type: "GENERATION", model: "gpt-x", input_tokens: 900, output_tokens: 80, cost_usd: 0.01 }),
            span("tool", "agent", { type: "TOOL", level: "ERROR", status_message: "timeout" }),
          ],
        },
      ]
    : [],
  traces_available: available,
});

const LIST = `GET /ai/v1/admin/conversations?page=1&page_size=20`;

describe("the trace viewer A12 (WTRY-08)", () => {
  it("builds the queries and the span tree", () => {
    expect(traceQuery({ userId: USER, from: "2026-12-01", to: "2026-12-05", flagged: true, page: 2 })).toBe(
      `user_id=${USER}&from=2026-12-01&to=2026-12-05&flagged=true&page=2&page_size=20`,
    );
    expect(tracesHref({ flagged: false, page: 1 })).toBe("/admin/traces");
    // A plain module: the server pages check the id with it (a "use client" export is only a
    // reference there).
    expect(isUuid(CONVERSATION)).toBe(true);
    expect(isUuid("not-a-uuid")).toBe(false);
    const tree = spanTree([span("b", "a"), span("a", null), span("c", "b"), span("orphan", "gone")]);
    expect(tree.map(({ span: s, depth }) => `${s.id}:${depth}`)).toEqual(["a:0", "b:1", "c:2", "orphan:0"]);
  });

  it("is for an Admin only", async () => {
    const core = fakeCore(signedInRoutes(STAFF));
    renderApp(<TracesScreen filter={{ flagged: false, page: 1 }} />, core);
    expect(await screen.findByText(vi_.admin.adminOnly)).toBeInTheDocument();
    expect(core.calls.filter((call) => call.route.startsWith("GET /ai/v1/admin"))).toEqual([]);
  });

  it("lists the conversations and filters them through the address", async () => {
    renderApp(
      <TracesScreen filter={{ flagged: false, page: 1 }} />,
      fakeCore({ ...signedInRoutes(ADMIN), [LIST]: () => json(200, { items: [row(), row({ id: "g", actor_role: "GUEST", user_id: null, guardrail_flags: [] })], page: 1, page_size: 20, total: 2 }) }),
    );
    const table = within(await screen.findByRole("table", { name: t.table }));
    expect(table.getByText(USER)).toBeInTheDocument();
    expect(table.getAllByText(t.guest).length).toBeGreaterThan(0);
    expect(table.getByText("INPUT_INJECTION")).toBeInTheDocument();
    expect(table.getAllByRole("link", { name: /Xem hội thoại/ })[0]).toHaveAttribute(
      "href",
      `/admin/traces/${CONVERSATION}`,
    );

    const form = within(screen.getByRole("form", { name: t.filters }));
    fireEvent.change(form.getByLabelText(t.userId), { target: { value: "not-a-uuid" } });
    fireEvent.click(form.getByRole("button", { name: t.filter }));
    expect(await form.findByText(t.userIdInvalid)).toBeInTheDocument();
    expect(navigation.push).not.toHaveBeenCalled();

    fireEvent.change(form.getByLabelText(t.userId), { target: { value: USER } });
    fireEvent.change(form.getByLabelText(t.from), { target: { value: "2026-12-01" } });
    fireEvent.click(form.getByRole("checkbox", { name: t.flagged }));
    fireEvent.click(form.getByRole("button", { name: t.filter }));
    expect(navigation.push).toHaveBeenCalledWith(`/admin/traces?user_id=${USER}&from=2026-12-01&flagged=true`);
  });

  it("shows a conversation with its messages as text, actions, costs and span tree", async () => {
    renderApp(
      <TraceDetailScreen id={CONVERSATION} />,
      fakeCore({ ...signedInRoutes(ADMIN), [`GET /ai/v1/admin/conversations/${CONVERSATION}`]: () => json(200, detail()) }),
    );
    expect(await screen.findByText("<b>Tìm đầm</b>")).toBeInTheDocument();
    expect(screen.getByText("OUTPUT_UNVERIFIED_PRICE")).toBeInTheDocument();
    expect(screen.getByText("1 thẻ")).toBeInTheDocument();
    expect(within(screen.getByRole("table", { name: t.actions })).getByText("add_to_cart")).toBeInTheDocument();
    expect(within(screen.getByRole("table", { name: t.costs })).getByText(vi_.admin.reports.features.GUARDRAIL)).toBeInTheDocument();
    expect(screen.queryByText(t.tracesUnavailable)).not.toBeInTheDocument();

    const spans = within(screen.getByRole("list", { name: "Các bước của trace tr-1" }));
    const items = spans.getAllByRole("listitem");
    expect(items.map((item) => item.style.paddingLeft)).toEqual(["0.75rem", "2rem", "2rem"]);
    expect(items[1]).toHaveTextContent("gpt-x");
    expect(items[1]).toHaveTextContent("900 → 80 token");
    expect(items[2]).toHaveTextContent("timeout");
    expect(screen.getByRole("link", { name: t.langfuse })).toHaveAttribute("href", "https://langfuse.test/trace/tr-1");
  });

  it("says when the address names no possible user, and that a conversation is not there", async () => {
    const core = fakeCore({
      ...signedInRoutes(ADMIN),
      [LIST]: () => json(200, { items: [], page: 1, page_size: 20, total: 0 }),
      "GET /ai/v1/admin/conversations/gone": () => problem(404, "NOT_FOUND"),
    });
    const list = renderApp(<TracesScreen filter={{ flagged: false, page: 1 }} ignoredUser />, core);
    expect(await screen.findByText(`${t.userIdInvalid} ${t.showingAll}`)).toBeInTheDocument();
    list.unmount();

    renderApp(<TraceDetailScreen id="gone" />, core);
    expect(await screen.findByText(vi_.errors.NOT_FOUND)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: vi_.admin.retry })).not.toBeInTheDocument();
  });

  it("says when Langfuse could not be read", async () => {
    renderApp(
      <TraceDetailScreen id={CONVERSATION} />,
      fakeCore({ ...signedInRoutes(ADMIN), [`GET /ai/v1/admin/conversations/${CONVERSATION}`]: () => json(200, detail(false)) }),
    );
    expect(await screen.findByText(t.tracesUnavailable)).toBeInTheDocument();
    expect(screen.getByText(t.noTraces)).toBeInTheDocument();
  });
});
