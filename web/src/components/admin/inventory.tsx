"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useTranslations } from "next-intl";
import { useId, useState, type FormEvent } from "react";

import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { Modal, ModalClose } from "@/components/ui/modal";
import { TextField } from "@/components/ui/text-field";
import { ADMIN_KEY, useAdminApi, useInventory, type StockFilter } from "@/lib/admin/api";
import { useAdminCategories } from "@/lib/admin/catalog";
import { adjustSchema, NOTE_MAX, refusedAdminFields, type AdminValidationKey } from "@/lib/admin/forms";
import { ADJUST_REASONS, type AdjustmentBody, type AdjustReason, type StockRow } from "@/lib/admin/schemas";
import { ApiError, errorMessage } from "@/lib/api";
import { check } from "@/lib/auth/forms";
import { cn } from "@/lib/utils";

import { ledgerHref } from "./ledger";
import { DataTable, ListState, PageHeader, Pagination, StatCard, Td, Th } from "./table";

/** `/admin/inventory?low_stock=true&q=&category=&page=`. */
export function inventoryHref({ lowStock, q, category, page }: Partial<StockFilter>): string {
  const query = new URLSearchParams();
  if (lowStock) query.set("low_stock", "true");
  if (q) query.set("q", q);
  if (category) query.set("category", category);
  if (page && page > 1) query.set("page", String(page));
  const text = query.toString();
  return text ? `/admin/inventory?${text}` : "/admin/inventory";
}

/** The filters picked on the screen, ahead of the address while it loads. */
type Chosen = Pick<StockFilter, "lowStock" | "category">;

/** Screen A05 (UC19.1, UC19.2): the stock of every variant, low stock marked, each adjustable. */
export function InventoryScreen({ filter }: { filter: StockFilter }) {
  const t = useTranslations("admin.inventoryList");
  const router = useRouter();
  const list = useInventory(filter);
  // Every low SKU of the shop, whatever the list is filtered by.
  const low = useInventory({ lowStock: true, page: 1 });
  const categories = useAdminCategories();
  const id = useId();
  const client = useQueryClient();
  const [done, setDone] = useState<StockRow | null>(null);
  // The box follows the click at once and the address afterwards: bound to the address alone it
  // would not move until the navigation lands (a controlled input a click cannot change).
  // The category does the same, and a second change builds on the first (see the products screen).
  const [chosen, setChosen] = useState<Chosen>({ lowStock: filter.lowStock, category: filter.category });
  const [seen, setSeen] = useState<Chosen>(chosen);
  if (seen.lowStock !== filter.lowStock || seen.category !== filter.category) {
    const fromAddress = { lowStock: filter.lowStock, category: filter.category };
    setSeen(fromAddress);
    setChosen(fromAddress);
  }
  function choose(change: Partial<Chosen>) {
    const next = { ...chosen, ...change };
    setChosen(next);
    router.push(inventoryHref({ ...filter, ...next, page: 1 }));
  }

  function adjusted(row: StockRow) {
    setDone(row);
    void client.invalidateQueries({ queryKey: ADMIN_KEY });
  }
  return (
    <div className="flex flex-col gap-4">
      <PageHeader title={t("title")} subtitle={t("subtitle")}>
        <SearchForm filter={filter} />
      </PageHeader>
      <dl className="grid grid-cols-4">
        <StatCard label={t("lowCount")} value={low.data ? String(low.data.total) : "—"} />
      </dl>
      <div className="flex flex-wrap items-end gap-4">
        <div className="flex flex-col gap-1">
          <label htmlFor={`${id}-category`} className="text-caption font-medium">
            {t("category")}
          </label>
          <select
            id={`${id}-category`}
            value={chosen.category ?? ""}
            onChange={(event) => choose({ category: event.target.value || undefined })}
            className="h-9 w-56 border border-border bg-background px-2 text-small hover:border-muted"
          >
            <option value="">{t("allCategories")}</option>
            {categories.data?.map((category) => (
              <option key={category.slug} value={category.slug}>
                {category.name}
              </option>
            ))}
          </select>
        </div>
        <label className="flex h-9 cursor-pointer items-center gap-2 text-small">
          <input
            type="checkbox"
            checked={chosen.lowStock}
            onChange={(event) => choose({ lowStock: event.target.checked })}
            className="size-4 accent-foreground"
          />
          {t("lowOnly")}
        </label>
      </div>
      {done ? <Banner tone="info">{t("done", { sku: done.sku })}</Banner> : null}
      <ListState
        pending={list.isPending}
        error={list.error}
        empty={list.data && list.data.items.length === 0 ? t("empty") : null}
        onRetry={() => void list.refetch()}
      />
      {list.data?.items.length ? (
        <>
          <DataTable label={t("table")} busy={list.isFetching}>
            <thead>
              <tr>
                <Th>{t("columns.sku")}</Th>
                <Th>{t("columns.product")}</Th>
                <Th>{t("columns.color")}</Th>
                <Th>{t("columns.size")}</Th>
                <Th className="text-right">{t("columns.stock")}</Th>
                <Th>{t("columns.state")}</Th>
                <Th>
                  <span className="sr-only">{t("adjust")}</span>
                </Th>
              </tr>
            </thead>
            <tbody>
              {list.data.items.map((row) => (
                <StockLine key={row.variant_id} row={row} onAdjusted={adjusted} />
              ))}
            </tbody>
          </DataTable>
          <Pagination
            page={list.data.page}
            pageSize={list.data.page_size}
            total={list.data.total}
            href={(page) => inventoryHref({ ...filter, page })}
          />
        </>
      ) : null}
    </div>
  );
}

function StockLine({ row, onAdjusted }: { row: StockRow; onAdjusted: (row: StockRow) => void }) {
  const t = useTranslations("admin.inventoryList");
  const state = row.stock === 0 ? "out" : row.low_stock ? "low" : "ok";
  return (
    <tr className={cn("hover:bg-surface/60", state !== "ok" && "bg-warning/5")}>
      <Td className="font-medium whitespace-nowrap">{row.sku}</Td>
      <Td>
        <span className="block">{row.product_name}</span>
        {row.product_status !== "PUBLISHED" ? (
          <span className="block text-caption text-muted">{t("hidden")}</span>
        ) : null}
      </Td>
      <Td>{row.color}</Td>
      <Td>{row.size}</Td>
      <Td className={cn("text-right font-semibold", state !== "ok" && "text-warning")}>{row.stock}</Td>
      <Td>
        <span className={state === "ok" ? "text-muted" : state === "out" ? "text-danger" : "text-warning"}>
          {t(state)}
        </span>
      </Td>
      <Td className="text-right whitespace-nowrap">
        <span className="inline-flex items-center gap-3">
          <Link
            href={ledgerHref({ variantId: row.variant_id })}
            aria-label={t("ledgerOf", { sku: row.sku })}
            className="inline-block py-1.5 text-small underline underline-offset-4"
          >
            {t("ledger")}
          </Link>
          <AdjustDialog row={row} onDone={onAdjusted} />
        </span>
      </Td>
    </tr>
  );
}

type Field = "delta" | "reason" | "note";
type Invalid = Partial<Record<Field, AdminValidationKey>>;
const SERVER_TEXTS: Record<Field, AdminValidationKey> = {
  delta: "deltaInvalid",
  reason: "deltaInvalid",
  note: "noteRequired",
};

/**
 * One ledger row (UC19.2): received stock (+) or an adjustment (±) with a note, never below zero
 * afterwards; `POST /admin/inventory/adjustments`. Core refuses a negative result too
 * (`INVALID_QUANTITY`, with the stock it knows).
 */
function AdjustDialog({ row, onDone }: { row: StockRow; onDone: (row: StockRow) => void }) {
  const t = useTranslations("admin.inventoryList");
  const a = useTranslations("admin");
  const v = useTranslations("admin.validation");
  const errors = useTranslations("errors");
  const api = useAdminApi();
  const id = useId();
  const [open, setOpen] = useState(false);
  const [delta, setDelta] = useState("");
  const [reason, setReason] = useState<AdjustReason>("RECEIVE");
  const [note, setNote] = useState("");
  const [invalid, setInvalid] = useState<Invalid>({});
  const adjust = useMutation({
    mutationFn: (body: AdjustmentBody) => api.adjust(body),
    onSuccess: (next) => {
      setOpen(false);
      onDone(next);
    },
    onError: (error) => {
      const fields = refusedAdminFields(error, SERVER_TEXTS);
      if (error instanceof ApiError && error.code === "INVALID_QUANTITY") fields.delta = "stockNegative";
      setInvalid(fields);
    },
  });

  function reset(next: boolean) {
    setOpen(next);
    if (!next) return;
    setDelta("");
    setReason("RECEIVE");
    setNote("");
    setInvalid({});
    adjust.reset();
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    if (adjust.isPending) return;
    const checked = check(adjustSchema(row.stock), { delta, reason, note });
    setInvalid((checked.errors ?? {}) as Invalid);
    if (checked.data) {
      adjust.mutate({
        variant_id: row.variant_id,
        delta: checked.data.delta,
        reason: checked.data.reason,
        note: checked.data.note || null,
      });
    }
  }

  const parsed = /^[+-]?\d+$/.test(delta.trim()) ? Number(delta) : null;
  const generic = adjust.error && !Object.keys(invalid).length ? adjust.error : null;
  return (
    <>
      <Button size="sm" variant="outline" aria-label={t("adjustOf", { sku: row.sku })} onClick={() => reset(true)}>
        {t("adjust")}
      </Button>
      <Modal
        open={open}
        onOpenChange={reset}
        title={t("dialogTitle")}
        description={t("dialogText", { product: row.product_name, color: row.color, size: row.size, stock: row.stock })}
      >
        <form noValidate onSubmit={submit} className="flex flex-col gap-4">
          <div className="flex flex-col gap-1.5">
            <label htmlFor={`${id}-reason`} className="text-small font-medium">
              {t("reason")}
            </label>
            <select
              id={`${id}-reason`}
              value={reason}
              onChange={(event) => setReason(event.target.value as AdjustReason)}
              className="h-11 w-full border border-border bg-background px-3 text-body hover:border-muted"
            >
              {ADJUST_REASONS.map((option) => (
                <option key={option} value={option}>
                  {t(option)}
                </option>
              ))}
            </select>
          </div>
          <TextField
            label={t("delta")}
            value={delta}
            inputMode="numeric"
            autoComplete="off"
            onChange={(event) => {
              setDelta(event.target.value);
              // A new quantity is judged anew: the note under the field shows the stock again.
              setInvalid((current) => Object.fromEntries(Object.entries(current).filter(([k]) => k !== "delta")));
            }}
            error={invalid.delta ? v(invalid.delta) : undefined}
            help={parsed !== null && !invalid.delta ? t("after", { stock: row.stock + parsed }) : undefined}
          />
          <div className="flex flex-col gap-1.5">
            <label htmlFor={`${id}-note`} className="text-small font-medium">
              {reason === "ADJUST" ? t("noteRequiredLabel") : t("note")}
            </label>
            <textarea
              id={`${id}-note`}
              value={note}
              maxLength={NOTE_MAX}
              rows={2}
              onChange={(event) => setNote(event.target.value)}
              aria-invalid={invalid.note ? true : undefined}
              aria-describedby={invalid.note ? `${id}-note-error` : undefined}
              className="w-full border border-border bg-background px-3 py-2 text-body hover:border-muted aria-invalid:border-danger"
            />
            {invalid.note ? (
              <p id={`${id}-note-error`} className="text-caption text-danger">
                {v(invalid.note)}
              </p>
            ) : null}
          </div>
          {generic ? <Banner tone="danger">{errorMessage(errors, generic)}</Banner> : null}
          <div className="flex flex-wrap justify-end gap-3">
            <ModalClose asChild>
              <Button variant="outline">{a("close")}</Button>
            </ModalClose>
            <Button type="submit" disabled={adjust.isPending} aria-busy={adjust.isPending}>
              {adjust.isPending ? t("submitting") : t("submit")}
            </Button>
          </div>
        </form>
      </Modal>
    </>
  );
}

function SearchForm({ filter }: { filter: StockFilter }) {
  const t = useTranslations("admin.inventoryList");
  const router = useRouter();
  const id = useId();
  const [q, setQ] = useState(filter.q ?? "");
  function submit(event: FormEvent) {
    event.preventDefault();
    router.push(inventoryHref({ lowStock: filter.lowStock, q: q.trim() || undefined }));
  }
  return (
    <form role="search" onSubmit={submit} className="flex items-end gap-2">
      <div className="flex flex-col gap-1">
        <label htmlFor={id} className="text-caption font-medium">
          {t("search")}
        </label>
        <input
          id={id}
          type="search"
          value={q}
          placeholder={t("searchHint")}
          onChange={(event) => setQ(event.target.value)}
          className="h-9 w-72 border border-border bg-background px-3 text-small hover:border-muted"
        />
      </div>
      <Button type="submit" size="sm" variant="outline">
        {t("searchButton")}
      </Button>
      {filter.q ? (
        <Button asChild size="sm" variant="ghost">
          <Link href={inventoryHref({ lowStock: filter.lowStock })} onClick={() => setQ("")}>
            {t("clear")}
          </Link>
        </Button>
      ) : null}
    </form>
  );
}
