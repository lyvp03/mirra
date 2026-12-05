"use client";

// "Bảng size" of A11 (plan C9 D23): the Admin corrects a size chart, its name and its table (a
// size per row, a text per measure such as "82-85"). Logged by core, no history. Every cell is
// optional: an empty one is left out of its row.
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import { useId, useState, type FormEvent } from "react";

import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { TextField } from "@/components/ui/text-field";
import { sizeChartsKey, useSizeCharts } from "@/lib/admin/catalog";
import { sizeChartKey, useSettingsApi, useSizeChart } from "@/lib/admin/settings";
import type { Measurements, SizeChartBody, SizeChartDetail } from "@/lib/admin/settings-schemas";
import { errorMessage } from "@/lib/api";

import { SelectField } from "./fields";
import { ListState } from "./table";

const INPUT = "h-9 w-full min-w-16 border border-border bg-background px-2 text-small hover:border-muted";
const NAME_MAX = 100;
const CELL_MAX = 50;
const MAX_MEASURES = 20;
const MAX_ROWS = 30;
const KEY = /^[a-z][a-z0-9_]*$/;

type Column = { key: string; measure: boolean };
type Table = { name: string; columns: Column[]; rows: Record<string, string>[] };
type TableError = "name" | "sizes" | "duplicateSize" | "cell" | "measures" | "rows";

/** The chart as the editor holds it: the measures, then the other columns rows have (e.g. kg). */
export function tableOf(chart: Pick<SizeChartDetail, "name" | "measurements">): Table {
  const { measures, rows } = chart.measurements;
  const extra = [...new Set(rows.flatMap((row) => Object.keys(row)))].filter(
    (key) => key !== "size" && !measures.includes(key),
  );
  return {
    name: chart.name,
    columns: [...measures.map((key) => ({ key, measure: true })), ...extra.map((key) => ({ key, measure: false }))],
    rows: rows.map((row) => ({ ...row, size: row.size ?? "" })),
  };
}

/** The body of `PUT /admin/size-charts/{id}`, or what is wrong first. */
export function bodyOf(table: Table): { body: SizeChartBody; error?: undefined } | { body?: undefined; error: TableError } {
  const name = table.name.trim();
  if (!name || [...name].length > NAME_MAX) return { error: "name" };
  const measures = table.columns.filter((column) => column.measure).map((column) => column.key);
  if (!measures.length || measures.length > MAX_MEASURES) return { error: "measures" };
  if (!table.rows.length || table.rows.length > MAX_ROWS) return { error: "rows" };
  const rows: Measurements["rows"] = [];
  for (const row of table.rows) {
    const size = (row.size ?? "").trim();
    if (!size) return { error: "sizes" };
    const out: Record<string, string> = { size };
    for (const { key } of table.columns) {
      const cell = (row[key] ?? "").trim();
      if ([...cell].length > CELL_MAX) return { error: "cell" };
      if (cell) out[key] = cell;
    }
    rows.push(out);
  }
  if (new Set(rows.map((row) => row.size)).size !== rows.length) return { error: "duplicateSize" };
  return { body: { name, measurements: { measures, rows } } };
}

export function SizeChartsSection() {
  const t = useTranslations("admin.settings.sizeCharts");
  const charts = useSizeCharts();
  const [chosen, setChosen] = useState("");
  const id = chosen || charts.data?.[0]?.id || "";
  return (
    <section id="size-charts" aria-labelledby="size-charts-title" className="flex flex-col gap-3">
      <h2 id="size-charts-title" className="text-subtitle">
        {t("title")}
      </h2>
      <p className="text-small text-muted">{t("text")}</p>
      {charts.data ? (
        charts.data.length ? (
          <>
            <div className="max-w-80">
              <SelectField label={t("choose")} value={id} onChange={(event) => setChosen(event.target.value)}>
                {charts.data.map((chart) => (
                  <option key={chart.id} value={chart.id}>
                    {chart.name}
                  </option>
                ))}
              </SelectField>
            </div>
            {id ? <SizeChartEditor key={id} id={id} /> : null}
          </>
        ) : (
          <p className="text-small text-muted">{t("empty")}</p>
        )
      ) : (
        <ListState pending={charts.isPending} error={charts.error} empty={null} onRetry={() => void charts.refetch()} />
      )}
    </section>
  );
}

function SizeChartEditor({ id }: { id: string }) {
  const chart = useSizeChart(id);
  if (!chart.data) {
    return <ListState pending={chart.isPending} error={chart.error} empty={null} onRetry={() => void chart.refetch()} />;
  }
  return <SizeChartForm chart={chart.data} />;
}

function SizeChartForm({ chart }: { chart: SizeChartDetail }) {
  const t = useTranslations("admin.settings.sizeCharts");
  const measures = useTranslations("sizeGuide.measures");
  const errors = useTranslations("errors");
  const api = useSettingsApi();
  const client = useQueryClient();
  const id = useId();
  const [table, setTable] = useState<Table>(() => tableOf(chart));
  const [newColumn, setNewColumn] = useState("");
  const [columnError, setColumnError] = useState(false);
  const [invalid, setInvalid] = useState<TableError | null>(null);
  const [saved, setSaved] = useState(false);
  const save = useMutation({
    mutationFn: (body: SizeChartBody) => api.putSizeChart(chart.id, body),
    onSuccess: (answer) => {
      setSaved(true);
      client.setQueryData(sizeChartKey(chart.id), answer);
      void client.invalidateQueries({ queryKey: sizeChartsKey });
    },
  });
  const label = (key: string) => (measures.has(key as never) ? `${measures(key as never)} (${key})` : key);
  const setCell = (index: number, key: string, value: string) => {
    setSaved(false);
    setTable({ ...table, rows: table.rows.map((row, at) => (at === index ? { ...row, [key]: value } : row)) });
  };

  function addColumn() {
    const key = newColumn.trim();
    if (!KEY.test(key) || key === "size" || table.columns.some((column) => column.key === key)) {
      setColumnError(true);
      return;
    }
    setColumnError(false);
    setNewColumn("");
    setTable({ ...table, columns: [...table.columns, { key, measure: true }] });
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    if (save.isPending) return;
    const checked = bodyOf(table);
    setInvalid(checked.error ?? null);
    setSaved(false);
    if (checked.body) save.mutate(checked.body);
  }

  return (
    <form noValidate onSubmit={submit} aria-label={t("formOf", { name: chart.name })} className="flex flex-col gap-4 border border-border p-5">
      <div className="max-w-96">
        <TextField
          label={t("name")}
          value={table.name}
          maxLength={NAME_MAX}
          onChange={(event) => setTable({ ...table, name: event.target.value })}
          error={invalid === "name" ? t("errors.name") : undefined}
        />
      </div>
      <div className="overflow-x-auto">
        <table aria-label={t("table")} className="text-small">
          <thead>
            <tr>
              <th scope="col" className="bg-surface px-2 py-1 text-left text-caption font-medium text-muted">
                {t("size")}
              </th>
              {table.columns.map((column) => (
                <th key={column.key} scope="col" className="bg-surface px-2 py-1 text-left text-caption font-medium text-muted">
                  <span className="flex items-center gap-1 whitespace-nowrap">
                    {label(column.key)}
                    {column.measure ? null : <span className="font-normal">{t("extra")}</span>}
                    <Button
                      size="inline"
                      variant="link"
                      aria-label={t("removeColumn", { name: label(column.key) })}
                      onClick={() => setTable({ ...table, columns: table.columns.filter((other) => other !== column) })}
                    >
                      ×
                    </Button>
                  </span>
                </th>
              ))}
              <th scope="col" className="bg-surface px-2 py-1">
                <span className="sr-only">{t("rowActions")}</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {table.rows.map((row, index) => (
              <tr key={index} className="border-t border-border">
                <td className="px-2 py-1">
                  <input
                    aria-label={t("sizeOf", { row: index + 1 })}
                    value={row.size ?? ""}
                    maxLength={CELL_MAX}
                    onChange={(event) => setCell(index, "size", event.target.value)}
                    className={INPUT}
                  />
                </td>
                {table.columns.map((column) => (
                  <td key={column.key} className="px-2 py-1">
                    <input
                      aria-label={t("cell", { name: label(column.key), size: row.size || index + 1 })}
                      value={row[column.key] ?? ""}
                      maxLength={CELL_MAX}
                      onChange={(event) => setCell(index, column.key, event.target.value)}
                      className={INPUT}
                    />
                  </td>
                ))}
                <td className="px-2 py-1">
                  <Button
                    size="sm"
                    variant="ghost"
                    aria-label={t("removeRow", { size: row.size || index + 1 })}
                    onClick={() => setTable({ ...table, rows: table.rows.filter((_, at) => at !== index) })}
                  >
                    {t("remove")}
                  </Button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="flex flex-wrap items-end gap-3">
        <Button size="sm" variant="outline" onClick={() => setTable({ ...table, rows: [...table.rows, { size: "" }] })}>
          {t("addRow")}
        </Button>
        <div className="flex flex-col gap-1">
          <label htmlFor={`${id}-column`} className="text-caption font-medium">
            {t("newColumn")}
          </label>
          <input
            id={`${id}-column`}
            value={newColumn}
            maxLength={CELL_MAX}
            placeholder={t("newColumnHint")}
            aria-invalid={columnError || undefined}
            aria-describedby={columnError ? `${id}-column-error` : undefined}
            onChange={(event) => setNewColumn(event.target.value)}
            className="h-9 w-48 border border-border bg-background px-2 text-small aria-invalid:border-danger"
          />
        </div>
        <Button size="sm" variant="outline" onClick={addColumn}>
          {t("addColumn")}
        </Button>
        {columnError ? (
          <p id={`${id}-column-error`} className="w-full text-caption text-danger">
            {t("errors.column")}
          </p>
        ) : null}
      </div>
      {invalid && invalid !== "name" ? <Banner tone="danger">{t(`errors.${invalid}`)}</Banner> : null}
      {save.error ? <Banner tone="danger">{errorMessage(errors, save.error)}</Banner> : null}
      {saved ? <Banner tone="info">{t("saved")}</Banner> : null}
      <div className="flex justify-end">
        <Button type="submit" disabled={save.isPending} aria-busy={save.isPending}>
          {t("save")}
        </Button>
      </div>
    </form>
  );
}
