"use client";

// A12 "Trace AI" (UC28; plan C10 rule 19, ADR 0029 D11): Admin only. The conversations with
// filters (a user id for now, days, flagged), and one conversation with its messages, the
// actions it proposed, its costs and the spans of each turn, with a link to Langfuse. Everything
// in a message came from a person or a model: it is shown as text only.
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useFormatter, useTranslations } from "next-intl";
import { useId, useState, type FormEvent } from "react";

import { Badge } from "@/components/ui/badge";
import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { useOrderDate } from "@/components/orders/order-detail-view";
import { isUuid } from "@/lib/admin/params";
import { useSession } from "@/lib/auth/context";
import {
  spanTree,
  TRACE_PAGE_SIZE,
  tracesHref,
  useConversation,
  useConversations,
  type ConversationDetail,
  type TraceFilter,
} from "@/lib/admin/traces";
import { cn } from "@/lib/utils";

import { DataTable, ListState, PageHeader, Pagination, Td, Th } from "./table";

const FIELD = "h-9 border border-border bg-background px-2 text-small";

/** A known role or message role by its text; anything newer as it is. */
function useLabel(group: "roles" | "messageRoles") {
  const t = useTranslations("admin.traces");
  return (value: string) => (t.has(`${group}.${value}`) ? t(`${group}.${value}`) : value);
}

/** What a cost was for, in the words of the report (A10). */
function useFeature() {
  const t = useTranslations("admin.reports");
  return (value: string) => (t.has(`features.${value}`) ? t(`features.${value}`) : value);
}

export function useUsd() {
  const format = useFormatter();
  return (amount: number) =>
    format.number(amount, { style: "currency", currency: "USD", maximumFractionDigits: 4 });
}

export function TracesScreen({
  filter,
  ignoredUser = false,
}: {
  filter: TraceFilter;
  /** The address asked for a user whose id is none: everyone's conversations are shown. */
  ignoredUser?: boolean;
}) {
  const t = useTranslations("admin.traces");
  const a = useTranslations("admin");
  const date = useOrderDate();
  const usd = useUsd();
  const role = useLabel("roles");
  const { user } = useSession();
  const list = useConversations(filter);

  if (user?.role !== "ADMIN") return <Banner tone="info">{a("adminOnly")}</Banner>;

  return (
    <div className="flex flex-col gap-4">
      <PageHeader title={t("title")} subtitle={t("subtitle")} />
      <Filters filter={filter} />
      {ignoredUser ? (
        <Banner tone="info">
          {t("userIdInvalid")} {t("showingAll")}
        </Banner>
      ) : null}
      <ListState
        pending={list.isPending}
        error={list.error}
        empty={list.data && !list.data.items.length ? t("empty") : null}
        onRetry={() => void list.refetch()}
      />
      {list.data?.items.length ? (
        <>
          <DataTable label={t("table")} busy={list.isFetching}>
            <thead>
              <tr>
                <Th>{t("columns.started")}</Th>
                <Th>{t("columns.role")}</Th>
                <Th>{t("columns.user")}</Th>
                <Th>{t("columns.messages")}</Th>
                <Th>{t("columns.cost")}</Th>
                <Th>{t("columns.flags")}</Th>
                <Th>
                  <span className="sr-only">{t("columns.open")}</span>
                </Th>
              </tr>
            </thead>
            <tbody>
              {list.data.items.map((row) => (
                <tr key={row.id}>
                  <Td>{date(row.created_at)}</Td>
                  <Td>{role(row.actor_role)}</Td>
                  <Td className="font-mono text-caption">{row.user_id ?? t("guest")}</Td>
                  <Td>{row.message_count}</Td>
                  <Td>{usd(row.cost_usd)}</Td>
                  <Td>
                    {row.guardrail_flags.length ? (
                      <span className="flex flex-wrap gap-1">
                        {row.guardrail_flags.map((flag) => (
                          <Badge key={flag}>{flag}</Badge>
                        ))}
                      </span>
                    ) : (
                      <span className="text-muted">{t("noFlags")}</span>
                    )}
                  </Td>
                  <Td>
                    <Link
                      href={`/admin/traces/${row.id}`}
                      aria-label={t("openOf", { date: date(row.created_at) })}
                      className="underline underline-offset-4"
                    >
                      {t("open")}
                    </Link>
                  </Td>
                </tr>
              ))}
            </tbody>
          </DataTable>
          <Pagination
            page={filter.page}
            pageSize={TRACE_PAGE_SIZE}
            total={list.data.total}
            href={(page) => tracesHref({ ...filter, page })}
          />
        </>
      ) : null}
    </div>
  );
}

function Filters({ filter }: { filter: TraceFilter }) {
  const t = useTranslations("admin.traces");
  const router = useRouter();
  const id = useId();
  const [userId, setUserId] = useState(filter.userId ?? "");
  const [from, setFrom] = useState(filter.from ?? "");
  const [to, setTo] = useState(filter.to ?? "");
  const [flagged, setFlagged] = useState(filter.flagged);
  const [invalid, setInvalid] = useState(false);

  function submit(event: FormEvent) {
    event.preventDefault();
    const wanted = userId.trim();
    if (wanted && !isUuid(wanted)) {
      setInvalid(true);
      return;
    }
    setInvalid(false);
    router.push(
      tracesHref({ userId: wanted || undefined, from: from || undefined, to: to || undefined, flagged, page: 1 }),
    );
  }

  return (
    <form onSubmit={submit} aria-label={t("filters")} className="flex flex-wrap items-end gap-3">
      <div className="flex flex-col gap-1">
        <label htmlFor={`${id}-user`} className="text-caption font-medium">
          {t("userId")}
        </label>
        <input
          id={`${id}-user`}
          value={userId}
          onChange={(event) => setUserId(event.target.value)}
          aria-invalid={invalid || undefined}
          aria-describedby={invalid ? `${id}-user-error` : undefined}
          placeholder={t("userIdHint")}
          className={cn(FIELD, "w-80 font-mono aria-invalid:border-danger")}
        />
        {invalid ? (
          <p id={`${id}-user-error`} className="text-caption text-danger">
            {t("userIdInvalid")}
          </p>
        ) : null}
      </div>
      <div className="flex flex-col gap-1">
        <label htmlFor={`${id}-from`} className="text-caption font-medium">
          {t("from")}
        </label>
        <input id={`${id}-from`} type="date" value={from} max={to || undefined} onChange={(e) => setFrom(e.target.value)} className={FIELD} />
      </div>
      <div className="flex flex-col gap-1">
        <label htmlFor={`${id}-to`} className="text-caption font-medium">
          {t("to")}
        </label>
        <input id={`${id}-to`} type="date" value={to} min={from || undefined} onChange={(e) => setTo(e.target.value)} className={FIELD} />
      </div>
      <div className="pb-2">
        <Checkbox label={t("flagged")} checked={flagged} onChange={(e) => setFlagged(e.target.checked)} />
      </div>
      <Button type="submit" size="sm" variant="outline">
        {t("filter")}
      </Button>
    </form>
  );
}

export function TraceDetailScreen({ id }: { id: string }) {
  const t = useTranslations("admin.traces");
  const a = useTranslations("admin");
  const { user } = useSession();
  const detail = useConversation(id);

  if (user?.role !== "ADMIN") return <Banner tone="info">{a("adminOnly")}</Banner>;

  return (
    <div className="flex flex-col gap-6">
      <Link href="/admin/traces" className="text-small underline underline-offset-4">
        {t("back")}
      </Link>
      <ListState
        pending={detail.isPending}
        error={detail.error}
        empty={null}
        onRetry={() => void detail.refetch()}
      />
      {detail.data ? <Detail data={detail.data} /> : null}
    </div>
  );
}

function Detail({ data }: { data: ConversationDetail }) {
  const t = useTranslations("admin.traces");
  const date = useOrderDate();
  const usd = useUsd();
  const feature = useFeature();
  const role = useLabel("roles");
  const messageRole = useLabel("messageRoles");
  const { conversation } = data;
  return (
    <>
      <PageHeader
        title={t("detailTitle", { date: date(conversation.created_at) })}
        subtitle={t("detailSubtitle", {
          role: role(conversation.actor_role),
          user: conversation.user_id ?? t("guest"),
          cost: usd(conversation.cost_usd),
        })}
      />
      {data.traces_available ? null : <Banner tone="info">{t("tracesUnavailable")}</Banner>}

      <section aria-labelledby="trace-messages" className="flex flex-col gap-3">
        <h2 id="trace-messages" className="text-subtitle">
          {t("messages")}
        </h2>
        <ol className="flex flex-col gap-2">
          {data.messages.map((message) => (
            <li key={message.id} className="border border-border p-3 text-small">
              <p className="mb-1 flex flex-wrap items-center gap-2 text-caption text-muted">
                <span className="font-semibold text-foreground">{messageRole(message.role)}</span>
                <span>{date(message.created_at)}</span>
                {message.guardrail_flag ? <Badge>{message.guardrail_flag}</Badge> : null}
                {message.cards?.length ? <span>{t("cards", { count: message.cards.length })}</span> : null}
                {message.trace_id ? <span className="font-mono">{message.trace_id}</span> : null}
              </p>
              <p className="whitespace-pre-wrap wrap-anywhere">{message.content}</p>
            </li>
          ))}
        </ol>
      </section>

      <section aria-labelledby="trace-actions" className="flex flex-col gap-3">
        <h2 id="trace-actions" className="text-subtitle">
          {t("actions")}
        </h2>
        {data.actions.length ? (
          <DataTable label={t("actions")}>
            <thead>
              <tr>
                <Th>{t("columns.tool")}</Th>
                <Th>{t("columns.args")}</Th>
                <Th>{t("columns.status")}</Th>
                <Th>{t("columns.created")}</Th>
                <Th>{t("columns.decided")}</Th>
              </tr>
            </thead>
            <tbody>
              {data.actions.map((action) => (
                <tr key={action.id}>
                  <Td className="font-mono text-caption">{action.tool_name}</Td>
                  <Td>
                    <code className="block max-w-96 text-caption whitespace-pre-wrap wrap-anywhere">
                      {JSON.stringify(action.args)}
                    </code>
                  </Td>
                  <Td>{action.status}</Td>
                  <Td>{date(action.created_at)}</Td>
                  <Td>{action.decided_at ? date(action.decided_at) : "—"}</Td>
                </tr>
              ))}
            </tbody>
          </DataTable>
        ) : (
          <p className="text-small text-muted">{t("noActions")}</p>
        )}
      </section>

      <section aria-labelledby="trace-costs" className="flex flex-col gap-3">
        <h2 id="trace-costs" className="text-subtitle">
          {t("costs")}
        </h2>
        {data.costs.length ? (
          <DataTable label={t("costs")}>
            <thead>
              <tr>
                <Th>{t("columns.feature")}</Th>
                <Th>{t("columns.units")}</Th>
                <Th>{t("columns.cost")}</Th>
              </tr>
            </thead>
            <tbody>
              {data.costs.map((cost) => (
                <tr key={cost.feature}>
                  <Td>{feature(cost.feature)}</Td>
                  <Td>{cost.units}</Td>
                  <Td>{usd(cost.cost_usd)}</Td>
                </tr>
              ))}
            </tbody>
          </DataTable>
        ) : (
          <p className="text-small text-muted">{t("noCosts")}</p>
        )}
      </section>

      <section aria-labelledby="trace-spans" className="flex flex-col gap-3">
        <h2 id="trace-spans" className="text-subtitle">
          {t("traces")}
        </h2>
        {data.traces.length ? null : <p className="text-small text-muted">{t("noTraces")}</p>}
        {data.traces.map((trace) => (
          <TraceTree key={trace.trace_id} trace={trace} />
        ))}
      </section>
    </>
  );
}

function TraceTree({ trace }: { trace: ConversationDetail["traces"][number] }) {
  const t = useTranslations("admin.traces");
  const usd = useUsd();
  return (
    <article className="border border-border">
      <header className="flex flex-wrap items-center justify-between gap-2 bg-surface px-3 py-2 text-small">
        <span className="font-mono text-caption">{trace.trace_id}</span>
        {trace.url ? (
          <a href={trace.url} target="_blank" rel="noopener noreferrer" className="underline underline-offset-4">
            {t("langfuse")}
          </a>
        ) : null}
      </header>
      <ul aria-label={t("spansOf", { id: trace.trace_id })} className="flex flex-col">
        {spanTree(trace.spans).map(({ span, depth }) => (
          <li
            key={span.id}
            className="flex flex-wrap items-baseline gap-x-3 gap-y-1 border-t border-border px-3 py-2 text-caption"
            style={{ paddingLeft: `${0.75 + depth * 1.25}rem` }}
          >
            <Badge tone={span.type === "GENERATION" ? "ai" : "product"}>{span.type}</Badge>
            <span className="font-medium">{span.name ?? "—"}</span>
            {span.model ? <span className="text-muted">{span.model}</span> : null}
            {span.latency_ms != null ? <span>{t("latency", { ms: Math.round(span.latency_ms) })}</span> : null}
            {span.input_tokens != null || span.output_tokens != null ? (
              <span>{t("tokens", { input: span.input_tokens ?? 0, output: span.output_tokens ?? 0 })}</span>
            ) : null}
            {span.cost_usd != null ? <span>{usd(span.cost_usd)}</span> : null}
            {span.level && span.level !== "DEFAULT" ? (
              <span className={cn(span.level === "ERROR" && "text-danger")}>{span.level}</span>
            ) : null}
            {span.status_message ? <span className="w-full text-muted wrap-anywhere">{span.status_message}</span> : null}
          </li>
        ))}
      </ul>
    </article>
  );
}
