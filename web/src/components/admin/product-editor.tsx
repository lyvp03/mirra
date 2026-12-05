"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useTranslations } from "next-intl";
import { useState, type FormEvent, type ReactNode } from "react";

import { Badge } from "@/components/ui/badge";
import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { TextField } from "@/components/ui/text-field";
import {
  PRODUCTS_KEY,
  useAdminCategories,
  useAdminProduct,
  useCatalogAdminApi,
  useProductCache,
  useSizeCharts,
} from "@/lib/admin/catalog";
import {
  DESCRIPTION_MAX,
  MATERIAL_MAX,
  NAME_MAX,
  productInfoSchema,
  rememberDraftColours,
  SLUG_MAX,
  slugLocked,
  type ProductInfo,
  type ProductValidationKey,
} from "@/lib/admin/catalog-forms";
import type { AdminProduct, ProductBody, ProductDraft, ProductPatch } from "@/lib/admin/catalog-schemas";
import { ApiError, errorMessage } from "@/lib/api";
import { check } from "@/lib/auth/forms";
import { useSession } from "@/lib/auth/context";

import { ConfirmDialog, EditorSection, SelectField, TextAreaField } from "./fields";
import { DraftPanel, reusable, type DraftPhoto } from "./product-draft";
import { ImagesSection } from "./product-images";
import { ReviewsSection } from "./product-reviews";
import { PricingSection, PromotionsSection, TryOnSection } from "./product-pricing";
import { productHref } from "./products-table";
import { ListState, PageHeader } from "./table";
import { VariantsSection } from "./product-variants";

type Field = keyof ProductInfo;
type Values = Record<Field, string>;
type Invalid = Partial<Record<Field, ProductValidationKey>>;

const EMPTY: Values = { name: "", name_vi: "", slug: "", category: "", size_chart_id: "", material: "", description: "" };

const valuesOf = (product: AdminProduct): Values => ({
  name: product.name,
  name_vi: product.name_vi ?? "",
  slug: product.slug,
  category: product.category.slug,
  size_chart_id: product.size_chart?.id ?? "",
  material: product.material ?? "",
  description: product.description,
});

/** core's field names and our text for each (its own is for developers). */
const SERVER_TEXTS: Record<Field, ProductValidationKey> = {
  name: "nameRequired",
  name_vi: "nameViTooLong",
  slug: "slugInvalid",
  category: "categoryRequired",
  size_chart_id: "categoryRequired",
  material: "materialTooLong",
  description: "descriptionRequired",
};

/** Our text for what core refused, by field. */
function refused(error: unknown): Invalid {
  if (!(error instanceof ApiError)) return {};
  if (error.code === "SLUG_TAKEN") return { slug: "slugTaken" };
  if (error.code !== "VALIDATION_ERROR") return {};
  const fields: Invalid = {};
  for (const { field } of error.fieldErrors) {
    const name = field.replace(/^body\./, "") as Field;
    if (Object.hasOwn(SERVER_TEXTS, name)) fields[name] = SERVER_TEXTS[name];
  }
  return fields;
}

/** `/admin/products/new`: the AI draft, then the details; the rest follows once it exists. */
export function NewProductScreen() {
  const t = useTranslations("admin.products");
  const router = useRouter();
  const client = useQueryClient();
  const api = useCatalogAdminApi();
  const categories = useAdminCategories();
  const [values, setValues] = useState<Values>(EMPTY);
  const [ai, setAi] = useState<ReadonlySet<Field>>(new Set());
  const [draft, setDraft] = useState<{ answer: ProductDraft; photos: DraftPhoto[] } | null>(null);
  const [reuse, setReuse] = useState(false);
  const [own, setOwn] = useState<Invalid>({});
  const create = useMutation({
    mutationFn: async (body: ProductBody) => {
      const product = await api.createProduct(body);
      let failed = 0;
      // D13: the draft photos become product photos only when asked, one by one, for every colour.
      for (const photo of reuse && draft ? draft.photos.filter(reusable) : []) {
        try {
          await api.uploadImage(product.id, { file: photo.file, kind: "MODEL", color: null });
        } catch (error) {
          if (!(error instanceof ApiError)) throw error;
          failed += 1; // the product exists: the count is shown on its page
        }
      }
      return { product, failed };
    },
    onSuccess: ({ product, failed }) => {
      if (draft) rememberDraftColours(product.id, draft.answer.colors);
      void client.invalidateQueries({ queryKey: PRODUCTS_KEY });
      router.push(`${productHref(product.id)}?created=1${failed ? `&photos_failed=${failed}` : ""}`);
    },
  });

  function fill(answer: ProductDraft, photos: DraftPhoto[]) {
    const category = categories.data?.some((item) => item.slug === answer.suggested_category?.slug)
      ? answer.suggested_category!.slug
      : undefined;
    const filled: Partial<Values> = {
      name: answer.name,
      description: answer.description,
      ...(answer.name_vi ? { name_vi: answer.name_vi } : {}),
      ...(answer.material ? { material: answer.material } : {}),
      ...(category ? { category } : {}),
    };
    setValues((current) => ({ ...current, ...filled }));
    setAi(new Set(Object.keys(filled) as Field[]));
    setDraft({ answer, photos });
    setReuse(false);
    setOwn({});
  }

  function submit(checked: ProductInfo) {
    create.mutate({
      name: checked.name,
      ...(checked.name_vi ? { name_vi: checked.name_vi } : {}),
      ...(checked.slug ? { slug: checked.slug } : {}),
      category: checked.category,
      ...(checked.size_chart_id ? { size_chart_id: checked.size_chart_id } : {}),
      description: checked.description,
      ...(checked.material ? { material: checked.material } : {}),
      ai_generated: ai.size > 0,
    });
  }

  const skipped = draft ? draft.photos.filter((photo) => !reusable(photo)).length : 0;
  return (
    <div className="flex max-w-240 flex-col gap-6">
      <Link href="/admin/products" className="text-small underline underline-offset-4">
        {t("editor.back")}
      </Link>
      <PageHeader title={t("editor.newTitle")} subtitle={t("editor.saveFirst")} />
      <DraftPanel onDraft={fill} />
      {draft ? (
        <Banner tone="info">
          <span className="block">{t("draft.done")}</span>
          {draft.answer.colors.length ? (
            <span className="block">{t("draft.colours", { colors: draft.answer.colors.join(", ") })}</span>
          ) : null}
          {draft.answer.suggested_category ? (
            <span className="block">{t("draft.category", { category: draft.answer.suggested_category.name })}</span>
          ) : null}
        </Banner>
      ) : null}
      <InfoForm
        values={values}
        onChange={(field, value) => {
          setValues((current) => ({ ...current, [field]: value }));
          setAi((current) => (current.has(field) ? new Set([...current].filter((f) => f !== field)) : current));
        }}
        ai={ai}
        own={own}
        setOwn={setOwn}
        error={create.error}
        pending={create.isPending}
        submitLabel={create.isPending ? t("info.creating") : t("info.create")}
        locked={false}
        onSubmit={submit}
        beforeSubmit={
          draft?.photos.length ? (
          <div className="flex flex-col gap-1">
            <label className="flex cursor-pointer items-start gap-2 text-small">
              <input
                type="checkbox"
                checked={reuse}
                onChange={(event) => setReuse(event.target.checked)}
                className="mt-0.5 size-4 shrink-0 accent-foreground"
              />
              <span>{t("draft.reuse")}</span>
            </label>
            <p className="text-caption text-muted">{t("draft.reuseHelp")}</p>
            {reuse && skipped ? <p className="text-caption text-warning">{t("draft.reuseSkipped", { count: skipped })}</p> : null}
          </div>
          ) : null
        }
      />
    </div>
  );
}

/** `/admin/products/{id}`: every section of A04 on one product. */
export function ProductEditorScreen({
  id,
  created = false,
  photosFailed = 0,
}: {
  id: string;
  /** Just created from `/admin/products/new`. */
  created?: boolean;
  /** Draft photos that could not be uploaded after the creation. */
  photosFailed?: number;
}) {
  const t = useTranslations("admin.products");
  const product = useAdminProduct(id);
  const { user } = useSession();
  const admin = user?.role === "ADMIN";
  const data = product.data;
  const sections = [
    ["info", t("info.title")],
    ["variants", t("variants.title")],
    ["images", t("images.title")],
    ["try-on", t("tryOn.title")],
    ["pricing", t("pricing.title")],
    ...(admin ? [["promotions", t("promotions.title")]] : []),
    ["reviews", t("reviews")],
  ];
  return (
    <div className="flex max-w-240 flex-col gap-6">
      <Link href="/admin/products" className="text-small underline underline-offset-4">
        {t("editor.back")}
      </Link>
      {!data ? (
        <ListState pending={product.isPending} error={product.error} empty={null} onRetry={() => void product.refetch()} />
      ) : (
        <>
          <PageHeader title={data.name} subtitle={data.name_vi ?? undefined}>
            <span className="flex items-center gap-2 text-small">
              {data.ai_generated ? <Badge tone="ai">{t("aiGenerated")}</Badge> : null}
              <span className={data.status === "PUBLISHED" ? "text-success" : "text-muted"}>
                {t(`status.${data.status}`)}
              </span>
            </span>
          </PageHeader>
          {created ? <Banner tone="info">{t("info.created")}</Banner> : null}
          {photosFailed ? <Banner tone="danger">{t("draft.reuseFailed", { count: photosFailed })}</Banner> : null}
          <nav aria-label={t("editor.sections")}>
            <ul className="flex flex-wrap gap-4 text-small">
              {sections.map(([anchor, label]) => (
                <li key={anchor}>
                  <a href={`#${anchor}`} className="underline underline-offset-4">
                    {label}
                  </a>
                </li>
              ))}
            </ul>
          </nav>
          <EditInfo product={data} />
          <VariantsSection product={data} />
          <ImagesSection product={data} />
          <TryOnSection product={data} />
          <PricingSection product={data} admin={admin} />
          {admin ? <PromotionsSection product={data} /> : null}
          <ReviewsSection product={data} />
        </>
      )}
    </div>
  );
}

function EditInfo({ product }: { product: AdminProduct }) {
  const t = useTranslations("admin.products.info");
  const router = useRouter();
  const api = useCatalogAdminApi();
  const cache = useProductCache(product.id);
  const [values, setValues] = useState<Values>(() => valuesOf(product));
  // New details from core reset the form to them; another section's write (a variant, a photo)
  // leaves what is being typed here alone.
  const saved = JSON.stringify(valuesOf(product));
  const [seen, setSeen] = useState(saved);
  if (seen !== saved) {
    setSeen(saved);
    setValues(valuesOf(product));
  }
  const [own, setOwn] = useState<Invalid>({});
  const [done, setDone] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const save = useMutation({
    mutationFn: (body: ProductPatch) => api.updateProduct(product.id, body),
    onSuccess: (next) => {
      setDone(true);
      cache.put(next);
    },
  });
  const remove = useMutation({
    mutationFn: () => api.deleteProduct(product.id),
    onSuccess: () => {
      cache.refresh();
      router.push("/admin/products");
    },
  });

  function submit(checked: ProductInfo) {
    const before = valuesOf(product);
    const body: ProductPatch = {};
    if (checked.name !== before.name) body.name = checked.name;
    if (checked.name_vi !== before.name_vi) body.name_vi = checked.name_vi || null;
    if (checked.slug && checked.slug !== before.slug && !slugLocked(product)) body.slug = checked.slug;
    if (checked.category !== before.category) body.category = checked.category;
    if (checked.size_chart_id !== before.size_chart_id) body.size_chart_id = checked.size_chart_id || null;
    if (checked.material !== before.material) body.material = checked.material || null;
    if (checked.description !== before.description) body.description = checked.description;
    setDone(false);
    if (Object.keys(body).length) save.mutate(body);
    else setDone(true);
  }

  return (
    <>
      <InfoForm
        values={values}
        onChange={(field, value) => {
          setDone(false);
          setValues((current) => ({ ...current, [field]: value }));
        }}
        ai={new Set()}
        own={own}
        setOwn={setOwn}
        error={save.error}
        pending={save.isPending}
        submitLabel={save.isPending ? t("saving") : t("save")}
        locked={slugLocked(product)}
        onSubmit={submit}
        done={done ? t("saved") : undefined}
      >
        <div className="flex flex-col gap-1 border-t border-border pt-4">
          <div>
            <Button
              variant="outline"
              disabled={!product.can_delete}
              aria-describedby={product.can_delete ? undefined : "delete-product-note"}
              onClick={() => {
                remove.reset();
                setDeleting(true);
              }}
            >
              {t("delete")}
            </Button>
          </div>
          {product.can_delete ? null : (
            <p id="delete-product-note" className="text-caption text-muted">
              {t("cannotDelete")}
            </p>
          )}
        </div>
      </InfoForm>
      <ConfirmDialog
        open={deleting}
        onOpenChange={setDeleting}
        title={t("deleteTitle")}
        description={t("deleteText", { name: product.name })}
        confirm={remove.isPending ? t("deleting") : t("deleteConfirm")}
        pending={remove.isPending}
        error={remove.error}
        onConfirm={() => remove.mutate()}
      />
    </>
  );
}

/** "Thông tin": the fields of `POST /admin/products`, checked as core checks them. */
function InfoForm({
  values,
  onChange,
  ai,
  own,
  setOwn,
  error,
  pending,
  submitLabel,
  locked,
  onSubmit,
  done,
  beforeSubmit,
  children,
}: {
  values: Values;
  onChange: (field: Field, value: string) => void;
  /** The fields the AI draft filled and nobody has touched since. */
  ai: ReadonlySet<Field>;
  own: Invalid;
  setOwn: (invalid: Invalid) => void;
  error: unknown;
  pending: boolean;
  submitLabel: string;
  /** The slug of a published product (D8). */
  locked: boolean;
  onSubmit: (checked: ProductInfo) => void;
  done?: string;
  /** Shown above the button, such as the reuse of the draft photos. */
  beforeSubmit?: ReactNode;
  children?: ReactNode;
}) {
  const t = useTranslations("admin.products.info");
  const v = useTranslations("admin.products.validation");
  const errors = useTranslations("errors");
  const categories = useAdminCategories();
  const charts = useSizeCharts();
  const server = refused(error);
  const invalid = Object.keys(server).length ? server : own;
  const generic = error && !Object.keys(server).length ? error : null;
  const message = (field: Field) => (invalid[field] ? v(invalid[field]) : undefined);
  const mark = (field: Field) =>
    ai.has(field) ? <span className="text-caption font-medium text-ai-dark">{t("aiMark")}</span> : undefined;

  function submit(event: FormEvent) {
    event.preventDefault();
    if (pending) return;
    const checked = check(productInfoSchema, values);
    setOwn((checked.errors ?? {}) as Invalid);
    if (checked.data) onSubmit(checked.data);
  }

  const field = (name: Field) => ({
    value: values[name],
    onChange: (event: { target: { value: string } }) => onChange(name, event.target.value),
    error: message(name),
    aside: mark(name),
  });
  return (
    <EditorSection id="info" title={t("title")}>
      <form noValidate onSubmit={submit} className="flex flex-col gap-4">
        <div className="grid grid-cols-2 gap-4">
          <TextField label={t("name")} maxLength={NAME_MAX} autoComplete="off" help={t("nameHelp")} {...field("name")} />
          <TextField
            label={t("nameVi")}
            maxLength={NAME_MAX}
            autoComplete="off"
            help={t("nameViHelp")}
            {...field("name_vi")}
          />
          <TextField
            label={t("slug")}
            maxLength={SLUG_MAX}
            autoComplete="off"
            readOnly={locked}
            help={locked ? t("slugLocked") : t("slugHelp")}
            {...field("slug")}
          />
          <SelectField label={t("category")} {...field("category")}>
            <option value="">{t("chooseCategory")}</option>
            {categories.data?.map((category) => (
              <option key={category.slug} value={category.slug}>
                {category.name}
              </option>
            ))}
          </SelectField>
          <SelectField label={t("sizeChart")} {...field("size_chart_id")}>
            <option value="">{t("noSizeChart")}</option>
            {charts.data?.map((chart) => (
              <option key={chart.id} value={chart.id}>
                {chart.name}
              </option>
            ))}
          </SelectField>
          <TextField label={t("material")} maxLength={MATERIAL_MAX} autoComplete="off" {...field("material")} />
        </div>
        <TextAreaField label={t("description")} rows={6} maxLength={DESCRIPTION_MAX} {...field("description")} />
        {beforeSubmit}
        {generic ? <Banner tone="danger">{errorMessage(errors, generic)}</Banner> : null}
        {done ? <Banner tone="info">{done}</Banner> : null}
        <div>
          <Button type="submit" disabled={pending} aria-busy={pending}>
            {submitLabel}
          </Button>
        </div>
        {children}
      </form>
    </EditorSection>
  );
}
