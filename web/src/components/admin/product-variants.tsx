"use client";

import { useMutation } from "@tanstack/react-query";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { useId, useState, type FormEvent } from "react";

import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { Modal, ModalClose } from "@/components/ui/modal";
import { TextField } from "@/components/ui/text-field";
import { useCatalogAdminApi, useProductCache } from "@/lib/admin/catalog";
import {
  COLOR_MAX,
  COMMON_SIZES,
  defaultWeight,
  SIZE_MAX,
  suggestedColours,
  variantEditSchema,
  variantSchema,
  type ProductValidationKey,
} from "@/lib/admin/catalog-forms";
import type { AdminProduct, AdminVariant, VariantBody, VariantPatch } from "@/lib/admin/catalog-schemas";
import { ApiError, errorMessage } from "@/lib/api";
import { check } from "@/lib/auth/forms";
import { compareSizes, sameColor } from "@/lib/catalog/format";

import { ConfirmDialog, EditorSection } from "./fields";
import { inventoryHref } from "./inventory";
import { ledgerHref } from "./ledger";
import { DataTable, Td, Th } from "./table";

type Field = "color" | "color_hex" | "sizes" | "sku" | "weight_gram" | "stock" | "size";
type Invalid = Partial<Record<Field, ProductValidationKey>>;

/** Our text for what core refused (`SKU_TAKEN`, `VALIDATION_ERROR` by field; D6, D7). */
function refused(error: unknown): Invalid {
  if (!(error instanceof ApiError)) return {};
  if (error.code === "SKU_TAKEN") return { sku: "skuTaken" };
  if (error.code !== "VALIDATION_ERROR") return {};
  const texts: Record<string, ProductValidationKey> = {
    color: "colorRequired",
    color_hex: "hexInvalid",
    size: "sizeTaken",
    sku: "skuInvalid",
    weight_gram: "weightInvalid",
    stock: "stockInvalid",
  };
  const fields: Invalid = {};
  for (const { field } of error.fieldErrors) {
    const name = field.replace(/^body\./, "");
    if (Object.hasOwn(texts, name)) fields[name as Field] = texts[name];
  }
  return fields;
}

const hexOf = (product: AdminProduct, color: string) =>
  product.colours.find((colour) => sameColor(colour.color, color))?.color_hex ?? null;

/**
 * "Biến thể" of A04 (UC17.3): the variants by colour and size, stock read-only (it changes on
 * A05 and is written to A06), and a helper adding one colour in several sizes.
 */
export function VariantsSection({ product }: { product: AdminProduct }) {
  const t = useTranslations("admin.products.variants");
  const order = product.colours.map((colour) => colour.color);
  const variants = [...product.variants].sort(
    (a, b) => order.indexOf(a.color) - order.indexOf(b.color) || compareSizes(a.size, b.size),
  );
  const [done, setDone] = useState<string | null>(null);
  return (
    <EditorSection id="variants" title={t("title")} text={t("stockHelp")}>
      {done ? <Banner tone="info">{done}</Banner> : null}
      {variants.length ? (
        <DataTable label={t("table")}>
          <thead>
            <tr>
              <Th>{t("columns.sku")}</Th>
              <Th>{t("columns.color")}</Th>
              <Th>{t("columns.size")}</Th>
              <Th className="text-right">{t("columns.weight")}</Th>
              <Th className="text-right">{t("columns.stock")}</Th>
              <Th>
                <span className="sr-only">{t("columns.actions")}</span>
              </Th>
            </tr>
          </thead>
          <tbody>
            {variants.map((variant) => (
              <VariantLine key={variant.id} product={product} variant={variant} onDone={setDone} />
            ))}
          </tbody>
        </DataTable>
      ) : (
        <p className="text-small text-muted">{t("empty")}</p>
      )}
      <AddVariants product={product} onDone={setDone} />
    </EditorSection>
  );
}

function Swatch({ hex }: { hex: string | null }) {
  return (
    <span
      aria-hidden
      className="inline-block size-4 shrink-0 border border-border"
      style={{ backgroundColor: hex ?? "transparent" }}
    />
  );
}

function VariantLine({
  product,
  variant,
  onDone,
}: {
  product: AdminProduct;
  variant: AdminVariant;
  onDone: (message: string) => void;
}) {
  const t = useTranslations("admin.products.variants");
  const api = useCatalogAdminApi();
  const cache = useProductCache(product.id);
  const noteId = useId();
  const [editing, setEditing] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const remove = useMutation({
    mutationFn: () => api.deleteVariant(variant.id),
    onSuccess: () => {
      setDeleting(false);
      onDone(t("deleted", { sku: variant.sku }));
      cache.refresh();
    },
  });
  return (
    <tr className="hover:bg-surface/60">
      <Td className="font-medium whitespace-nowrap">{variant.sku}</Td>
      <Td>
        <span className="flex items-center gap-2">
          <Swatch hex={variant.color_hex} />
          {variant.color}
        </span>
      </Td>
      <Td>{variant.size}</Td>
      <Td className="text-right whitespace-nowrap">{t("grams", { weight: variant.weight_gram })}</Td>
      <Td className="text-right whitespace-nowrap">
        <span className="block font-semibold">{variant.stock}</span>
        <span className="flex justify-end gap-2 text-caption">
          <Link
            href={inventoryHref({ q: variant.sku })}
            aria-label={t("inventoryOf", { sku: variant.sku })}
            className="inline-block py-1.5 underline underline-offset-4"
          >
            {t("inventory")}
          </Link>
          <Link
            href={ledgerHref({ variantId: variant.id })}
            aria-label={t("ledgerOf", { sku: variant.sku })}
            className="inline-block py-1.5 underline underline-offset-4"
          >
            {t("ledger")}
          </Link>
        </span>
      </Td>
      <Td className="text-right whitespace-nowrap">
        <span className="inline-flex items-center gap-2">
          <Button size="sm" variant="outline" aria-label={t("editOf", { sku: variant.sku })} onClick={() => setEditing(true)}>
            {t("edit")}
          </Button>
          <Button
            size="sm"
            variant="ghost"
            aria-label={t("deleteOf", { sku: variant.sku })}
            disabled={variant.has_history}
            aria-describedby={variant.has_history ? noteId : undefined}
            onClick={() => {
              remove.reset();
              setDeleting(true);
            }}
          >
            {t("delete")}
          </Button>
          {variant.has_history ? (
            <span id={noteId} className="sr-only">
              {t("hasHistory")}
            </span>
          ) : null}
        </span>
        <EditVariantDialog
          open={editing}
          onOpenChange={setEditing}
          product={product}
          variant={variant}
          onDone={onDone}
        />
        <ConfirmDialog
          open={deleting}
          onOpenChange={setDeleting}
          title={t("deleteTitle", { sku: variant.sku })}
          description={t("deleteText")}
          confirm={t("deleteConfirm")}
          pending={remove.isPending}
          error={remove.error}
          onConfirm={() => remove.mutate()}
        />
      </Td>
    </tr>
  );
}

const editValues = (variant: AdminVariant) => ({
  color: variant.color,
  size: variant.size,
  color_hex: variant.color_hex ?? "#000000",
  sku: variant.sku,
  weight_gram: String(variant.weight_gram),
});

/** `PATCH /admin/variants/{id}`: what changed only; colour and size only without history. */
function EditVariantDialog({
  open,
  onOpenChange,
  product,
  variant,
  onDone,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  product: AdminProduct;
  variant: AdminVariant;
  onDone: (message: string) => void;
}) {
  const t = useTranslations("admin.products.variants");
  const a = useTranslations("admin");
  const v = useTranslations("admin.products.validation");
  const errors = useTranslations("errors");
  const api = useCatalogAdminApi();
  const cache = useProductCache(product.id);
  const [values, setValues] = useState(() => editValues(variant));
  const [own, setOwn] = useState<Invalid>({});
  const save = useMutation({
    mutationFn: (body: VariantPatch) => api.updateVariant(variant.id, body),
    onSuccess: (next) => {
      onOpenChange(false);
      onDone(t("saved", { sku: next.sku }));
      cache.refresh();
    },
  });
  const server = refused(save.error);
  const invalid = Object.keys(server).length ? server : own;
  const generic = save.error && !Object.keys(server).length ? save.error : null;

  function submit(event: FormEvent) {
    event.preventDefault();
    if (save.isPending) return;
    const checked = check(variantEditSchema, values);
    setOwn((checked.errors ?? {}) as Invalid);
    if (!checked.data) return;
    const before = editValues(variant);
    const body: VariantPatch = {};
    if (!variant.has_history && checked.data.color !== before.color) body.color = checked.data.color;
    if (!variant.has_history && checked.data.size !== before.size) body.size = checked.data.size;
    if (checked.data.color_hex.toLowerCase() !== before.color_hex.toLowerCase()) body.color_hex = checked.data.color_hex;
    if (checked.data.sku !== before.sku) body.sku = checked.data.sku;
    if (checked.data.weight_gram !== variant.weight_gram) body.weight_gram = checked.data.weight_gram;
    if (Object.keys(body).length) save.mutate(body);
    else onOpenChange(false);
  }

  const set = (field: keyof typeof values) => (event: { target: { value: string } }) =>
    setValues((current) => ({ ...current, [field]: event.target.value }));
  return (
    <Modal
      open={open}
      onOpenChange={(next) => {
        onOpenChange(next);
        if (next) return;
        setValues(editValues(variant));
        setOwn({});
        save.reset();
      }}
      title={t("editTitle", { sku: variant.sku })}
      description={variant.has_history ? t("historyLocked") : undefined}
    >
      <form noValidate onSubmit={submit} className="flex flex-col gap-4 text-left">
        <div className="grid grid-cols-2 gap-4">
          <TextField
            label={t("color")}
            value={values.color}
            maxLength={COLOR_MAX}
            readOnly={variant.has_history}
            onChange={set("color")}
            error={invalid.color ? v(invalid.color) : undefined}
          />
          <TextField
            label={t("columns.size")}
            value={values.size}
            maxLength={SIZE_MAX}
            readOnly={variant.has_history}
            onChange={set("size")}
            error={invalid.size ? v(invalid.size) : undefined}
          />
        </div>
        <TextField
          label={t("hex")}
          type="color"
          value={values.color_hex}
          onChange={set("color_hex")}
          help={t("hexAll", { color: variant.color })}
          error={invalid.color_hex ? v(invalid.color_hex) : undefined}
          className="w-24 px-1"
        />
        <TextField
          label={t("columns.sku")}
          value={values.sku}
          autoComplete="off"
          onChange={set("sku")}
          error={invalid.sku ? v(invalid.sku) : undefined}
        />
        <TextField
          label={t("weight")}
          value={values.weight_gram}
          inputMode="numeric"
          onChange={set("weight_gram")}
          error={invalid.weight_gram ? v(invalid.weight_gram) : undefined}
        />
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

/**
 * One colour in several sizes: a `POST .../variants` per size not there yet, one after another;
 * the SKU is generated when left empty (D7), the weight starts at the category's default (D10).
 */
function AddVariants({ product, onDone }: { product: AdminProduct; onDone: (message: string) => void }) {
  const t = useTranslations("admin.products.variants");
  const v = useTranslations("admin.products.validation");
  const errors = useTranslations("errors");
  const api = useCatalogAdminApi();
  const cache = useProductCache(product.id);
  const id = useId();
  const weight = defaultWeight(product.category.slug);
  const [color, setColor] = useState("");
  const [hex, setHex] = useState("#000000");
  const [sizes, setSizes] = useState<string[]>([]);
  const [custom, setCustom] = useState<string[]>([]);
  const [other, setOther] = useState("");
  const [sku, setSku] = useState("");
  const [grams, setGrams] = useState(weight ? String(weight) : "");
  const [stock, setStock] = useState("0");
  const [own, setOwn] = useState<Invalid>({});
  const [failedAt, setFailedAt] = useState<string | null>(null);
  const existingHex = color.trim() ? hexOf(product, color.trim()) : null;
  const known = product.colours.some((colour) => sameColor(colour.color, color.trim()));
  const suggestions = suggestedColours(product.id).filter(
    (name) => !product.colours.some((colour) => sameColor(colour.color, name)),
  );

  const add = useMutation({
    mutationFn: async (bodies: VariantBody[]) => {
      for (const body of bodies) {
        setFailedAt(body.size);
        await api.addVariant(product.id, body);
      }
      setFailedAt(null);
      return bodies.length;
    },
    onSettled: () => cache.refresh(),
    onSuccess: (count, bodies) => {
      const skipped = sizes.filter((size) => !bodies.some((body) => body.size === size));
      onDone([t("added", { count }), skipped.length ? t("skipped", { sizes: skipped.join(", ") }) : ""].join(" ").trim());
      setColor("");
      setSizes([]);
      setCustom([]);
      setSku("");
      setStock("0");
    },
  });
  const server = refused(add.error);
  const invalid = Object.keys(server).length ? server : own;
  const generic = add.error && !Object.keys(server).length ? add.error : null;

  const taken = (size: string) =>
    product.variants.some((variant) => sameColor(variant.color, color.trim()) && variant.size.toUpperCase() === size.toUpperCase());
  const fresh = sizes.filter((size) => !taken(size));

  function toggle(size: string, on: boolean) {
    setSizes((current) => (on ? [...current, size] : current.filter((other) => other !== size)));
  }

  function addOther() {
    const size = other.trim().toUpperCase();
    if (!size || size.length > SIZE_MAX) return;
    if (![...COMMON_SIZES, ...custom].includes(size)) setCustom((current) => [...current, size]);
    if (!sizes.includes(size)) setSizes((current) => [...current, size]);
    setOther("");
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    if (add.isPending) return;
    const checked = check(variantSchema(), { color, color_hex: hex, sizes, sku, weight_gram: grams, stock });
    setOwn((checked.errors ?? {}) as Invalid);
    if (!checked.data) return;
    const data = checked.data;
    const bodies = data.sizes
      .filter((size) => !taken(size))
      .map(
        (size): VariantBody => ({
          color: data.color,
          // An existing colour keeps its code; a new one is changed on its variants.
          ...(known ? {} : { color_hex: data.color_hex }),
          size,
          ...(data.sku ? { sku: data.sku } : {}),
          ...(data.weight_gram ? { weight_gram: Number(data.weight_gram) } : {}),
          stock: data.stock,
        }),
      );
    if (!bodies.length) {
      setOwn({ sizes: "sizeTaken" });
      return;
    }
    add.mutate(bodies);
  }

  return (
    <form noValidate onSubmit={submit} aria-labelledby={`${id}-title`} className="flex flex-col gap-4 border-t border-border pt-4">
      <h3 id={`${id}-title`} className="text-small font-semibold">
        {t("helper")}
      </h3>
      {suggestions.length ? (
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-caption text-muted">{t("suggestions")}</span>
          {suggestions.map((name) => (
            <button
              key={name}
              type="button"
              aria-label={t("useSuggestion", { color: name })}
              onClick={() => setColor(name)}
              className="inline-flex min-h-8 items-center rounded-badge bg-ai-light px-3 text-small text-ai-dark"
            >
              {name}
            </button>
          ))}
        </div>
      ) : null}
      <div className="grid grid-cols-[1fr_auto] gap-4">
        <TextField
          label={t("color")}
          value={color}
          maxLength={COLOR_MAX}
          autoComplete="off"
          list={`${id}-colours`}
          onChange={(event) => setColor(event.target.value)}
          error={invalid.color ? v(invalid.color) : undefined}
          help={existingHex ? t("existingColour", { hex: existingHex }) : undefined}
        />
        <datalist id={`${id}-colours`}>
          {product.colours.map((colour) => (
            <option key={colour.color} value={colour.color} />
          ))}
        </datalist>
        <TextField
          label={t("hex")}
          type="color"
          value={existingHex ?? hex}
          disabled={known}
          onChange={(event) => setHex(event.target.value)}
          error={invalid.color_hex ? v(invalid.color_hex) : undefined}
          className="w-24 px-1"
        />
      </div>
      <fieldset
        className="flex flex-col gap-2"
        aria-invalid={invalid.sizes ? true : undefined}
        aria-describedby={invalid.sizes ? `${id}-sizes-error` : undefined}
      >
        <legend className="mb-2 text-small font-medium">{t("sizes")}</legend>
        <div className="flex flex-wrap gap-2">
          {[...COMMON_SIZES, ...custom].map((size) => (
            <label key={size} className="relative cursor-pointer">
              <input
                type="checkbox"
                checked={sizes.includes(size)}
                disabled={Boolean(color.trim()) && taken(size)}
                onChange={(event) => toggle(size, event.target.checked)}
                className="peer absolute inset-0 size-full cursor-pointer opacity-0 disabled:cursor-not-allowed"
              />
              <span className="inline-flex min-h-9 min-w-11 items-center justify-center border border-border px-3 text-small peer-checked:border-foreground peer-checked:bg-foreground peer-checked:text-white peer-disabled:opacity-40 peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-wine">
                {size}
              </span>
            </label>
          ))}
        </div>
        <div className="flex items-end gap-2">
          <div className="flex flex-col gap-1">
            <label htmlFor={`${id}-other`} className="text-caption font-medium">
              {t("otherSize")}
            </label>
            <input
              id={`${id}-other`}
              value={other}
              maxLength={SIZE_MAX}
              onChange={(event) => setOther(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === "Enter") {
                  event.preventDefault();
                  addOther();
                }
              }}
              className="h-9 w-28 border border-border bg-background px-2 text-small hover:border-muted"
            />
          </div>
          <Button size="sm" variant="outline" onClick={addOther}>
            {t("addSize")}
          </Button>
        </div>
        {invalid.sizes ? (
          <p id={`${id}-sizes-error`} className="text-caption text-danger">
            {v(invalid.sizes)}
          </p>
        ) : null}
      </fieldset>
      <div className="grid grid-cols-3 gap-4">
        <TextField
          label={t("sku")}
          value={sku}
          autoComplete="off"
          onChange={(event) => setSku(event.target.value)}
          help={t("skuHelp")}
          error={invalid.sku ? v(invalid.sku) : undefined}
        />
        <TextField
          label={t("weight")}
          value={grams}
          inputMode="numeric"
          onChange={(event) => setGrams(event.target.value)}
          help={weight ? t("weightHelp", { weight }) : t("weightCoreHelp")}
          error={invalid.weight_gram ? v(invalid.weight_gram) : undefined}
        />
        <TextField
          label={t("stock")}
          value={stock}
          inputMode="numeric"
          onChange={(event) => setStock(event.target.value)}
          help={t("stockHelpInitial")}
          error={invalid.stock ? v(invalid.stock) : undefined}
        />
      </div>
      {generic ? (
        <Banner tone="danger">
          {failedAt ? `${t("failedAt", { size: failedAt })} ` : ""}
          {errorMessage(errors, generic)}
        </Banner>
      ) : null}
      <div>
        <Button type="submit" disabled={add.isPending} aria-busy={add.isPending}>
          {add.isPending ? t("submitting") : t("submit", { count: Math.max(fresh.length, 1) })}
        </Button>
      </div>
    </form>
  );
}
