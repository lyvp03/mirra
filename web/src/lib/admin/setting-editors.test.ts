// C9 WADM-04 (logic): the editor each JSON Schema of core's registry gets (plan C9 D21), what a
// draft turns back into, and the size chart's table (D23).
import { describe, expect, it } from "vitest";

import { bodyOf, tableOf } from "@/components/admin/size-charts";
import { settingItems, sizeChart } from "@/test/administration";

import { editorKind, fromDraft, newerTerms, termsVersions, toDraft, type EditorKind } from "./setting-editors";

const items = Object.fromEntries(settingItems().map((item) => [item.key, item]));
const kind = (key: string) => editorKind(key, items[key].schema);

describe("the setting editors (C9 WADM-04)", () => {
  it("picks an editor per kind of schema", () => {
    expect(kind("tryon.enabled")).toEqual({ kind: "boolean" });
    expect(kind("tryon.terms_version")).toEqual({ kind: "terms" });
    expect(kind("photo.retention_days")).toEqual({
      kind: "number",
      spec: { name: "photo.retention_days", integer: true, min: 1, max: 30, nullable: false },
    });
    expect(kind("ai.budget_usd_month")).toMatchObject({ kind: "number", spec: { integer: false, min: 0, nullable: false } });
    expect(kind("shipping.warehouse_location")).toEqual({
      kind: "record",
      fields: [
        { name: "lat", integer: false, min: -90, max: 90, nullable: false },
        { name: "lng", integer: false, min: -180, max: 180, nullable: false },
      ],
    });
    expect(kind("shipping.tiers")).toEqual({
      kind: "table",
      minItems: 1,
      fields: [
        { name: "max_km", integer: false, min: 0, max: undefined, nullable: true },
        { name: "fee", integer: true, min: 0, max: undefined, nullable: false },
      ],
    });
    // A shape the screen does not know yet is edited as JSON; a plain text as text.
    expect(editorKind("x.list", { type: "array", items: { type: "string" } })).toEqual({ kind: "json" });
    expect(editorKind("x.name", { type: "string", maxLength: 20 })).toEqual({ kind: "text", maxLength: 20 });
  });

  it("checks a text against its pattern, which decides whether it may be empty (ADR 0046)", () => {
    const zalo = editorKind("support.zalo", {
      type: "string",
      maxLength: 100,
      pattern: "^(?:\\+?\\d[\\d .]{6,18}\\d|https://zalo\\.me/\\S+)?$",
    });
    expect(zalo).toMatchObject({ kind: "text", maxLength: 100 });
    expect(fromDraft(zalo, "  ")).toEqual({ value: "" }); // not set: hidden in the chat
    expect(fromDraft(zalo, " 0912 345 678 ")).toEqual({ value: "0912 345 678" });
    expect(fromDraft(zalo, "https://zalo.me/mirra")).toEqual({ value: "https://zalo.me/mirra" });
    expect(fromDraft(zalo, "http://zalo.me/mirra")).toEqual({ error: { code: "pattern" } });
    expect(fromDraft(zalo, `https://zalo.me/${"x".repeat(90)}`)).toEqual({ error: { code: "maxLength", max: 100 } });
    // A pattern that refuses the empty text makes it required.
    const named = editorKind("x.name", { type: "string", pattern: "^\\w+$" });
    expect(fromDraft(named, "")).toEqual({ error: { code: "required" } });
    expect(fromDraft(named, "a b")).toEqual({ error: { code: "pattern" } });
    // One JavaScript cannot read is left to core.
    expect(fromDraft(editorKind("x.odd", { type: "string", pattern: "(?P<x>a)" }), "b")).toEqual({ value: "b" });
    // Without a pattern, a text is required as before.
    expect(fromDraft(editorKind("x.name", { type: "string" }), "")).toEqual({ error: { code: "required" } });
  });

  it("turns drafts back into values, or says what is wrong", () => {
    const retention = kind("photo.retention_days");
    expect(fromDraft(retention, "14")).toEqual({ value: 14 });
    expect(fromDraft(retention, "")).toEqual({ error: { code: "required" } });
    expect(fromDraft(retention, "abc")).toEqual({ error: { code: "notNumber" } });
    expect(fromDraft(retention, "1.5")).toEqual({ error: { code: "notWhole" } });
    expect(fromDraft(retention, "0")).toEqual({ error: { code: "min", min: 1 } });
    expect(fromDraft(retention, "31")).toEqual({ error: { code: "max", max: 30 } });
    expect(fromDraft(kind("ai.budget_usd_month"), "12,5")).toEqual({ value: 12.5 });
    expect(fromDraft(kind("tryon.enabled"), false)).toEqual({ value: false });

    const tiers = kind("shipping.tiers") as Extract<EditorKind, { kind: "table" }>;
    expect(toDraft(tiers, items["shipping.tiers"].value)).toEqual([
      { max_km: "10", fee: "18000" },
      { max_km: "", fee: "40000" },
    ]);
    expect(fromDraft(tiers, [{ max_km: "10", fee: "18000" }, { max_km: "", fee: "40000" }])).toEqual({
      value: [
        { max_km: 10, fee: 18000 },
        { max_km: null, fee: 40000 },
      ],
    });
    expect(fromDraft(tiers, [{ max_km: "10", fee: "" }])).toEqual({ error: { code: "required", field: "fee", row: 1 } });
    expect(fromDraft(tiers, [])).toEqual({ error: { code: "rows", min: 1 } });
    expect(fromDraft({ kind: "json" }, "{oops")).toEqual({ error: { code: "json" } });
  });

  it("offers only terms versions the web has a text for", () => {
    // 2026-12-modal: the webcam point names Modal, for the self-hosted provider (ADR 0040).
    expect(termsVersions()).toEqual(["2026-11", "2026-12", "2026-12-modal", "2026-12-openai"]);
    expect(newerTerms("2026-11")).toEqual(["2026-12", "2026-12-modal", "2026-12-openai"]);
    expect(newerTerms("2026-12")).toEqual(["2026-12-modal", "2026-12-openai"]);
    expect(newerTerms("2026-12-modal")).toEqual(["2026-12-openai"]);
    expect(newerTerms("2026-12-openai")).toEqual([]);
  });

  it("reads a size chart into a table and back, leaving empty cells out", () => {
    const table = tableOf(sizeChart());
    expect(table.columns).toEqual([
      { key: "bust", measure: true },
      { key: "waist", measure: true },
      { key: "weight_kg", measure: false },
    ]);
    expect(bodyOf(table)).toEqual({ body: { name: "Áo & đầm nữ", measurements: sizeChart().measurements } });

    const edited = { ...table, rows: [...table.rows, { size: " L ", bust: "90-94", waist: " " }] };
    expect(bodyOf(edited).body?.measurements.rows.at(-1)).toEqual({ size: "L", bust: "90-94" });
    expect(bodyOf({ ...table, rows: [...table.rows, { size: "S" }] })).toEqual({ error: "duplicateSize" });
    expect(bodyOf({ ...table, rows: [{ size: "" }] })).toEqual({ error: "sizes" });
    expect(bodyOf({ ...table, name: " " })).toEqual({ error: "name" });
    expect(bodyOf({ ...table, columns: table.columns.filter((column) => !column.measure) })).toEqual({ error: "measures" });
  });
});
