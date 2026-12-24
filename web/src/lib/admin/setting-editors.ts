// The editor of each setting, read from the JSON Schema core sends with it (plan C9 D21): a
// switch, a number with its bounds, the terms version, a text (with its pattern, which may allow
// it to be empty: a contact channel not set, ADR 0046), a record of numbers (a point, the weight
// surcharge), a table of records (the fee tiers, the free-shipping rules), or raw JSON for a
// shape the screen does not know yet. What is typed is kept as text and turned back into the
// value here; core validates it again (`INVALID_SETTING_VALUE`).
import { TERMS } from "@/lib/tryon/consent";

type Schema = Record<string, unknown>;

export const TERMS_KEY = "tryon.terms_version";
export const RETENTION_KEY = "photo.retention_days";
export const BUDGET_KEY = "ai.budget_usd_month";

export type NumberSpec = {
  name: string;
  integer: boolean;
  min?: number;
  max?: number;
  /** Empty means null, e.g. "any distance". */
  nullable: boolean;
};

export type EditorKind =
  | { kind: "boolean" }
  | { kind: "number"; spec: NumberSpec }
  | { kind: "terms" }
  /** `pattern`: the regular expression of the JSON Schema; an empty text is allowed if it fits. */
  | { kind: "text"; maxLength?: number; pattern?: string }
  | { kind: "record"; fields: NumberSpec[] }
  | { kind: "table"; fields: NumberSpec[]; minItems: number }
  | { kind: "json" };

export type Draft = boolean | string | Record<string, string> | Record<string, string>[];

export type DraftError = {
  /** A key of `admin.settings.errors`. */
  code: "required" | "notNumber" | "notWhole" | "min" | "max" | "rows" | "json" | "pattern" | "maxLength";
  min?: number;
  max?: number;
  /** 1-based, for a table. */
  row?: number;
  field?: string;
};

const isObject = (value: unknown): value is Schema =>
  typeof value === "object" && value !== null && !Array.isArray(value);

function resolve(schema: unknown, root: Schema): Schema | null {
  if (!isObject(schema)) return null;
  const ref = schema.$ref;
  if (typeof ref !== "string") return schema;
  const name = /^#\/\$defs\/(.+)$/.exec(ref)?.[1];
  const defs = root.$defs;
  return name && isObject(defs) ? resolve(defs[name], root) : null;
}

const bound = (value: unknown) => (typeof value === "number" ? value : undefined);

/** A number, or a choice of numbers (Pydantic's `int | float`), maybe with null. */
function numberSpec(name: string, schema: Schema | null): NumberSpec | null {
  if (!schema) return null;
  if (schema.type === "integer" || schema.type === "number") {
    return {
      name,
      integer: schema.type === "integer",
      min: bound(schema.minimum),
      max: bound(schema.maximum),
      nullable: false,
    };
  }
  if (!Array.isArray(schema.anyOf)) return null;
  const branches = schema.anyOf.filter(isObject);
  const numbers = branches.filter((branch) => branch.type === "integer" || branch.type === "number");
  const nulls = branches.filter((branch) => branch.type === "null");
  if (!numbers.length || numbers.length + nulls.length !== branches.length) return null;
  return {
    name,
    integer: numbers.every((branch) => branch.type === "integer"),
    min: bound(numbers[0].minimum),
    max: bound(numbers[0].maximum),
    nullable: nulls.length > 0,
  };
}

function recordFields(schema: Schema | null, root: Schema): NumberSpec[] | null {
  if (!schema || schema.type !== "object" || !isObject(schema.properties)) return null;
  const fields = Object.entries(schema.properties).map(([name, inner]) => numberSpec(name, resolve(inner, root)));
  return fields.length && fields.every(Boolean) ? (fields as NumberSpec[]) : null;
}

export function editorKind(key: string, schema: Schema): EditorKind {
  if (key === TERMS_KEY && schema.type === "string") return { kind: "terms" };
  if (schema.type === "boolean") return { kind: "boolean" };
  const number = numberSpec(key, schema);
  if (number) return { kind: "number", spec: number };
  if (schema.type === "string") {
    const pattern = typeof schema.pattern === "string" ? schema.pattern : undefined;
    return { kind: "text", maxLength: bound(schema.maxLength), ...(pattern ? { pattern } : {}) };
  }
  const fields = recordFields(schema, schema);
  if (fields) return { kind: "record", fields };
  if (schema.type === "array") {
    const columns = recordFields(resolve(schema.items, schema), schema);
    if (columns) return { kind: "table", fields: columns, minItems: bound(schema.minItems) ?? 0 };
  }
  return { kind: "json" };
}

const text = (value: unknown) => (value === null || value === undefined ? "" : String(value));
const recordDraft = (fields: NumberSpec[], value: unknown) =>
  Object.fromEntries(fields.map((field) => [field.name, text(isObject(value) ? value[field.name] : undefined)]));

/** What the editor shows for `value`. */
export function toDraft(editor: EditorKind, value: unknown): Draft {
  switch (editor.kind) {
    case "boolean":
      return value === true;
    case "number":
    case "terms":
    case "text":
      return text(value);
    case "record":
      return recordDraft(editor.fields, value);
    case "table":
      return (Array.isArray(value) ? value : []).map((row) => recordDraft(editor.fields, row));
    case "json":
      return JSON.stringify(value, null, 2);
  }
}

type Parsed = { value: unknown; error?: undefined } | { value?: undefined; error: DraftError };

function parseNumber(spec: NumberSpec, typed: string): Parsed {
  const trimmed = typed.trim();
  if (!trimmed) return spec.nullable ? { value: null } : { error: { code: "required" } };
  const number = Number(trimmed.replace(",", "."));
  if (!Number.isFinite(number)) return { error: { code: "notNumber" } };
  if (spec.integer && !Number.isInteger(number)) return { error: { code: "notWhole" } };
  if (spec.min !== undefined && number < spec.min) return { error: { code: "min", min: spec.min } };
  if (spec.max !== undefined && number > spec.max) return { error: { code: "max", max: spec.max } };
  return { value: number };
}

function parseRecord(fields: NumberSpec[], draft: Record<string, string>, row?: number): Parsed {
  const value: Record<string, unknown> = {};
  for (const field of fields) {
    const parsed = parseNumber(field, draft[field.name] ?? "");
    if (parsed.error) return { error: { ...parsed.error, field: field.name, row } };
    value[field.name] = parsed.value;
  }
  return { value };
}

/** A pattern of core's (Python); one JavaScript cannot read is left to core to check. */
function compile(pattern: string): RegExp | null {
  try {
    return new RegExp(pattern);
  } catch {
    return null;
  }
}

function parseText(editor: Extract<EditorKind, { kind: "text" }>, typed: string): Parsed {
  if (editor.maxLength !== undefined && typed.length > editor.maxLength) {
    return { error: { code: "maxLength", max: editor.maxLength } };
  }
  const rule = editor.pattern ? compile(editor.pattern) : null;
  if (!rule) return typed ? { value: typed } : { error: { code: "required" } };
  if (rule.test(typed)) return { value: typed };
  return { error: { code: typed ? "pattern" : "required" } };
}

/** The value to send, or the first thing wrong with the draft. */
export function fromDraft(editor: EditorKind, draft: Draft): Parsed {
  switch (editor.kind) {
    case "boolean":
      return { value: draft === true };
    case "number":
      return parseNumber(editor.spec, String(draft));
    case "terms": {
      const typed = String(draft).trim();
      return typed ? { value: typed } : { error: { code: "required" } };
    }
    case "text":
      return parseText(editor, String(draft).trim());
    case "record":
      return parseRecord(editor.fields, draft as Record<string, string>);
    case "table": {
      const rows = draft as Record<string, string>[];
      if (rows.length < editor.minItems) return { error: { code: "rows", min: editor.minItems } };
      const value: unknown[] = [];
      for (const [index, row] of rows.entries()) {
        const parsed = parseRecord(editor.fields, row, index + 1);
        if (parsed.error) return parsed;
        value.push(parsed.value);
      }
      return { value };
    }
    case "json":
      try {
        return { value: JSON.parse(String(draft)) };
      } catch {
        return { error: { code: "json" } };
      }
  }
}

export const sameValue = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);

/** The terms versions the web has a text for, oldest first (S20 cannot show any other). */
export function termsVersions(): string[] {
  return Object.keys(TERMS).sort();
}

/** The versions newer than `current` that have a text: what a retention raise may move to (D20). */
export function newerTerms(current: unknown): string[] {
  return termsVersions().filter((version) => typeof current === "string" && version > current);
}

/** A display key for a setting key: next-intl reads dots as nesting. */
export const messageKey = (key: string) => key.replaceAll(".", "_");
