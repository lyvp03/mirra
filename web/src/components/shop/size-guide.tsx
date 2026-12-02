"use client";

import { Ruler } from "lucide-react";
import { useTranslations } from "next-intl";
import { useRef, useState } from "react";
import { z } from "zod";

import { AskMirra } from "@/components/chat/ask-mirra";
import { Button } from "@/components/ui/button";
import { Drawer } from "@/components/ui/drawer";
import type { SizeChart } from "@/lib/catalog/schemas";
import { useChat } from "@/lib/chat/context";

const MEASURES = ["bust", "waist", "hip", "height", "foot_length", "weight_kg"] as const;
type Measure = (typeof MEASURES)[number];
const isMeasure = (name: string): name is Measure => (MEASURES as readonly string[]).includes(name);
/** Measures with a note on how to take them. */
const HOW_TO = ["bust", "waist", "hip", "foot_length"] as const;

const measurementsSchema = z.object({
  measures: z.array(z.string()),
  rows: z.array(z.looseObject({ size: z.string() })).min(1),
});

/** The chart as a table, or `null` when it is not in the expected shape. */
export function readSizeChart(chart: SizeChart | null) {
  const parsed = measurementsSchema.safeParse(chart?.measurements);
  if (!parsed.success) return null;
  const { measures, rows } = parsed.data;
  // Weight comes with the rows without being a body measure.
  const names = [...new Set([...measures, "weight_kg"])].filter((name) =>
    rows.some((row) => row[name] !== undefined),
  );
  return { rows, names };
}

/** Screen S04b: the size chart of this product. Nothing when the product has none. */
export function SizeGuide({
  chart,
  product,
}: {
  chart: SizeChart | null;
  /** Its slug, for asking the assistant about a size. */
  product: string;
}) {
  const t = useTranslations("sizeGuide");
  const chat = useChat();
  const [open, setOpen] = useState(false);
  const asking = useRef(false); // the chat opens once the drawer is gone
  const table = readSizeChart(chart);
  if (!chart || !table) return null;

  const clothes = table.names.includes("waist");
  const howTo = HOW_TO.filter((name) => table.names.includes(name));
  return (
    <>
      <button
        type="button"
        aria-haspopup="dialog"
        onClick={() => setOpen(true)}
        className="inline-flex min-h-11 items-center gap-1.5 text-small underline underline-offset-4"
      >
        <Ruler aria-hidden className="size-4" />
        {t("open")}
      </button>
      <Drawer
        open={open}
        onOpenChange={setOpen}
        title={t("title")}
        afterClose={() => {
          if (!asking.current) return false;
          asking.current = false;
          chat.askAbout(product, { size: true });
          return true;
        }}
        footer={
          <Button className="w-full" onClick={() => setOpen(false)}>
            {t("done")}
          </Button>
        }
      >
        <div className="overflow-x-auto">
          <table className="w-full text-center text-small">
            <caption className="pb-3 text-left text-small text-muted">{chart.name}</caption>
            <thead className="bg-surface">
              <tr className="border-b border-border">
                <th scope="col" className="px-1 py-3 font-medium">
                  {t("size")}
                </th>
                {table.rows.map((row) => (
                  <th key={row.size} scope="col" className="px-1 py-3 font-medium">
                    {row.size}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {table.names.map((name) => (
                <tr key={name} className="border-b border-border">
                  <th scope="row" className="px-1 py-3 font-medium">
                    {isMeasure(name) ? t(`measures.${name}`) : name}
                  </th>
                  {table.rows.map((row) => (
                    <td key={row.size} className="px-1 py-3 whitespace-nowrap">
                      {typeof row[name] === "string" || typeof row[name] === "number"
                        ? row[name]
                        : "—"}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="mt-5 border border-border p-4 text-small text-muted">
          {clothes ? t("unitsClothes") : t("unitsShoes")}
        </p>
        {howTo.length ? (
          <>
            <h3 className="mt-5 text-small">{t("howTo")}</h3>
            <ul className="mt-2 flex flex-col gap-1 text-small text-muted">
              {howTo.map((name) => (
                <li key={name}>{t(`how.${name}`)}</li>
              ))}
            </ul>
          </>
        ) : null}
        {/* Height and weight say nothing about a foot. */}
        {clothes ? (
          <AskMirra
            className="mt-5"
            text={t("askText")}
            label={t("ask")}
            onAsk={() => {
              asking.current = true;
              setOpen(false);
            }}
          />
        ) : null}
      </Drawer>
    </>
  );
}
