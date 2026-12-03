"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import {
  useEffect,
  useId,
  useRef,
  useState,
  type FormEvent,
  type ReactNode,
  type RefObject,
} from "react";

import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { TextField } from "@/components/ui/text-field";
import { ApiError, errorMessage } from "@/lib/api";
import type { AccountApi } from "@/lib/account/api";
import {
  addressFormSchema,
  searchUnits,
  type AddressFormValues,
  type AddressValidationKey,
} from "@/lib/account/forms";
import type { Address, AddressInput } from "@/lib/account/schemas";
import { check } from "@/lib/auth/forms";
import { useShowProblem } from "@/lib/show-element";
import { cn } from "@/lib/utils";

/** Provinces and wards change once in years (B5: `max-age=86400`). */
const UNITS_STALE_MS = 24 * 60 * 60 * 1000;

type Field = keyof AddressFormValues;
type Problems = Partial<Record<Field, AddressValidationKey>>;

/** The fields every address has; the default flag is S16's alone. */
export type AddressFieldValues = Omit<AddressFormValues, "is_default">;
export type AddressField = keyof AddressFieldValues;

// What core-api may refuse by field (`VALIDATION_ERROR`); its own texts are for developers.
const REFUSED: Partial<Record<string, [Field, AddressValidationKey]>> = {
  receiver_name: ["receiver_name", "receiverInvalid"],
  phone: ["phone", "phoneInvalid"],
  province_code: ["province_code", "provinceRequired"],
  ward_code: ["ward_code", "wardInvalid"],
  street: ["street", "streetInvalid"],
};

function refused(error: unknown): Problems {
  const problems: Problems = {};
  if (!(error instanceof ApiError)) return problems;
  if (error.code === "INVALID_WARD") problems.ward_code = "wardInvalid";
  if (error.code !== "VALIDATION_ERROR") return problems;
  for (const { field } of error.fieldErrors) {
    const known = REFUSED[field];
    if (known) problems[known[0]] = known[1];
  }
  return problems;
}

/** Only what changed is sent (plan C4 section 2); province and ward go together. */
export function changesOf(before: Address, after: AddressInput): Partial<AddressInput> {
  const change: Partial<AddressInput> = {};
  if (after.receiver_name !== before.receiver_name) change.receiver_name = after.receiver_name;
  if (after.phone !== before.phone) change.phone = after.phone;
  if (after.street !== before.street) change.street = after.street;
  if (after.province_code !== before.province_code || after.ward_code !== before.ward_code) {
    change.province_code = after.province_code;
    change.ward_code = after.ward_code;
  }
  if (after.is_default && !before.is_default) change.is_default = true;
  return change;
}

/** The add and edit form of S16. */
export function AddressForm({
  api,
  address,
  first,
  onSaved,
  onCancel,
  onBookFull,
}: {
  api: AccountApi;
  /** The address being edited; a new one otherwise. */
  address: Address | null;
  /** The book is empty: this address becomes the default whatever is ticked. */
  first: boolean;
  onSaved: () => void;
  onCancel: () => void;
  /** Core-api found the book full: another tab added the fifth address while this was open. */
  onBookFull?: () => void;
}) {
  const t = useTranslations("addresses");
  const errors = useTranslations("errors");
  const [values, setValues] = useState<AddressFormValues>({
    receiver_name: address?.receiver_name ?? "",
    phone: address?.phone ?? "",
    province_code: address?.province_code ?? "",
    ward_code: address?.ward_code ?? "",
    street: address?.street ?? "",
    is_default: address?.is_default ?? first,
  });
  const [invalid, setInvalid] = useState<Problems>({});
  const save = useMutation({
    mutationFn: async (input: AddressInput) => {
      if (!address) return void (await api.addAddress(input));
      const change = changesOf(address, input);
      if (Object.keys(change).length) await api.updateAddress(address.id, change);
    },
    onSuccess: onSaved,
    onError: (error) => {
      if (error instanceof ApiError && error.code === "ADDRESS_LIMIT_REACHED") onBookFull?.();
    },
  });

  const form = useRef<HTMLFormElement>(null);
  const firstField = useRef<HTMLDivElement>(null);
  useShowProblem(form, invalid, save.error);
  useEffect(() => {
    firstField.current?.querySelector("input")?.focus();
  }, []);

  function submit(event: FormEvent) {
    event.preventDefault();
    if (save.isPending) return;
    const checked = check(addressFormSchema, values);
    setInvalid((checked.errors ?? {}) as Problems);
    if (!checked.data) return save.reset();
    const { is_default, ...rest } = checked.data;
    // Sent only when asked for: `false` on the default is refused (plan C4 rule 1).
    save.mutate(is_default ? { ...rest, is_default: true } : rest);
  }

  const wrong: Problems = { ...refused(save.error), ...invalid };
  const fieldErrors = Object.fromEntries(
    Object.entries(wrong).map(([field, key]) => [field, t(`validation.${key}`)]),
  ) as Partial<Record<Field, string>>;
  const shownAtAField = Object.keys(refused(save.error)).length > 0;
  const fixedDefault = first || address?.is_default === true;

  return (
    <form
      ref={form}
      noValidate
      onSubmit={submit}
      aria-labelledby="address-form-title"
      className="flex flex-col gap-4 border border-border p-4 md:p-6"
    >
      <h2 id="address-form-title" className="text-subtitle">
        {address ? t("editTitle") : t("addTitle")}
      </h2>
      {save.error && !shownAtAField ? (
        <Banner tone="danger">{errorMessage(errors, save.error)}</Banner>
      ) : null}
      <AddressFields
        api={api}
        values={values}
        errors={fieldErrors}
        firstField={firstField}
        onChange={(change) => setValues({ ...values, ...change })}
      />
      <div className="flex flex-col gap-1">
        <Checkbox
          name="is_default"
          label={t("makeDefaultBox")}
          checked={fixedDefault || values.is_default}
          disabled={fixedDefault}
          onChange={(event) => setValues({ ...values, is_default: event.target.checked })}
        />
        {fixedDefault ? (
          <p className="pl-6 text-caption text-muted">
            {first ? t("firstIsDefault") : t("defaultStays")}
          </p>
        ) : null}
      </div>
      <div className="flex flex-wrap gap-3">
        <Button type="submit" disabled={save.isPending} aria-busy={save.isPending}>
          {t("save")}
        </Button>
        <Button variant="outline" onClick={onCancel}>
          {t("cancel")}
        </Button>
      </div>
    </form>
  );
}

/**
 * Receiver, phone, province → ward (with a search) and street: the fields of S16 and of the
 * checkout (S07). `errors` holds the text to show under a field.
 */
export function AddressFields({
  api,
  values,
  errors,
  firstField,
  onChange,
}: {
  api: AccountApi;
  values: AddressFieldValues;
  errors: Partial<Record<AddressField, string>>;
  /** Wraps the first field, so the form can focus it. */
  firstField?: RefObject<HTMLDivElement | null>;
  onChange: (change: Partial<AddressFieldValues>) => void;
}) {
  const t = useTranslations("addresses");
  const errorTexts = useTranslations("errors");
  const [search, setSearch] = useState("");
  const provinces = useQuery({
    queryKey: ["provinces"],
    queryFn: () => api.provinces(),
    staleTime: UNITS_STALE_MS,
  });
  const wards = useQuery({
    queryKey: ["wards", values.province_code],
    queryFn: () => api.wards(values.province_code),
    enabled: values.province_code !== "",
    staleTime: UNITS_STALE_MS,
  });

  const text = (field: "receiver_name" | "phone" | "street") => ({
    name: field,
    value: values[field],
    onChange: (event: { target: { value: string } }) => onChange({ [field]: event.target.value }),
    error: errors[field],
  });

  const shownWards = searchUnits(wards.data ?? [], search);
  const chosenWard = (wards.data ?? []).find((ward) => ward.code === values.ward_code);
  // The chosen ward stays an option while the search hides it, or the choice would be lost.
  const wardOptions =
    chosenWard && !shownWards.includes(chosenWard) ? [chosenWard, ...shownWards] : shownWards;
  const loading = t("loadingUnits");

  return (
    <>
      <div className="grid gap-4 md:grid-cols-2">
        <div ref={firstField}>
          <TextField {...text("receiver_name")} label={t("receiver")} autoComplete="name" />
        </div>
        <TextField {...text("phone")} label={t("phone")} type="tel" autoComplete="tel" />
        <SelectField
          label={t("province")}
          name="province_code"
          value={values.province_code}
          error={errors.province_code}
          disabled={!provinces.data}
          onChange={(code) => {
            setSearch("");
            onChange({ province_code: code, ward_code: "" });
          }}
        >
          <option value="">{provinces.data ? t("chooseProvince") : loading}</option>
          {(provinces.data ?? []).map((province) => (
            <option key={province.code} value={province.code}>
              {province.name}
            </option>
          ))}
        </SelectField>
        <SelectField
          label={t("ward")}
          name="ward_code"
          value={values.ward_code}
          error={errors.ward_code}
          disabled={!wards.data}
          onChange={(code) => onChange({ ward_code: code })}
          search={
            <input
              type="search"
              aria-label={t("wardSearch")}
              placeholder={t("wardSearch")}
              value={search}
              disabled={!wards.data}
              onChange={(event) => setSearch(event.target.value)}
              className="h-11 w-full border border-border bg-background px-3 text-body hover:border-muted disabled:bg-surface md:text-small"
            />
          }
        >
          <option value="">
            {!values.province_code
              ? t("provinceFirst")
              : !wards.data
                ? loading
                : wardOptions.length
                  ? t("chooseWard")
                  : t("noWard")}
          </option>
          {wardOptions.map((ward) => (
            <option key={ward.code} value={ward.code}>
              {ward.name}
            </option>
          ))}
        </SelectField>
      </div>
      {provinces.error || wards.error ? (
        <Banner tone="danger">{errorMessage(errorTexts, provinces.error ?? wards.error)}</Banner>
      ) : null}
      <TextField {...text("street")} label={t("street")} autoComplete="street-address" />
    </>
  );
}

function SelectField({
  label,
  name,
  value,
  error,
  disabled,
  onChange,
  search,
  children,
}: {
  label: string;
  name: string;
  value: string;
  error?: string;
  disabled?: boolean;
  onChange: (value: string) => void;
  /** A field above the list that narrows it. */
  search?: ReactNode;
  children: ReactNode;
}) {
  const id = useId();
  const noteId = `${id}-note`;
  return (
    <div className="flex flex-col gap-1.5">
      <label htmlFor={id} className="text-small font-medium">
        {label}
      </label>
      {search}
      <select
        id={id}
        name={name}
        value={value}
        disabled={disabled}
        aria-invalid={error ? true : undefined}
        aria-describedby={error ? noteId : undefined}
        onChange={(event) => onChange(event.target.value)}
        className={cn(
          "h-11 w-full border border-border bg-background px-3 text-body hover:border-muted disabled:bg-surface",
          "aria-invalid:border-danger",
        )}
      >
        {children}
      </select>
      {error ? (
        <p id={noteId} className="text-caption text-danger">
          {error}
        </p>
      ) : null}
    </div>
  );
}
