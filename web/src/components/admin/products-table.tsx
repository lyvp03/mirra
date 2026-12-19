"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useTranslations } from "next-intl";
import { useId, useState, type FormEvent } from "react";

import { useOrderDate } from "@/components/orders/order-detail-view";
import { ProductPhoto } from "@/components/shop/product-photo";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { useAdminCategories, useAdminProducts, type ProductFilter } from "@/lib/admin/catalog";
import { PRODUCT_STATUSES, type AdminProductRow, type ProductStatus } from "@/lib/admin/catalog-schemas";
import { formatVnd } from "@/lib/catalog/format";
import { cn } from "@/lib/utils";

import { DataTable, FilterTabs, ListState, PageHeader, Pagination, Td, Th } from "./table";

/** `/admin/products?q=&category=&status=&priced=false&page=` (D19). */
export function productsHref({ q, category, status, unpriced, page }: Partial<ProductFilter>): string {
  const query = new URLSearchParams();
  if (q) query.set("q", q);
  if (category) query.set("category", category);
  if (status) query.set("status", status);
  if (unpriced) query.set("priced", "false");
  if (page && page > 1) query.set("page", String(page));
  const text = query.toString();
  return text ? `/admin/products?${text}` : "/admin/products";
}

/** The filters picked on the screen, ahead of the address while it loads. */
type Chosen = Pick<ProductFilter, "category" | "unpriced">;

export const productHref = (id: string) => `/admin/products/${encodeURIComponent(id)}`;

/**
 * Screen A03 (UC17): every product, hidden ones too, newest change first; filtered by a search,
 * the category, the status and "no price yet", all in the address.
 */
export function ProductsTable({ filter }: { filter: ProductFilter }) {
  const t = useTranslations("admin.products");
  const router = useRouter();
  const list = useAdminProducts(filter);
  const categories = useAdminCategories();
  const id = useId();
  // The category and the box follow the click at once and the address afterwards (see the
  // inventory screen). A second change made before the address catches up builds on the first,
  // not on the address that is still loading, so neither change is lost.
  const [chosen, setChosen] = useState<Chosen>({ category: filter.category, unpriced: filter.unpriced });
  const [seen, setSeen] = useState<Chosen>(chosen);
  if (seen.category !== filter.category || seen.unpriced !== filter.unpriced) {
    const fromAddress = { category: filter.category, unpriced: filter.unpriced };
    setSeen(fromAddress);
    setChosen(fromAddress);
  }
  const current = { ...filter, ...chosen };
  function choose(change: Partial<Chosen>) {
    const next = { ...chosen, ...change };
    setChosen(next);
    router.push(productsHref({ ...filter, ...next, page: 1 }));
  }
  const tabs = [undefined, ...PRODUCT_STATUSES].map((status: ProductStatus | undefined) => ({
    value: status,
    label: status ? t(`status.${status}`) : t("all"),
    href: productsHref({ ...current, status, page: 1 }),
  }));
  return (
    <div className="flex flex-col gap-4">
      <PageHeader title={t("title")} subtitle={t("subtitle")}>
        <Button asChild>
          <Link href="/admin/products/new">{t("add")}</Link>
        </Button>
      </PageHeader>
      <div className="flex flex-wrap items-end gap-4">
        <SearchForm filter={current} />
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
            checked={chosen.unpriced}
            onChange={(event) => choose({ unpriced: event.target.checked })}
            className="size-4 accent-foreground"
          />
          {t("unpricedOnly")}
        </label>
      </div>
      <FilterTabs label={t("statusTabs")} tabs={tabs} current={filter.status} />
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
                <Th className="w-16">{t("columns.photo")}</Th>
                <Th className="min-w-48">{t("columns.name")}</Th>
                <Th>{t("columns.category")}</Th>
                <Th className="text-right">{t("columns.price")}</Th>
                <Th>{t("columns.status")}</Th>
                <Th>{t("columns.tryOn")}</Th>
                <Th>{t("columns.variants")}</Th>
                <Th>{t("columns.updated")}</Th>
                <Th>
                  <span className="sr-only">{t("edit")}</span>
                </Th>
              </tr>
            </thead>
            <tbody>
              {list.data.items.map((row) => (
                <ProductLine key={row.id} row={row} />
              ))}
            </tbody>
          </DataTable>
          <Pagination
            page={list.data.page}
            pageSize={list.data.page_size}
            total={list.data.total}
            href={(page) => productsHref({ ...filter, page })}
          />
        </>
      ) : null}
    </div>
  );
}

function ProductLine({ row }: { row: AdminProductRow }) {
  const t = useTranslations("admin.products");
  const date = useOrderDate();
  return (
    <tr className="hover:bg-surface/60">
      <Td>
        <div className="relative aspect-product w-12 bg-image">
          {row.thumbnail_url ? (
            <ProductPhoto src={row.thumbnail_url} alt="" />
          ) : (
            <span className="sr-only">{t("noPhoto")}</span>
          )}
        </div>
      </Td>
      <Td>
        <span className="flex items-center gap-2 font-medium">
          {row.name}
          {row.ai_generated ? (
            <Badge tone="ai">
              <span aria-hidden>{t("aiBadge")}</span>
              <span className="sr-only">{t("aiGenerated")}</span>
            </Badge>
          ) : null}
        </span>
        {row.name_vi ? <span className="block text-caption text-muted">{row.name_vi}</span> : null}
      </Td>
      <Td>{row.category.name}</Td>
      <Td className="text-right whitespace-nowrap">
        {row.price === null ? (
          <span className="text-warning">{t("noPrice")}</span>
        ) : row.sale_price !== null && row.sale_price < row.price ? (
          <>
            <span className="block font-semibold text-sale">{formatVnd(row.sale_price)}</span>
            <span className="block text-caption text-muted">
              <span className="sr-only">{t("basePrice", { price: formatVnd(row.price) })}</span>
              <span aria-hidden className="line-through">
                {formatVnd(row.price)}
              </span>
            </span>
          </>
        ) : (
          formatVnd(row.price)
        )}
      </Td>
      <Td className="whitespace-nowrap">
        <span className={cn(row.status === "PUBLISHED" ? "text-success" : "text-muted")}>
          {t(`status.${row.status}`)}
        </span>
      </Td>
      <Td className="whitespace-nowrap">{row.try_on_enabled ? t("tryOnOn") : t("tryOnOff")}</Td>
      <Td className="whitespace-nowrap">{t("variantsStock", { count: row.variant_count, stock: row.stock_total })}</Td>
      <Td className="whitespace-nowrap">{date(row.updated_at)}</Td>
      <Td className="text-right">
        <Link
          href={productHref(row.id)}
          aria-label={t("editOf", { name: row.name })}
          className="inline-block py-1.5 text-small underline underline-offset-4"
        >
          {t("edit")}
        </Link>
      </Td>
    </tr>
  );
}

function SearchForm({ filter }: { filter: ProductFilter }) {
  const t = useTranslations("admin.products");
  const router = useRouter();
  const id = useId();
  const [q, setQ] = useState(filter.q ?? "");
  function submit(event: FormEvent) {
    event.preventDefault();
    router.push(productsHref({ ...filter, q: q.trim() || undefined, page: 1 }));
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
          <Link href={productsHref({ ...filter, q: undefined, page: 1 })} onClick={() => setQ("")}>
            {t("clear")}
          </Link>
        </Button>
      ) : null}
    </form>
  );
}
