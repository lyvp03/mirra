"use client";

// Screen A11 (UC27; plan C9 section 5, D20-D23): Admin only. Every business setting of B5 7-2,
// grouped by the prefix of its key, with an editor built from the JSON Schema core sends (D21),
// its default, who changed it last, its history, and the warnings of the plan: a new terms
// version makes every customer accept again; raising the photo retention needs a newer terms
// version in the same request (D20); a budget under this month's spend blocks the paid AI
// features at once. Then the size charts (D23).
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useFormatter, useTranslations } from "next-intl";
import { useId, useState, type ReactNode } from "react";

import { useOrderDate } from "@/components/orders/order-detail-view";
import { Badge } from "@/components/ui/badge";
import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { Drawer } from "@/components/ui/drawer";
import { Switch } from "@/components/ui/switch";
import { vietnamToday } from "@/lib/admin/report-period";
import { useReport } from "@/lib/admin/reports";
import {
  BUDGET_KEY,
  editorKind,
  fromDraft,
  messageKey,
  newerTerms,
  RETENTION_KEY,
  sameValue,
  TERMS_KEY,
  termsVersions,
  toDraft,
  type Draft,
  type DraftError,
  type EditorKind,
  type NumberSpec,
} from "@/lib/admin/setting-editors";
import {
  HISTORY_PAGE_SIZE,
  needsTermsBump,
  SETTINGS_KEY,
  useSettingHistory,
  useSettings,
  useSettingsApi,
} from "@/lib/admin/settings";
import type { SettingItem } from "@/lib/admin/settings-schemas";
import { errorMessage } from "@/lib/api";
import { useSession } from "@/lib/auth/context";
import { cn } from "@/lib/utils";

import { ListState, PageHeader } from "./table";
import { SizeChartsSection } from "./size-charts";

const INPUT = "h-9 w-full border border-border bg-background px-2 text-small hover:border-muted aria-invalid:border-danger";

/** A setting's name, its group's name, a field's name: our text, or the key as it is. */
function useNames() {
  const t = useTranslations("admin.settings");
  const pick = (path: string, fallback: string) => (t.has(path as never) ? t(path as never) : fallback);
  return {
    setting: (key: string) => pick(`keys.${messageKey(key)}`, key),
    help: (key: string) => (t.has(`help.${messageKey(key)}` as never) ? t(`help.${messageKey(key)}` as never) : null),
    group: (group: string) => pick(`groups.${group}`, group),
    field: (name: string) => pick(`fields.${name}`, name),
  };
}

/** A value as a short text: the default, a history row. */
function useShow() {
  const t = useTranslations("admin.settings");
  const names = useNames();
  return (value: unknown): string => {
    if (value === true) return t("on");
    if (value === false) return t("off");
    if (value === null || value === undefined) return "—";
    if (value === "") return t("notSet"); // a contact channel not set (ADR 0046)
    if (typeof value !== "object") return String(value);
    const record = (row: unknown) =>
      Object.entries(row as Record<string, unknown>)
        .map(([name, inner]) => `${names.field(name)}: ${inner === null ? t("noLimit") : String(inner)}`)
        .join(", ");
    return Array.isArray(value) ? value.map((row) => (typeof row === "object" && row ? record(row) : String(row))).join(" · ") : record(value);
  };
}

export function SettingsScreen() {
  const t = useTranslations("admin.settings");
  const a = useTranslations("admin");
  const names = useNames();
  const { user } = useSession();
  const settings = useSettings();

  if (user?.role !== "ADMIN") return <Banner tone="info">{a("adminOnly")}</Banner>;

  const groups: [string, SettingItem[]][] = [];
  for (const item of settings.data ?? []) {
    const group = groups.find(([name]) => name === item.group);
    if (group) group[1].push(item);
    else groups.push([item.group, [item]]);
  }
  return (
    <div className="flex max-w-240 flex-col gap-6">
      <PageHeader title={t("title")} subtitle={t("subtitle")} />
      <p className="text-small text-muted">{t("note")}</p>
      {settings.data ? (
        <>
          <nav aria-label={t("sections")}>
            <ul className="flex flex-wrap gap-4 text-small">
              {groups.map(([group]) => (
                <li key={group}>
                  <a href={`#settings-${group}`} className="underline underline-offset-4">
                    {names.group(group)}
                  </a>
                </li>
              ))}
              <li>
                <a href="#size-charts" className="underline underline-offset-4">
                  {t("sizeCharts.title")}
                </a>
              </li>
            </ul>
          </nav>
          {groups.map(([group, items]) => (
            <section key={group} id={`settings-${group}`} aria-labelledby={`settings-${group}-title`} className="flex flex-col gap-3">
              <h2 id={`settings-${group}-title`} className="text-subtitle">
                {names.group(group)}
              </h2>
              {items.map((item) => (
                <SettingCard key={item.key} item={item} all={settings.data} />
              ))}
            </section>
          ))}
        </>
      ) : (
        <ListState pending={settings.isPending} error={settings.error} empty={null} onRetry={() => void settings.refetch()} />
      )}
      <SizeChartsSection />
    </div>
  );
}

function useDraftError() {
  const t = useTranslations("admin.settings");
  const names = useNames();
  return (error: DraftError) => {
    const text = t(`errors.${error.code}`, { min: error.min ?? 0, max: error.max ?? 0 });
    if (error.row) return t("errors.at", { row: error.row, field: names.field(error.field ?? ""), text });
    if (error.field) return `${names.field(error.field)}: ${text}`;
    return text;
  };
}

function SettingCard({ item, all }: { item: SettingItem; all: SettingItem[] }) {
  const t = useTranslations("admin.settings");
  const errors = useTranslations("errors");
  const names = useNames();
  const show = useShow();
  const draftError = useDraftError();
  const date = useOrderDate();
  const api = useSettingsApi();
  const client = useQueryClient();
  const id = useId();
  const editor = editorKind(item.key, item.schema);
  const [draft, setDraft] = useState<Draft>(() => toDraft(editor, item.value));
  const [termsBump, setTermsBump] = useState("");
  const [notice, setNotice] = useState<string | null>(null);
  const [history, setHistory] = useState(false);
  // A new value from core (this save or another Admin's) resets the editor to it.
  const saved = JSON.stringify(item.value);
  const [seen, setSeen] = useState(saved);
  if (seen !== saved) {
    setSeen(saved);
    setDraft(toDraft(editor, item.value));
    setTermsBump("");
  }

  const parsed = fromDraft(editor, draft);
  const dirty = parsed.error !== undefined || !sameValue(parsed.value, item.value);
  const save = useMutation({
    mutationFn: ({ value, terms }: { value: unknown; terms?: string }) => api.put(item.key, value, terms),
    onSuccess: (answer) => {
      setNotice(t(answer.changed ? "saved" : "unchanged"));
      void client.invalidateQueries({ queryKey: SETTINGS_KEY });
    },
    onError: () => setNotice(null),
  });

  const currentTerms = all.find((other) => other.key === TERMS_KEY)?.value;
  const raising =
    item.key === RETENTION_KEY && typeof parsed.value === "number" && typeof item.value === "number" && parsed.value > item.value;
  const bumpAsked = raising || needsTermsBump(save.error);
  const newer = newerTerms(currentTerms);

  function submit() {
    if (parsed.error !== undefined || save.isPending) return;
    setNotice(null);
    save.mutate({ value: parsed.value, terms: bumpAsked && termsBump ? termsBump : undefined });
  }

  const boundsText = (spec: NumberSpec) =>
    spec.min !== undefined && spec.max !== undefined
      ? t("between", { min: spec.min, max: spec.max })
      : spec.min !== undefined
        ? t("atLeast", { min: spec.min })
        : null;
  const titleId = `${id}-title`;
  const noteId = `${id}-note`;
  const problem = parsed.error ? draftError(parsed.error) : null;
  const help = names.help(item.key);
  return (
    <article aria-labelledby={titleId} className="flex flex-col gap-3 border border-border p-5">
      <header className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex flex-col gap-0.5">
          <h3 id={titleId} className="text-body font-medium">
            {names.setting(item.key)}
          </h3>
          <code className="text-caption text-muted">{item.key}</code>
        </div>
        {item.public ? <Badge>{t("public")}</Badge> : null}
      </header>
      {help ? <p className="text-caption text-muted">{help}</p> : null}

      <SettingEditor editor={editor} draft={draft} onChange={setDraft} labelledBy={titleId} describedBy={noteId} invalid={Boolean(problem)} />
      <p id={noteId} aria-live="polite" className={cn("text-caption", problem ? "text-danger" : "text-muted")}>
        {problem ?? (editor.kind === "number" ? boundsText(editor.spec) : null)}
      </p>

      <Warnings item={item} editor={editor} parsed={parsed.value} dirty={dirty} />
      {bumpAsked ? (
        <div className="flex flex-col gap-2 bg-info-soft p-3 text-small text-info">
          <p>{needsTermsBump(save.error) ? t("termsBumpRequired") : t("retentionRaise")}</p>
          {newer.length ? (
            <label className="flex flex-col gap-1 text-foreground">
              <span className="text-caption font-medium">{t("termsBumpLabel")}</span>
              <select value={termsBump} onChange={(event) => setTermsBump(event.target.value)} className={cn(INPUT, "max-w-60")}>
                <option value="">{t("termsBumpNone")}</option>
                {newer.map((version) => (
                  <option key={version} value={version}>
                    {version}
                  </option>
                ))}
              </select>
            </label>
          ) : (
            <p>{t("noNewerTerms")}</p>
          )}
        </div>
      ) : null}

      <dl className="flex flex-wrap gap-x-6 gap-y-1 text-caption text-muted">
        <div className="flex gap-1">
          <dt>{t("default")}</dt>
          <dd className="text-foreground">{show(item.default)}</dd>
        </div>
        <div className="flex gap-1">
          <dt>{t("changed")}</dt>
          <dd className="text-foreground">
            {item.updated_at
              ? t("changedBy", { name: item.updated_by?.full_name ?? t("system"), date: date(item.updated_at) })
              : t("neverChanged")}
          </dd>
        </div>
      </dl>
      {save.error && !needsTermsBump(save.error) ? <Banner tone="danger">{errorMessage(errors, save.error)}</Banner> : null}
      {notice ? <Banner tone="info">{notice}</Banner> : null}
      <div className="flex flex-wrap justify-end gap-2">
        <Button size="sm" variant="ghost" onClick={() => setHistory(true)}>
          {t("history")}
        </Button>
        <Button
          size="sm"
          variant="outline"
          disabled={sameValue(parsed.value, item.default)}
          onClick={() => {
            setDraft(toDraft(editor, item.default));
            setNotice(t("defaultFilled"));
          }}
        >
          {t("restore")}
        </Button>
        <Button size="sm" disabled={!dirty || Boolean(problem) || save.isPending} aria-busy={save.isPending} onClick={submit}>
          {save.isPending ? t("saving") : t("save")}
        </Button>
      </div>
      <HistoryDrawer item={item} open={history} onOpenChange={setHistory} />
    </article>
  );
}

/** The plan's warnings: the terms (ADR 0029), the budget against this month's spend. */
function Warnings({ item, editor, parsed, dirty }: { item: SettingItem; editor: EditorKind; parsed: unknown; dirty: boolean }) {
  const t = useTranslations("admin.settings");
  if (item.key === TERMS_KEY && dirty && editor.kind === "terms") {
    return <p className="bg-warning/10 p-3 text-small text-warning">{t("termsWarning")}</p>;
  }
  if (item.key === BUDGET_KEY && typeof parsed === "number") return <BudgetWarning cap={parsed} dirty={dirty} />;
  return null;
}

function BudgetWarning({ cap, dirty }: { cap: number; dirty: boolean }) {
  const t = useTranslations("admin.settings");
  const format = useFormatter();
  const today = vietnamToday();
  const report = useReport(`${today.slice(0, 7)}-01`, today, dirty);
  const spent = report.data?.ai?.budget.spent_usd;
  if (!dirty || spent === undefined || cap >= spent) return null;
  return (
    <p className="bg-warning/10 p-3 text-small text-warning">
      {t("budgetWarning", { spent: format.number(spent, { style: "currency", currency: "USD" }) })}
    </p>
  );
}

function SettingEditor({
  editor,
  draft,
  onChange,
  labelledBy,
  describedBy,
  invalid,
}: {
  editor: EditorKind;
  draft: Draft;
  onChange: (draft: Draft) => void;
  labelledBy: string;
  describedBy: string;
  invalid: boolean;
}) {
  const t = useTranslations("admin.settings");
  const names = useNames();
  const aria = { "aria-labelledby": labelledBy, "aria-describedby": describedBy, "aria-invalid": invalid || undefined };
  switch (editor.kind) {
    case "boolean":
      return (
        <div className="flex items-center gap-3 text-small">
          <Switch checked={draft === true} onCheckedChange={onChange} {...aria} />
          <span aria-hidden>{t(draft === true ? "on" : "off")}</span>
        </div>
      );
    case "number":
      return (
        <input
          type="text"
          inputMode={editor.spec.integer ? "numeric" : "decimal"}
          value={String(draft)}
          onChange={(event) => onChange(event.target.value)}
          className={cn(INPUT, "max-w-48")}
          {...aria}
        />
      );
    case "terms": {
      const versions = termsVersions();
      const current = String(draft);
      return (
        <select value={current} onChange={(event) => onChange(event.target.value)} className={cn(INPUT, "max-w-60")} {...aria}>
          {versions.includes(current) ? null : (
            <option value={current} disabled>
              {t("termsNoText", { version: current })}
            </option>
          )}
          {versions.map((version) => (
            <option key={version} value={version}>
              {version}
            </option>
          ))}
        </select>
      );
    }
    case "text":
      return (
        <input
          type="text"
          value={String(draft)}
          maxLength={editor.maxLength}
          onChange={(event) => onChange(event.target.value)}
          className={cn(INPUT, "max-w-96")}
          {...aria}
        />
      );
    case "record": {
      const values = draft as Record<string, string>;
      return (
        <div role="group" aria-labelledby={labelledBy} aria-describedby={describedBy} className="flex flex-wrap gap-3">
          {editor.fields.map((field) => (
            <label key={field.name} className="flex flex-col gap-1 text-caption font-medium">
              {names.field(field.name)}
              <input
                type="text"
                inputMode={field.integer ? "numeric" : "decimal"}
                value={values[field.name] ?? ""}
                onChange={(event) => onChange({ ...values, [field.name]: event.target.value })}
                className={cn(INPUT, "w-40 font-normal")}
              />
            </label>
          ))}
        </div>
      );
    }
    case "table":
      return <TableEditor editor={editor} rows={draft as Record<string, string>[]} onChange={onChange} labelledBy={labelledBy} />;
    case "json":
      return (
        <textarea
          value={String(draft)}
          rows={6}
          onChange={(event) => onChange(event.target.value)}
          className="w-full border border-border bg-background px-2 py-1 font-mono text-caption aria-invalid:border-danger"
          {...aria}
        />
      );
  }
}

/** The fee tiers or the free-shipping rules: one row each, an empty distance meaning any. */
function TableEditor({
  editor,
  rows,
  onChange,
  labelledBy,
}: {
  editor: Extract<EditorKind, { kind: "table" }>;
  rows: Record<string, string>[];
  onChange: (rows: Record<string, string>[]) => void;
  labelledBy: string;
}) {
  const t = useTranslations("admin.settings");
  const names = useNames();
  const set = (index: number, name: string, value: string) =>
    onChange(rows.map((row, at) => (at === index ? { ...row, [name]: value } : row)));
  return (
    <div className="flex flex-col gap-2">
      <table aria-labelledby={labelledBy} className="w-full max-w-160 text-small">
        <thead>
          <tr>
            <th scope="col" className="w-10 bg-surface px-2 py-1 text-left text-caption font-medium text-muted">
              #
            </th>
            {editor.fields.map((field) => (
              <th key={field.name} scope="col" className="bg-surface px-2 py-1 text-left text-caption font-medium text-muted">
                {names.field(field.name)}
              </th>
            ))}
            <th scope="col" className="bg-surface px-2 py-1">
              <span className="sr-only">{t("rowActions")}</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row, index) => (
            <tr key={index} className="border-t border-border">
              <td className="px-2 py-1 text-muted">{index + 1}</td>
              {editor.fields.map((field) => (
                <td key={field.name} className="px-2 py-1">
                  <input
                    type="text"
                    inputMode={field.integer ? "numeric" : "decimal"}
                    aria-label={t("cell", { field: names.field(field.name), row: index + 1 })}
                    value={row[field.name] ?? ""}
                    placeholder={field.nullable ? t("noLimit") : undefined}
                    onChange={(event) => set(index, field.name, event.target.value)}
                    className={INPUT}
                  />
                </td>
              ))}
              <td className="px-2 py-1 text-right">
                <Button
                  size="sm"
                  variant="ghost"
                  disabled={rows.length <= editor.minItems}
                  aria-label={t("removeRow", { row: index + 1 })}
                  onClick={() => onChange(rows.filter((_, at) => at !== index))}
                >
                  {t("remove")}
                </Button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <Button
        size="sm"
        variant="outline"
        className="self-start"
        onClick={() => onChange([...rows, Object.fromEntries(editor.fields.map((field) => [field.name, ""]))])}
      >
        {t("addRow")}
      </Button>
    </div>
  );
}

/** "Lịch sử": the changes of one key, newest first, ten at a time. */
function HistoryDrawer({ item, open, onOpenChange }: { item: SettingItem; open: boolean; onOpenChange: (open: boolean) => void }) {
  const t = useTranslations("admin.settings");
  const names = useNames();
  const show = useShow();
  const date = useOrderDate();
  const [page, setPage] = useState(1);
  const history = useSettingHistory(item.key, page, open);
  const pages = history.data ? Math.max(1, Math.ceil(history.data.total / HISTORY_PAGE_SIZE)) : 1;
  return (
    <Drawer open={open} onOpenChange={onOpenChange} title={t("historyTitle", { name: names.setting(item.key) })} side="right">
      {history.data ? (
        history.data.items.length ? (
          <div className="flex flex-col gap-4">
            <ol className="flex flex-col">
              {history.data.items.map((row, index) => (
                <li key={`${row.created_at}-${index}`} className="flex flex-col gap-1 border-b border-border py-3 text-small">
                  <span className="text-caption text-muted">
                    {t("historyWhen", { date: date(row.created_at), name: row.actor?.full_name ?? t("system") })}
                  </span>
                  <HistoryValue label={t("historyBefore")}>{row.previous === null ? "—" : show(row.previous)}</HistoryValue>
                  <HistoryValue label={t("historyAfter")}>{show(row.value)}</HistoryValue>
                </li>
              ))}
            </ol>
            {pages > 1 ? (
              <div className="flex items-center justify-between text-small">
                <Button size="sm" variant="ghost" disabled={page <= 1} onClick={() => setPage(page - 1)}>
                  {t("historyNewer")}
                </Button>
                <span>{t("historyPage", { page, total: pages })}</span>
                <Button size="sm" variant="ghost" disabled={page >= pages} onClick={() => setPage(page + 1)}>
                  {t("historyOlder")}
                </Button>
              </div>
            ) : null}
          </div>
        ) : (
          <p className="text-small text-muted">{t("historyEmpty")}</p>
        )
      ) : (
        <ListState pending={history.isPending} error={history.error} empty={null} onRetry={() => void history.refetch()} />
      )}
    </Drawer>
  );
}

function HistoryValue({ label, children }: { label: string; children: ReactNode }) {
  return (
    <span className="wrap-anywhere">
      <span className="text-muted">{label} </span>
      {children}
    </span>
  );
}
