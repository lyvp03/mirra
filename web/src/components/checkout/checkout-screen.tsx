"use client";

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useTranslations } from "next-intl";
import { useId, useMemo, useRef, useState, type FormEvent, type ReactNode } from "react";

import { AddressFields } from "@/components/account/address-form";
import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Skeleton } from "@/components/ui/skeleton";
import { TextField } from "@/components/ui/text-field";
import { ApiError, errorMessage } from "@/lib/api";
import { createAccountApi } from "@/lib/account/api";
import { addressLine } from "@/lib/account/forms";
import { ADDRESS_LIMIT, type Address, type AddressInput } from "@/lib/account/schemas";
import { useAuth, useSession } from "@/lib/auth/context";
import { check } from "@/lib/auth/forms";
import { loginHref } from "@/lib/auth/next";
import type { User } from "@/lib/auth/schemas";
import { CART_KEY, useCart, useCartActions } from "@/lib/cart/context";
import { DEFAULT_PAYMENT_TIMEOUT_MINUTES } from "@/lib/catalog/settings";
import type { CartLine } from "@/lib/cart/schemas";
import { quoteQuery, QUOTE_KEY, useOrdersApi } from "@/lib/orders/api";
import {
  checkoutAddressSchema,
  createKeyKeeper,
  EMPTY_ADDRESS,
  guestEmailSchema,
  REFUSED_FIELDS,
  refusedLineIndexes,
  type CheckoutAddressValues,
  type CheckoutField,
  type CheckoutProblems,
  type KeyKeeper,
} from "@/lib/orders/forms";
import type {
  AddressSnapshot,
  OrderLineInput,
  PaymentMethod,
  PlaceOrderBody,
} from "@/lib/orders/schemas";
import {
  CHECKOUT_KEY,
  clearSelection,
  parseSelection,
  rememberPlaced,
  useSessionItem,
} from "@/lib/orders/storage";
import { useShowProblem } from "@/lib/show-element";
import { useDebounced } from "@/lib/use-debounced";
import { useHydrated } from "@/lib/use-hydrated";

import { CheckoutLines, CheckoutSummary, type LineProblem } from "./checkout-summary";

/** The quote follows the form after this long without a change. */
export const QUOTE_DEBOUNCE_MS = 300;

/** Where a placed order goes: S09 for COD, S08 for a VietQR order to pay (plan C6 section 5). */
export function placedHref(code: string, method: PaymentMethod): string {
  const path = method === "VIETQR" ? "/checkout/payment" : "/checkout/success";
  return `${path}/${encodeURIComponent(code)}`;
}

/**
 * Screen S07 and M-Checkout (UC07): the lines chosen on S06 (or the one of "Mua ngay"), read from
 * the cart as it is now, go to the order form. Guests and Customers alike; Staff and Admin have
 * no cart.
 */
export function CheckoutScreen({
  newKey,
  paymentTimeoutMinutes = DEFAULT_PAYMENT_TIMEOUT_MINUTES,
}: {
  newKey?: () => string;
  /** `order.payment_timeout_minutes` of the public settings (B5 7-2), for the VietQR hint. */
  paymentTimeoutMinutes?: number;
}) {
  const t = useTranslations("checkout");
  const router = useRouter();
  const { status, user } = useSession();
  const { mode, cart, isPending, error, refetch } = useCart();
  const hydrated = useHydrated();
  const raw = useSessionItem(CHECKOUT_KEY);
  const chosen = useMemo(() => new Set(parseSelection(raw)), [raw]);
  // Once placed, the lines leave the cart: the form must not say "nothing chosen" meanwhile.
  const [placed, setPlaced] = useState<PaymentMethod | null>(null);

  if (placed) {
    return (
      <Frame>
        <p role="status" className="text-small text-muted">
          {placed === "VIETQR" ? t("redirectingPayment") : t("redirecting")}
        </p>
      </Frame>
    );
  }
  if (status === "restoring" || !hydrated || (mode !== "none" && isPending && !cart)) {
    return (
      <Frame>
        <p role="status" className="text-small text-muted">
          {t("loading")}
        </p>
      </Frame>
    );
  }
  if (mode === "none") {
    return (
      <Frame>
        <Banner tone="info">{t("customersOnly")}</Banner>
      </Frame>
    );
  }
  if (!cart) {
    return (
      <Frame>
        <div className="flex flex-col items-start gap-3">
          <Banner tone="danger">{error ? <ErrorText error={error} /> : t("loading")}</Banner>
          <Button variant="outline" size="sm" onClick={refetch}>
            {t("retry")}
          </Button>
        </div>
      </Frame>
    );
  }
  // Lines above the stock stay: the quote says so and "Cập nhật giỏ" fixes them (UC07.1).
  const lines = cart.items.filter((line) => chosen.has(line.variant_id) && line.purchasable);
  if (!lines.length) {
    return (
      <Frame>
        <div className="flex flex-col items-start gap-3">
          <p className="text-small">{t("noLines")}</p>
          <Button asChild variant="outline" size="sm">
            <Link href="/cart">{t("goToCart")}</Link>
          </Button>
        </div>
      </Frame>
    );
  }
  return (
    <Frame>
      <CheckoutForm
        // Signing in half-way starts the form over, with the address book.
        key={`${mode}-${user?.id ?? ""}`}
        lines={lines}
        guest={mode === "guest"}
        user={user}
        newKey={newKey}
        paymentTimeoutMinutes={paymentTimeoutMinutes}
        onPlaced={(code, method) => {
          setPlaced(method);
          router.push(placedHref(code, method));
        }}
      />
    </Frame>
  );
}

function Frame({ children }: { children: ReactNode }) {
  const t = useTranslations("checkout");
  return (
    <div className="flex flex-col gap-6 py-6 md:py-8">
      <div className="flex flex-wrap items-baseline justify-between gap-3">
        <h1 className="text-section md:text-title">{t("title")}</h1>
        <Link href="/cart" className="py-2 text-small underline underline-offset-4">
          {t("backToCart")}
        </Link>
      </div>
      {children}
    </div>
  );
}

function ErrorText({ error }: { error: unknown }) {
  const errors = useTranslations("errors");
  return <>{errorMessage(errors, error)}</>;
}

type AddressMode = "book" | "new";
type Notice =
  | { kind: "priceChanged" }
  | { kind: "fixProblems" }
  | { kind: "error"; error: unknown }
  | null;

function CheckoutForm({
  lines,
  guest,
  user,
  newKey,
  paymentTimeoutMinutes,
  onPlaced,
}: {
  lines: CartLine[];
  guest: boolean;
  user: User | null;
  newKey?: () => string;
  paymentTimeoutMinutes: number;
  onPlaced: (code: string, method: PaymentMethod) => void;
}) {
  const t = useTranslations("checkout");
  const errors = useTranslations("errors");
  const authText = useTranslations("auth.validation");
  const addressText = useTranslations("addresses.validation");
  const { coreApi } = useAuth();
  const queryClient = useQueryClient();
  const api = useOrdersApi();
  const accountApi = useMemo(() => createAccountApi(coreApi), [coreApi]);
  const cartActions = useCartActions();
  const keeper = useRef<KeyKeeper | null>(null);
  keeper.current ??= createKeyKeeper(newKey);
  const id = useId();

  const [email, setEmail] = useState("");
  const [mode, setMode] = useState<AddressMode | null>(null);
  const [pickedId, setPickedId] = useState<string | null>(null);
  const [address, setAddress] = useState<CheckoutAddressValues>(EMPTY_ADDRESS);
  const [saveToBook, setSaveToBook] = useState<boolean | null>(null);
  // COD first (ADR 0025 D4); VietQR since C6.
  const [paymentMethod, setPaymentMethod] = useState<PaymentMethod>("COD");
  const [invalid, setInvalid] = useState<CheckoutProblems>({});
  const [notice, setNotice] = useState<Notice>(null);
  const [refused, setRefused] = useState<Set<string>>(() => new Set());

  // The Customer's address book, shared with S16 (same key).
  const customer = !guest && user ? user.id : null;
  const book = useQuery({
    queryKey: ["addresses", customer],
    queryFn: () => accountApi.listAddresses(),
    enabled: customer !== null,
    // One more try, then the form: the buyer should not wait on the skeleton for long.
    retry: 1,
  });
  const addresses: Address[] = book.data ?? [];
  // A Customer's block waits for the book (nothing to type into meanwhile, so nothing vanishes
  // when it arrives); when the book cannot be read, the form is the way on.
  const addressMode: AddressMode | null = guest
    ? "new"
    : (mode ?? (book.data ? (addresses.length ? "book" : "new") : book.error ? "new" : null));
  // Default first (plan C4 section 2), unless another one was picked.
  const picked = addresses.find((item) => item.id === pickedId) ?? addresses[0] ?? null;
  const bookFull = addresses.length >= ADDRESS_LIMIT;
  const wantsSave = saveToBook ?? addresses.length === 0;

  const wardCode =
    addressMode === "book" ? (picked?.ward_code ?? null) : address.ward_code || null;
  const lineInputs = useMemo<OrderLineInput[]>(
    () => lines.map(({ variant_id, quantity }) => ({ variant_id, quantity })),
    [lines],
  );
  const wanted = { lines: lineInputs, ward: wardCode };
  const wantedKey = JSON.stringify(wanted);
  // Re-quoted on every change of lines or ward, once the typing settles (B5 5-1 step 1).
  const settled = useDebounced(wanted, wantedKey, QUOTE_DEBOUNCE_MS);
  const quote = useQuery({
    ...quoteQuery(api, settled.lines, settled.ward),
    placeholderData: keepPreviousData,
  });
  const stale = JSON.stringify(settled) !== wantedKey || quote.isFetching;

  const form = useRef<HTMLFormElement>(null);
  const firstField = useRef<HTMLDivElement>(null);

  // A second click in the same tick (a double click) must not send a second order: the
  // mutation's pending flag only changes on the next render, so a ref guards the gap.
  const inFlight = useRef(false);
  const place = useMutation({
    mutationFn: ({ body, key }: { body: PlaceOrderBody; key: string; save: AddressInput | null }) =>
      api.placeOrder(body, key),
    onSettled: () => {
      inFlight.current = false;
    },
    onSuccess: (answer, { body, save }) => {
      rememberPlaced(answer);
      clearSelection();
      onPlaced(answer.order.code, answer.payment.method);
      const variants = body.lines.map((line) => line.variant_id);
      if (guest) {
        // The browser's cart drops the ordered lines (ADR 0025 D8).
        void cartActions.remove(variants);
      } else {
        // core-api removed them from the account's cart in the same transaction.
        void queryClient.invalidateQueries({ queryKey: CART_KEY });
      }
      if (save) {
        // The order is placed whatever happens to the address book: a refusal here (the book
        // filled up in another tab) is not the buyer's problem any more.
        void accountApi
          .addAddress(save)
          .catch(() => undefined)
          .finally(() => queryClient.invalidateQueries({ queryKey: ["addresses"] }));
      }
    },
    onError: (error, { body }) => {
      if (!(error instanceof ApiError)) return setNotice({ kind: "error", error });
      const requote = () => void queryClient.invalidateQueries({ queryKey: QUOTE_KEY });
      switch (error.code) {
        case "PRICE_CHANGED":
          setNotice({ kind: "priceChanged" });
          return requote();
        case "OUT_OF_STOCK": {
          const variants = refusedLineIndexes(error.fieldErrors)
            .map((index) => body.lines[index]?.variant_id)
            .filter((variant): variant is string => variant !== undefined);
          setRefused(new Set(variants));
          setNotice({ kind: "error", error });
          return requote();
        }
        case "PRODUCT_UNAVAILABLE":
          setNotice({ kind: "error", error });
          return requote();
        case "INVALID_WARD":
          return setInvalid({ ward_code: { ns: "addresses", key: "wardInvalid" } });
        case "VALIDATION_ERROR": {
          const fields: CheckoutProblems = {};
          for (const { field } of error.fieldErrors) {
            const known = REFUSED_FIELDS[field];
            if (known) fields[known[0]] = known[1];
          }
          if (Object.keys(fields).length) return setInvalid(fields);
          return setNotice({ kind: "error", error });
        }
        default:
          return setNotice({ kind: "error", error });
      }
    },
  });
  useShowProblem(form, invalid, notice);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (place.isPending || inFlight.current) return;
    inFlight.current = true;
    try {
      await attempt();
    } finally {
      if (!place.isPending) inFlight.current = false; // released at once unless an order is on its way
    }
  }

  /** One attempt at placing the order; ends with `place.mutate` when everything checks out. */
  async function attempt() {
    setNotice(null);
    const problems: CheckoutProblems = {};
    let guestEmail: string | undefined;
    if (guest) {
      const checked = check(guestEmailSchema, { guest_email: email });
      if (checked.data) guestEmail = checked.data.guest_email;
      else problems.guest_email = { ns: "auth", key: checked.errors.guest_email ?? "emailInvalid" };
    }
    let snapshot: AddressSnapshot | null = null;
    let save: AddressInput | null = null;
    if (addressMode === "book" && picked) {
      snapshot = {
        receiver_name: picked.receiver_name,
        receiver_phone: picked.phone,
        ward_code: picked.ward_code,
        street: picked.street,
      };
    } else {
      const checked = check(checkoutAddressSchema, address);
      if (checked.data) {
        const { phone, province_code, ...rest } = checked.data;
        snapshot = { receiver_name: rest.receiver_name, receiver_phone: phone, ward_code: rest.ward_code, street: rest.street };
        if (!guest && wantsSave && !bookFull) save = { ...rest, phone, province_code };
      } else {
        for (const [field, key] of Object.entries(checked.errors)) {
          if (key) problems[field as CheckoutField] = { ns: "addresses", key };
        }
      }
    }
    setInvalid(problems);
    if (Object.keys(problems).length || !snapshot) return;

    // The total sent is the one of exactly these lines and this ward, fetched if not fresh, and
    // the one on the screen (B5 5-1 step 2): another one is shown first, to be agreed to.
    const shown = quote.data?.total ?? null;
    let total: number;
    try {
      const fresh = await queryClient.fetchQuery(quoteQuery(api, lineInputs, snapshot.ward_code));
      if (fresh.problems.length || fresh.total === null) return setNotice({ kind: "fixProblems" });
      if (fresh.total !== shown) return setNotice({ kind: "priceChanged" });
      total = fresh.total;
    } catch (error) {
      return setNotice({ kind: "error", error });
    }
    const body: PlaceOrderBody = {
      lines: lineInputs,
      address: snapshot,
      ...(guestEmail ? { guest_email: guestEmail } : {}),
      payment_method: paymentMethod,
      expected_total: total,
    };
    place.mutate({ body, key: keeper.current!.for(body), save });
  }

  const fieldError = (field: CheckoutField): string | undefined => {
    const problem = invalid[field];
    if (!problem) return undefined;
    return problem.ns === "auth"
      ? authText(problem.key as Parameters<typeof authText>[0])
      : addressText(problem.key as Parameters<typeof addressText>[0]);
  };
  const addressErrors = {
    receiver_name: fieldError("receiver_name"),
    phone: fieldError("phone"),
    province_code: fieldError("province_code"),
    ward_code: fieldError("ward_code"),
    street: fieldError("street"),
  };

  const lineProblems = new Map<string, LineProblem>();
  for (const variant of refused) lineProblems.set(variant, { kind: "refused" });
  for (const problem of quote.data?.problems ?? []) {
    lineProblems.set(problem.variant_id, { kind: "quote", problem });
  }
  const update = useMutation({
    mutationFn: async ({ line, quantity }: { line: CartLine; quantity: number }) => {
      if (quantity > 0) await cartActions.set(line, quantity);
      else await cartActions.remove([line.variant_id]);
    },
    onSuccess: (_answer, { line }) => {
      setRefused((before) => {
        if (!before.has(line.variant_id)) return before;
        const next = new Set(before);
        next.delete(line.variant_id);
        return next;
      });
      setNotice(null);
    },
  });
  const fallbackSubtotal = lines.reduce(
    (sum, line) => sum + (line.unit_price ?? 0) * line.quantity,
    0,
  );

  return (
    <form
      ref={form}
      noValidate
      onSubmit={submit}
      aria-label={t("title")}
      className="grid gap-6 pb-32 md:grid-cols-[minmax(0,1fr)_22rem] md:items-start md:pb-0 page-xl:grid-cols-[minmax(0,1fr)_26rem] page-xl:gap-12"
    >
      <div className="flex min-w-0 flex-col gap-8">
        {notice ? (
          <Banner tone="danger">
            {notice.kind === "priceChanged"
              ? t("priceChanged")
              : notice.kind === "fixProblems"
                ? t("fixProblems")
                : errorMessage(errors, notice.error)}
          </Banner>
        ) : null}
        {update.error ? <Banner tone="danger">{errorMessage(errors, update.error)}</Banner> : null}

        {guest ? (
          <Section title={t("contact")}>
            <TextField
              label={t("email")}
              name="guest_email"
              type="email"
              autoComplete="email"
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              error={fieldError("guest_email")}
              help={fieldError("guest_email") ? undefined : t("emailHint")}
            />
            <p className="text-caption text-muted">
              {t.rich("haveAccount", {
                login: (chunks) => (
                  <Link
                    href={loginHref("/checkout")}
                    className="text-foreground underline underline-offset-2"
                  >
                    {chunks}
                  </Link>
                ),
              })}
            </p>
          </Section>
        ) : null}

        <Section title={t("shipping")}>
          {addressMode === null ? (
            <div aria-busy className="flex flex-col gap-2">
              <p role="status" className="text-small text-muted">
                {t("loadingAddresses")}
              </p>
              <Skeleton className="h-12 w-full" />
              <Skeleton className="h-12 w-full" />
            </div>
          ) : null}
          {book.error ? <Banner tone="danger">{errorMessage(errors, book.error)}</Banner> : null}
          {!guest && addresses.length ? (
            <fieldset className="flex flex-col gap-2">
              <legend className="mb-2 text-small font-medium">{t("pickAddress")}</legend>
              {addresses.map((item) => (
                <RadioOption
                  key={item.id}
                  name={`${id}-address`}
                  checked={addressMode === "book" && picked?.id === item.id}
                  onChange={() => {
                    setMode("book");
                    setPickedId(item.id);
                  }}
                >
                  {t("savedAddress", {
                    name: item.receiver_name,
                    phone: item.phone,
                    address: addressLine(item),
                  })}
                </RadioOption>
              ))}
              <RadioOption
                name={`${id}-address`}
                checked={addressMode === "new"}
                onChange={() => setMode("new")}
              >
                {t("newAddress")}
              </RadioOption>
            </fieldset>
          ) : null}
          {addressMode === "new" ? (
            <div className="flex flex-col gap-4">
              <AddressFields
                api={accountApi}
                values={address}
                errors={addressErrors}
                firstField={firstField}
                onChange={(change) => setAddress({ ...address, ...change })}
              />
              {guest ? null : bookFull ? (
                <p className="text-caption text-muted">
                  {t("addressBookFull", { max: ADDRESS_LIMIT })}
                </p>
              ) : (
                <Checkbox
                  name="save_address"
                  label={t("saveAddress")}
                  checked={wantsSave}
                  onChange={(event) => setSaveToBook(event.target.checked)}
                />
              )}
            </div>
          ) : null}
        </Section>

        <Section title={t("payment")}>
          <fieldset className="flex flex-col gap-2">
            <legend className="sr-only">{t("payment")}</legend>
            <RadioOption
              name="payment_method"
              value="COD"
              checked={paymentMethod === "COD"}
              onChange={() => setPaymentMethod("COD")}
              hint={t("codHint")}
            >
              {t("cod")}
            </RadioOption>
            <RadioOption
              name="payment_method"
              value="VIETQR"
              checked={paymentMethod === "VIETQR"}
              onChange={() => setPaymentMethod("VIETQR")}
              hint={t("vietqrHint", { minutes: paymentTimeoutMinutes })}
            >
              {t("vietqr")}
            </RadioOption>
          </fieldset>
        </Section>
      </div>

      <div className="flex flex-col gap-4 md:sticky md:top-4">
        <CheckoutLines
          lines={lines}
          quote={quote.data}
          problems={lineProblems}
          busy={update.isPending}
          onUpdate={(line, quantity) => update.mutate({ line, quantity })}
        />
        <CheckoutSummary
          quote={quote.data}
          fallbackSubtotal={fallbackSubtotal}
          stale={stale}
          quoteError={quote.error}
          onRetryQuote={() => void quote.refetch()}
          placing={place.isPending}
        />
      </div>
    </form>
  );
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="flex flex-col gap-4">
      <h2 className="text-subtitle">{title}</h2>
      {children}
    </section>
  );
}

/** One choice of a list (an address, a payment method): the whole box is the radio's label. */
function RadioOption({
  name,
  value,
  checked,
  onChange,
  hint,
  children,
}: {
  name: string;
  value?: string;
  checked: boolean;
  onChange: () => void;
  /** Under the choice, in small print. */
  hint?: string;
  children: ReactNode;
}) {
  return (
    <label
      className={
        checked
          ? "flex cursor-pointer items-start gap-3 border border-foreground p-3 text-small"
          : "flex cursor-pointer items-start gap-3 border border-border p-3 text-small hover:border-muted"
      }
    >
      <input
        type="radio"
        name={name}
        value={value}
        checked={checked}
        onChange={onChange}
        className="mt-1 size-4 shrink-0 accent-foreground"
      />
      <span className="flex min-w-0 flex-col gap-0.5 wrap-anywhere">
        <span className={hint ? "font-medium" : undefined}>{children}</span>
        {hint ? <span className="text-caption text-muted">{hint}</span> : null}
      </span>
    </label>
  );
}
