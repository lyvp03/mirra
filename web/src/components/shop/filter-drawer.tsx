"use client";

import { useTranslations } from "next-intl";
import { Slider } from "radix-ui";
import { useId, type FormEvent, type ReactNode } from "react";

import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Drawer } from "@/components/ui/drawer";
import { SORTS, type CatalogFilters } from "@/lib/catalog/filters";
import { formatVnd } from "@/lib/catalog/format";
import { FILTER_COLORS, FILTER_SIZES, findFilterColor } from "@/lib/catalog/options";
import type { Category } from "@/lib/catalog/schemas";

import { SORT_KEYS, type FilterSection } from "./filter-toolbar";
import { SizePicker } from "./size-picker";

const PRICE_STEP = 50_000;
/** Where the price slider ends; its ends mean "no limit". */
const PRICE_END = 2_000_000;

const FOCUS: Record<FilterSection, string> = {
  color: '[data-section="color"] input:checked',
  size: '[data-section="size"] input:checked',
  price: '[data-section="price"] [role="slider"]',
};

function Group({ legend, children }: { legend: string; children: ReactNode }) {
  return (
    <fieldset>
      <legend className="mb-3 text-small font-medium">{legend}</legend>
      <div className="flex flex-col gap-3">{children}</div>
    </fieldset>
  );
}

function Radio({
  name,
  checked,
  onChange,
  children,
}: {
  name: string;
  checked: boolean;
  onChange: () => void;
  children: ReactNode;
}) {
  return (
    <label className="flex cursor-pointer items-center gap-2 text-small">
      <input
        type="radio"
        name={name}
        checked={checked}
        onChange={onChange}
        className="size-4 shrink-0 accent-foreground"
      />
      {children}
    </label>
  );
}

function PriceRange({
  filters,
  onChange,
}: {
  filters: CatalogFilters;
  onChange: (change: Pick<CatalogFilters, "priceMin" | "priceMax">) => void;
}) {
  const t = useTranslations("filters");
  const { priceMin, priceMax } = filters;
  // A price from a shared address may lie beyond the usual end.
  const far = Math.max(priceMin ?? 0, priceMax ?? 0);
  const end = far < PRICE_END ? PRICE_END : (Math.floor(far / PRICE_STEP) + 1) * PRICE_STEP;
  const range = [priceMin ?? 0, priceMax ?? end];
  const text = (value: number) =>
    value >= end ? t("priceOpen", { price: formatVnd(value) }) : formatVnd(value);
  return (
    <div data-section="price">
      <Slider.Root
        min={0}
        max={end}
        step={PRICE_STEP}
        value={range}
        onValueChange={([low, high]) =>
          onChange({ priceMin: low > 0 ? low : null, priceMax: high < end ? high : null })
        }
        className="relative flex h-6 touch-none items-center select-none"
      >
        <Slider.Track className="relative h-0.5 grow bg-border">
          <Slider.Range className="absolute h-full bg-foreground" />
        </Slider.Track>
        {(["priceMin", "priceMax"] as const).map((key, index) => (
          <Slider.Thumb
            key={key}
            aria-label={t(key)}
            aria-valuetext={text(range[index])}
            className="block size-5 cursor-grab rounded-full border-2 border-foreground bg-background"
          />
        ))}
      </Slider.Root>
      <div aria-hidden className="mt-2 flex justify-between text-small">
        <span>{text(range[0])}</span>
        <span>{text(range[1])}</span>
      </div>
    </div>
  );
}

type FilterDrawerProps = {
  /** What is chosen but not yet applied; `null` while the drawer is closed. */
  draft: CatalogFilters | null;
  section?: FilterSection;
  categories: Category[];
  showTryOn: boolean;
  onDraft: (draft: CatalogFilters | null) => void;
  onApply: (filters: CatalogFilters) => void;
  /** What "clear" applies: the page without its filters. */
  cleared: CatalogFilters;
};

/** Screen S02b. */
export function FilterDrawer({
  draft,
  section,
  categories,
  showTryOn,
  onDraft,
  onApply,
  cleared,
}: FilterDrawerProps) {
  const t = useTranslations("filters");
  const colors = useTranslations("colors");
  const list = useTranslations("list");
  const formId = useId();

  const set = (change: Partial<CatalogFilters>) => draft && onDraft({ ...draft, ...change });
  const apply = (filters: CatalogFilters) => {
    onDraft(null);
    onApply(filters);
  };
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (draft) apply(draft);
  };

  // A size or colour from a shared address stays visible even when it is not a usual one.
  const sizes =
    !draft?.size || FILTER_SIZES.includes(draft.size)
      ? FILTER_SIZES
      : [...FILTER_SIZES, draft.size];
  const chosenColor = draft?.color ?? null;
  const otherColor = chosenColor && !findFilterColor(chosenColor) ? chosenColor : null;

  return (
    <Drawer
      open={draft !== null}
      onOpenChange={(open) => !open && onDraft(null)}
      title={t("title")}
      initialFocus={section ? FOCUS[section] : undefined}
      footer={
        <div className="grid grid-cols-2 gap-2">
          <Button variant="outline" onClick={() => apply(cleared)}>
            {t("clear")}
          </Button>
          <Button type="submit" form={formId}>
            {t("apply")}
          </Button>
        </div>
      }
    >
      {draft ? (
        <form id={formId} onSubmit={submit} className="flex flex-col gap-8 pb-4">
          <Group legend={t("sort")}>
            {SORTS.map((sort) => (
              <Radio
                key={sort}
                name={`${formId}-sort`}
                checked={draft.sort === sort}
                onChange={() => set({ sort })}
              >
                {list(`sortOptions.${SORT_KEYS[sort]}`)}
              </Radio>
            ))}
          </Group>

          {categories.length ? (
            <Group legend={t("category")}>
              {categories.map(({ slug, name }) => (
                <Checkbox
                  key={slug}
                  label={name}
                  checked={draft.categories.includes(slug)}
                  onChange={(event) =>
                    set({
                      categories: event.target.checked
                        ? [...draft.categories, slug]
                        : draft.categories.filter((other) => other !== slug),
                    })
                  }
                />
              ))}
            </Group>
          ) : null}

          <Group legend={t("price")}>
            <PriceRange filters={draft} onChange={set} />
          </Group>

          <div data-section="size">
            <SizePicker
              legend={<span className="font-medium">{t("size")}</span>}
              options={[
                { value: "", label: t("anySize") },
                ...sizes.map((size) => ({ value: size, label: size })),
              ]}
              value={draft.size ?? ""}
              onChange={(size) => set({ size: size || null })}
            />
          </div>

          <div data-section="color">
            <fieldset>
              <legend className="mb-3 text-small font-medium">{t("color")}</legend>
              <div className="grid grid-cols-2 gap-3">
                <Radio
                  name={`${formId}-color`}
                  checked={chosenColor === null}
                  onChange={() => set({ color: null })}
                >
                  {t("anyColor")}
                </Radio>
                {FILTER_COLORS.map((color) => (
                  <Radio
                    key={color.key}
                    name={`${formId}-color`}
                    checked={chosenColor !== null && findFilterColor(chosenColor) === color}
                    onChange={() => set({ color: color.name })}
                  >
                    <span
                      aria-hidden
                      className="size-3.5 rounded-full border border-border"
                      style={{ backgroundColor: color.hex }}
                    />
                    {colors(color.key)}
                  </Radio>
                ))}
                {otherColor ? (
                  <Radio name={`${formId}-color`} checked onChange={() => {}}>
                    {otherColor}
                  </Radio>
                ) : null}
              </div>
            </fieldset>
          </div>

          <Group legend={t("other")}>
            <Checkbox
              label={list("inStock")}
              checked={draft.inStock}
              onChange={(event) => set({ inStock: event.target.checked })}
            />
            <Checkbox
              label={list("onSale")}
              checked={draft.onSale}
              onChange={(event) => set({ onSale: event.target.checked })}
            />
            {showTryOn ? (
              <Checkbox
                label={list("tryOn")}
                checked={draft.tryOn}
                onChange={(event) => set({ tryOn: event.target.checked })}
              />
            ) : null}
          </Group>
        </form>
      ) : null}
    </Drawer>
  );
}
