"use client";

import { useMutation } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import { useId, useState, type FormEvent } from "react";

import { useOrderDate } from "@/components/orders/order-detail-view";
import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { Modal, ModalClose } from "@/components/ui/modal";
import { Switch } from "@/components/ui/switch";
import { TextField } from "@/components/ui/text-field";
import {
  problemList,
  problemText,
  useCatalogAdminApi,
  useProductCache,
  usePromotions,
} from "@/lib/admin/catalog";
import {
  priceSchema,
  promotionFormSchema,
  utcToVietnamInput,
  vietnamInputToUtc,
  type ProductValidationKey,
} from "@/lib/admin/catalog-forms";
import {
  MISSING,
  type AdminProduct,
  type Missing,
  type Promotion,
  type PromotionBody,
  type PromotionState,
} from "@/lib/admin/catalog-schemas";
import { ApiError, errorMessage } from "@/lib/api";
import { check } from "@/lib/auth/forms";
import { formatVnd } from "@/lib/catalog/format";
import { cn } from "@/lib/utils";

import { ConfirmDialog, EditorSection } from "./fields";
import { DataTable, ListState, Td, Th } from "./table";

/** "Còn thiếu để công khai: giá, ảnh." from `missing` of `NOT_PUBLISHABLE` or `publish_missing`. */
function useMissingText() {
  const t = useTranslations("admin.products.pricing");
  return (missing: readonly string[]) => {
    const known = MISSING.filter((item) => missing.includes(item));
    return known.length ? t("missing", { items: known.map((item: Missing) => t(`missingItems.${item}`)).join(", ") }) : null;
  };
}

/**
 * "Thử đồ" of A04 (UC17.4): one switch per product (D4). An accessory never; every variant
 * colour needs a reference photo, which core checks (`FLAT_LAY_REQUIRED` with the colours).
 */
export function TryOnSection({ product }: { product: AdminProduct }) {
  const t = useTranslations("admin.products.tryOn");
  const errors = useTranslations("errors");
  const api = useCatalogAdminApi();
  const cache = useProductCache(product.id);
  const id = useId();
  const [done, setDone] = useState<string | null>(null);
  const toggle = useMutation({
    mutationFn: (enabled: boolean) => api.setTryOn(product.id, enabled),
    onSuccess: (next) => {
      setDone(next.try_on_enabled ? t("enabled") : t("disabled"));
      cache.put(next);
    },
  });
  const accessory = product.category.slot === "ACCESSORY";
  const missing = product.colours.filter((colour) => !colour.has_reference).map((colour) => colour.color);

  let refusal: string | null = null;
  if (toggle.error) {
    const error = toggle.error;
    if (error instanceof ApiError && error.code === "FLAT_LAY_REQUIRED") {
      refusal =
        problemText(error, "reason") === "ACCESSORY"
          ? t("accessory", { category: product.category.name })
          : `${errorMessage(errors, error)} ${t("missing", { colors: problemList(error, "colors").join(", ") })}`;
    } else {
      refusal = errorMessage(errors, error);
    }
  }
  return (
    <EditorSection id="try-on" title={t("title")} text={t("text")}>
      <div className="flex items-center gap-3">
        <Switch
          checked={product.try_on_enabled}
          disabled={(accessory && !product.try_on_enabled) || toggle.isPending}
          aria-labelledby={`${id}-label`}
          aria-describedby={accessory ? `${id}-reason` : undefined}
          onCheckedChange={(enabled) => {
            setDone(null);
            toggle.mutate(enabled);
          }}
        />
        <span id={`${id}-label`} className="text-small font-medium">
          {t("label")}
        </span>
      </div>
      {accessory ? (
        <p id={`${id}-reason`} className="text-small text-muted">
          {t("accessory", { category: product.category.name })}
        </p>
      ) : missing.length && !refusal ? (
        <p className="text-small text-warning">{t("missing", { colors: missing.join(", ") })}</p>
      ) : null}
      {done ? <Banner tone="info">{done}</Banner> : null}
      {refusal ? <Banner tone="danger">{refusal}</Banner> : null}
    </EditorSection>
  );
}

/**
 * "Giá & hiển thị" of A04 (UC22.1, D2): an Admin sets the price and may publish with it; once
 * priced, Staff and Admin hide or show the product. Staff see the price only.
 */
export function PricingSection({ product, admin }: { product: AdminProduct; admin: boolean }) {
  const t = useTranslations("admin.products.pricing");
  const errors = useTranslations("errors");
  const api = useCatalogAdminApi();
  const cache = useProductCache(product.id);
  const missingText = useMissingText();
  const [done, setDone] = useState<string | null>(null);
  const visibility = useMutation({
    mutationFn: (status: AdminProduct["status"]) => api.updateProduct(product.id, { status }),
    onSuccess: (next) => {
      setDone(next.status === "PUBLISHED" ? t("shownDone") : t("hiddenDone"));
      cache.put(next);
    },
  });
  const published = product.status === "PUBLISHED";
  const refusal = (error: unknown) =>
    error instanceof ApiError && error.code === "NOT_PUBLISHABLE"
      ? (missingText(problemList(error, "missing")) ?? errorMessage(errors, error))
      : errorMessage(errors, error);
  // Missing pieces other than the price, which the form below supplies.
  const hint = published ? null : missingText(product.publish_missing.filter((item) => !admin || item !== "PRICE"));
  return (
    <EditorSection id="pricing" title={t("title")}>
      {admin ? (
        <PriceForm product={product} onDone={setDone} refusal={refusal} />
      ) : (
        <dl className="flex flex-col gap-1 text-small">
          <dt className="text-muted">{t("currentPrice")}</dt>
          <dd className="text-subtitle font-semibold">
            {product.price === null ? t("noPrice") : formatVnd(product.price)}
          </dd>
          {product.price === null ? <dd className="text-muted">{t("staffNoPrice")}</dd> : null}
          {product.sale_price !== null ? (
            <dd className="text-sale">{t("salePrice", { price: formatVnd(product.sale_price) })}</dd>
          ) : null}
        </dl>
      )}
      <div className="flex flex-col gap-2 border-t border-border pt-4">
        <h3 className="text-small font-medium">{t("visibility")}</h3>
        <p className="text-small">{published ? t("published") : t("hidden")}</p>
        {hint ? <p className="text-small text-warning">{hint}</p> : null}
        {product.price !== null ? (
          <div>
            <Button
              variant="outline"
              disabled={visibility.isPending}
              aria-busy={visibility.isPending}
              onClick={() => {
                setDone(null);
                visibility.mutate(published ? "HIDDEN" : "PUBLISHED");
              }}
            >
              {published ? t("hide") : t("show")}
            </Button>
          </div>
        ) : null}
        {visibility.error ? <Banner tone="danger">{refusal(visibility.error)}</Banner> : null}
      </div>
      {done ? <Banner tone="info">{done}</Banner> : null}
    </EditorSection>
  );
}

function PriceForm({
  product,
  onDone,
  refusal,
}: {
  product: AdminProduct;
  onDone: (message: string) => void;
  refusal: (error: unknown) => string;
}) {
  const t = useTranslations("admin.products.pricing");
  const v = useTranslations("admin.products.validation");
  const api = useCatalogAdminApi();
  const cache = useProductCache(product.id);
  const promotions = usePromotions(product.id);
  const [price, setPrice] = useState(product.price === null ? "" : String(product.price));
  const [publish, setPublish] = useState(false);
  const [invalid, setInvalid] = useState<ProductValidationKey | null>(null);
  const published = product.status === "PUBLISHED";
  const save = useMutation({
    mutationFn: (body: { price: number; publish: boolean }) => api.setPrice(product.id, body),
    onSuccess: (next, body) => {
      onDone(body.publish && !published ? t("savedPublished") : t("saved"));
      setPublish(false);
      setPrice(next.price === null ? "" : String(next.price));
      cache.put(next);
      cache.rereadPromotions();
    },
  });

  function submit(event: FormEvent) {
    event.preventDefault();
    if (save.isPending) return;
    const checked = check(priceSchema, { price });
    setInvalid((checked.errors?.price as ProductValidationKey | undefined) ?? null);
    // A published product stays published (D2): `publish` is never sent as a way to hide it.
    if (checked.data) save.mutate({ price: checked.data.price, publish: published || publish });
  }

  // D15: a later lower price is allowed; the calculator takes the lower one, so it is flagged.
  const above =
    product.price !== null &&
    (promotions.data ?? []).some((promotion) => promotion.state !== "ENDED" && promotion.sale_price >= product.price!);
  return (
    <form noValidate onSubmit={submit} className="flex flex-col gap-4">
      <div className="grid grid-cols-2 items-start gap-4">
        <TextField
          label={t("price")}
          value={price}
          inputMode="numeric"
          autoComplete="off"
          onChange={(event) => setPrice(event.target.value)}
          help={t("priceHelp")}
          error={invalid ? v(invalid) : undefined}
        />
        {product.sale_price !== null ? (
          <p className="pt-8 text-small text-sale">{t("salePrice", { price: formatVnd(product.sale_price) })}</p>
        ) : null}
      </div>
      {published ? null : (
        <div className="flex flex-col gap-1">
          <label className="flex cursor-pointer items-start gap-2 text-small">
            <input
              type="checkbox"
              checked={publish}
              onChange={(event) => setPublish(event.target.checked)}
              className="mt-0.5 size-4 shrink-0 accent-foreground"
            />
            <span>{t("publish")}</span>
          </label>
          <p className="text-caption text-muted">{t("publishHelp")}</p>
        </div>
      )}
      {above ? <p className="text-small text-warning">{t("promotionAbove")}</p> : null}
      {save.error ? <Banner tone="danger">{refusal(save.error)}</Banner> : null}
      <div>
        <Button type="submit" disabled={save.isPending} aria-busy={save.isPending}>
          {save.isPending ? t("saving") : t("save")}
        </Button>
      </div>
    </form>
  );
}

const STATE_TONE: Record<PromotionState, string> = {
  SCHEDULED: "bg-info-soft text-info",
  ACTIVE: "bg-success-soft text-success",
  ENDED: "bg-surface text-muted",
};

/**
 * "Khuyến mãi" of A04 (UC22.2, D15), Admin only: a fixed sale price per window, in Vietnam
 * time; windows may not overlap (`PROMOTION_OVERLAP` marks the other one); an ended one is
 * read-only.
 */
export function PromotionsSection({ product }: { product: AdminProduct }) {
  const t = useTranslations("admin.products.promotions");
  const list = usePromotions(product.id);
  const api = useCatalogAdminApi();
  const cache = useProductCache(product.id);
  const date = useOrderDate();
  const [dialog, setDialog] = useState<{ promotion: Promotion | null } | null>(null);
  const [deleting, setDeleting] = useState<Promotion | null>(null);
  const [clash, setClash] = useState<string | null>(null);
  const [done, setDone] = useState<string | null>(null);
  const remove = useMutation({
    mutationFn: (promotion: Promotion) => api.deletePromotion(promotion.id),
    onSuccess: () => {
      setDeleting(null);
      setDone(t("deleted"));
      cache.refreshPromotions();
    },
  });
  const price = product.price;
  const items = list.data ?? [];
  return (
    <EditorSection id="promotions" title={t("title")} text={t("text")}>
      {done ? <Banner tone="info">{done}</Banner> : null}
      <ListState
        pending={list.isPending}
        error={list.error}
        empty={list.data && items.length === 0 ? t("empty") : null}
        onRetry={() => void list.refetch()}
      />
      {items.length ? (
        <DataTable label={t("table")}>
          <thead>
            <tr>
              <Th className="text-right">{t("columns.salePrice")}</Th>
              <Th>{t("columns.starts")}</Th>
              <Th>{t("columns.ends")}</Th>
              <Th>{t("columns.state")}</Th>
              <Th>
                <span className="sr-only">{t("columns.actions")}</span>
              </Th>
            </tr>
          </thead>
          <tbody>
            {items.map((promotion) => {
              const clashing = promotion.id === clash;
              const amount = formatVnd(promotion.sale_price);
              return (
                <tr
                  key={promotion.id}
                  aria-invalid={clashing || undefined}
                  className={cn(clashing ? "bg-danger-soft" : "hover:bg-surface/60")}
                >
                  <Td className="text-right whitespace-nowrap">
                    <span className="block font-semibold">{amount}</span>
                    {price !== null && promotion.state !== "ENDED" && promotion.sale_price >= price ? (
                      <span className="block text-caption text-warning">{t("notLower")}</span>
                    ) : null}
                  </Td>
                  <Td className="whitespace-nowrap">{date(promotion.starts_at)}</Td>
                  <Td className="whitespace-nowrap">{date(promotion.ends_at)}</Td>
                  <Td>
                    <span className="flex flex-wrap gap-1">
                      <span className={cn("rounded-badge px-2 py-0.5 text-caption font-medium", STATE_TONE[promotion.state])}>
                        {t(`states.${promotion.state}`)}
                      </span>
                      {clashing ? (
                        <span className="rounded-badge bg-danger px-2 py-0.5 text-caption font-medium text-white">
                          {t("overlap")}
                        </span>
                      ) : null}
                    </span>
                  </Td>
                  <Td className="text-right whitespace-nowrap">
                    {promotion.state === "ENDED" ? (
                      <span className="text-caption text-muted">{t("readOnly")}</span>
                    ) : (
                      <span className="inline-flex gap-2">
                        <Button
                          size="sm"
                          variant="outline"
                          aria-label={t("editOf", { price: amount })}
                          onClick={() => {
                            setDone(null);
                            setDialog({ promotion });
                          }}
                        >
                          {t("edit")}
                        </Button>
                        <Button
                          size="sm"
                          variant="ghost"
                          aria-label={t("deleteOf", { price: amount })}
                          onClick={() => {
                            remove.reset();
                            setDone(null);
                            setDeleting(promotion);
                          }}
                        >
                          {t("delete")}
                        </Button>
                      </span>
                    )}
                  </Td>
                </tr>
              );
            })}
          </tbody>
        </DataTable>
      ) : null}
      {price === null ? (
        <p className="text-small text-muted">{t("needPrice")}</p>
      ) : (
        <div>
          <Button
            variant="outline"
            onClick={() => {
              setDone(null);
              setDialog({ promotion: null });
            }}
          >
            {t("add")}
          </Button>
        </div>
      )}
      {dialog && price !== null ? (
        <PromotionDialog
          product={product}
          price={price}
          promotion={dialog.promotion}
          onClose={() => setDialog(null)}
          onClash={setClash}
          onSaved={() => {
            setDialog(null);
            setClash(null);
            setDone(t("saved"));
          }}
        />
      ) : null}
      <ConfirmDialog
        open={deleting !== null}
        onOpenChange={(open) => {
          if (!open) setDeleting(null);
        }}
        title={t("deleteTitle")}
        description={
          deleting
            ? t("deleteText", {
                price: formatVnd(deleting.sale_price),
                from: date(deleting.starts_at),
                to: date(deleting.ends_at),
              })
            : ""
        }
        confirm={t("deleteConfirm")}
        pending={remove.isPending}
        error={remove.error}
        onConfirm={() => deleting && remove.mutate(deleting)}
      />
    </EditorSection>
  );
}

type PromotionField = "sale_price" | "starts_at" | "ends_at";
type PromotionInvalid = Partial<Record<PromotionField, ProductValidationKey>>;

function PromotionDialog({
  product,
  price,
  promotion,
  onClose,
  onClash,
  onSaved,
}: {
  product: AdminProduct;
  price: number;
  /** `null` for a new one. */
  promotion: Promotion | null;
  onClose: () => void;
  /** The promotion core says this one overlaps, to be marked in the table. */
  onClash: (id: string | null) => void;
  onSaved: () => void;
}) {
  const t = useTranslations("admin.products.promotions");
  const a = useTranslations("admin");
  const v = useTranslations("admin.products.validation");
  const errors = useTranslations("errors");
  const api = useCatalogAdminApi();
  const cache = useProductCache(product.id);
  const [values, setValues] = useState({
    sale_price: promotion ? String(promotion.sale_price) : "",
    starts_at: promotion ? utcToVietnamInput(promotion.starts_at) : "",
    ends_at: promotion ? utcToVietnamInput(promotion.ends_at) : "",
  });
  const [own, setOwn] = useState<PromotionInvalid>({});
  const save = useMutation({
    mutationFn: (body: PromotionBody) =>
      promotion ? api.updatePromotion(promotion.id, body) : api.createPromotion(product.id, body),
    onSuccess: () => {
      cache.refreshPromotions();
      onSaved();
    },
    onError: (error) => {
      onClash(error instanceof ApiError && error.code === "PROMOTION_OVERLAP" ? problemText(error, "promotion_id") : null);
    },
  });

  const server: PromotionInvalid = {};
  if (save.error instanceof ApiError && save.error.code === "VALIDATION_ERROR") {
    for (const { field } of save.error.fieldErrors) {
      const name = field.replace(/^body\./, "");
      if (name === "sale_price") server.sale_price = "salePriceNotLower";
      if (name === "starts_at" || name === "ends_at") server.ends_at = "endBeforeStart";
    }
  }
  const invalid = Object.keys(server).length ? server : own;
  const overlap = save.error instanceof ApiError && save.error.code === "PROMOTION_OVERLAP";
  const generic = save.error && !overlap && !Object.keys(server).length ? save.error : null;

  function submit(event: FormEvent) {
    event.preventDefault();
    if (save.isPending) return;
    const checked = check(promotionFormSchema(price), values);
    setOwn((checked.errors ?? {}) as PromotionInvalid);
    if (!checked.data) return;
    save.mutate({
      sale_price: checked.data.sale_price,
      starts_at: vietnamInputToUtc(checked.data.starts_at),
      ends_at: vietnamInputToUtc(checked.data.ends_at),
    });
  }

  const set = (field: PromotionField) => (event: { target: { value: string } }) =>
    setValues((current) => ({ ...current, [field]: event.target.value }));
  return (
    <Modal
      open
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
      title={promotion ? t("editTitle") : t("addTitle")}
      description={t("dialogText", { price: formatVnd(price) })}
    >
      <form noValidate onSubmit={submit} className="flex flex-col gap-4">
        <TextField
          label={t("salePrice")}
          value={values.sale_price}
          inputMode="numeric"
          autoComplete="off"
          onChange={set("sale_price")}
          error={invalid.sale_price ? v(invalid.sale_price) : undefined}
        />
        <TextField
          label={t("starts")}
          type="datetime-local"
          value={values.starts_at}
          onChange={set("starts_at")}
          error={invalid.starts_at ? v(invalid.starts_at) : undefined}
        />
        <TextField
          label={t("ends")}
          type="datetime-local"
          value={values.ends_at}
          onChange={set("ends_at")}
          error={invalid.ends_at ? v(invalid.ends_at) : undefined}
        />
        {overlap ? (
          <Banner tone="danger">
            {errorMessage(errors, save.error)} {t("overlapText")}
          </Banner>
        ) : null}
        {generic ? <Banner tone="danger">{errorMessage(errors, generic)}</Banner> : null}
        <div className="flex flex-wrap justify-end gap-3">
          <ModalClose asChild>
            <Button variant="outline">{a("close")}</Button>
          </ModalClose>
          <Button type="submit" disabled={save.isPending} aria-busy={save.isPending}>
            {save.isPending ? t("saving") : t("save")}
          </Button>
        </div>
      </form>
    </Modal>
  );
}
