"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { useTranslations } from "next-intl";
import { AlertDialog } from "radix-ui";
import { useMemo, useRef, useState } from "react";

import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { errorMessage } from "@/lib/api";
import { createAccountApi } from "@/lib/account/api";
import { addressLine } from "@/lib/account/forms";
import { ADDRESS_LIMIT, type Address } from "@/lib/account/schemas";
import { useAuth, useSession } from "@/lib/auth/context";
import { cn } from "@/lib/utils";

import { AddressForm } from "./address-form";

/** Screen S16: the Customer's addresses (UC04.2, UC04.3). */
export function AddressBook() {
  const t = useTranslations("addresses");
  const { user } = useSession();
  if (!user) return null;
  return (
    <div className="flex max-w-190 flex-col gap-6">
      {user.role === "CUSTOMER" ? (
        // Keyed: another account starts with its own list.
        <Book key={user.id} user={user.id} />
      ) : (
        <>
          <h1 className="text-title-mobile md:text-title">{t("title")}</h1>
          {/* Staff and Admin have no address book (B5 3-1): nothing is asked of core-api. */}
          <Banner tone="info">{t("customersOnly")}</Banner>
        </>
      )}
    </div>
  );
}

type Editing = { address: Address | null } | null;

function Book({ user }: { user: string }) {
  const t = useTranslations("addresses");
  const errors = useTranslations("errors");
  const { coreApi } = useAuth();
  const api = useMemo(() => createAccountApi(coreApi), [coreApi]);
  const queryClient = useQueryClient();
  const key = useMemo(() => ["addresses", user], [user]);
  const list = useQuery({ queryKey: key, queryFn: () => api.listAddresses() });
  const [editing, setEditing] = useState<Editing>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const addButton = useRef<HTMLButtonElement>(null);

  const reload = () => queryClient.invalidateQueries({ queryKey: key });
  const makeDefault = useMutation({
    mutationFn: (address: Address) => api.updateAddress(address.id, { is_default: true }),
    onMutate: () => setNotice(null),
    onSuccess: async () => {
      await reload();
      setNotice(t("defaultChanged"));
    },
  });
  const remove = useMutation({
    mutationFn: (address: Address) => api.deleteAddress(address.id),
    onMutate: () => setNotice(null),
    onSuccess: async () => {
      await reload();
      setNotice(t("deleted"));
    },
  });

  const items = list.data ?? [];
  const full = items.length >= ADDRESS_LIMIT;
  const open = (address: Address | null) => {
    setNotice(null);
    makeDefault.reset();
    remove.reset();
    setEditing({ address });
  };
  const close = () => {
    setEditing(null);
    // The form leaves the page: the focus goes back to where adding starts.
    requestAnimationFrame(() => addButton.current?.focus());
  };
  const failure = makeDefault.error ?? remove.error;

  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-title-mobile md:text-title">{t("title")}</h1>
        {list.data && !full && !editing ? (
          <Button ref={addButton} size="sm" onClick={() => open(null)}>
            <Plus aria-hidden className="size-4" />
            {t("add")}
          </Button>
        ) : null}
      </div>
      {list.error ? (
        <div className="flex flex-col items-start gap-2">
          <Banner tone="danger">{errorMessage(errors, list.error)}</Banner>
          <Button variant="outline" size="sm" onClick={() => void list.refetch()}>
            {t("retry")}
          </Button>
        </div>
      ) : null}
      {failure ? <Banner tone="danger">{errorMessage(errors, failure)}</Banner> : null}
      {notice ? <Banner tone="info">{notice}</Banner> : null}
      {list.data && !items.length && !editing ? (
        <p className="text-small text-muted">{t("empty")}</p>
      ) : null}
      {full ? (
        <p role="status" className="text-small text-muted">
          {t("limit", { max: ADDRESS_LIMIT })}
        </p>
      ) : null}
      {items.length ? (
        <ul className="grid gap-4 md:grid-cols-2">
          {items.map((address) => (
            <li key={address.id}>
              <AddressCard
                address={address}
                busy={makeDefault.isPending || remove.isPending}
                onDefault={() => makeDefault.mutate(address)}
                onEdit={() => open(address)}
                onDelete={() => remove.mutate(address)}
              />
            </li>
          ))}
        </ul>
      ) : null}
      {editing ? (
        <AddressForm
          key={editing.address?.id ?? "new"}
          api={api}
          address={editing.address}
          first={!items.length}
          onCancel={close}
          // The list then shows the five, and the add button goes, without a reload.
          onBookFull={() => void reload()}
          onSaved={async () => {
            await reload();
            close();
            setNotice(t("saved"));
          }}
        />
      ) : null}
    </>
  );
}

const ACTION = "text-small text-foreground underline underline-offset-4 hover:text-wine";

function AddressCard({
  address,
  busy,
  onDefault,
  onEdit,
  onDelete,
}: {
  address: Address;
  busy: boolean;
  onDefault: () => void;
  onEdit: () => void;
  onDelete: () => void;
}) {
  const t = useTranslations("addresses");
  const name = address.receiver_name;
  return (
    <article
      aria-label={name}
      className={cn(
        "flex h-full flex-col gap-2 border p-4 md:p-6",
        address.is_default ? "border-foreground" : "border-border",
      )}
    >
      <div className="flex items-start justify-between gap-3">
        <h2 className="min-w-0 text-body font-semibold wrap-anywhere">{name}</h2>
        {address.is_default ? (
          <span className="inline-flex shrink-0 items-center gap-1 rounded-badge bg-success-soft px-2 py-0.5 text-caption text-success">
            <span aria-hidden className="size-1.5 rounded-full bg-success" />
            {t("default")}
          </span>
        ) : null}
      </div>
      <p className="text-small">{address.phone}</p>
      <p className="text-small text-muted wrap-anywhere">{addressLine(address)}</p>
      <div className="mt-auto flex flex-wrap gap-x-4 gap-y-2 pt-2">
        {address.is_default ? null : (
          <button
            type="button"
            disabled={busy}
            onClick={onDefault}
            aria-label={t("makeDefaultOf", { name })}
            className={ACTION}
          >
            {t("makeDefault")}
          </button>
        )}
        <button
          type="button"
          onClick={onEdit}
          aria-label={t("editOf", { name })}
          className={ACTION}
        >
          {t("edit")}
        </button>
        <AlertDialog.Root>
          <AlertDialog.Trigger asChild>
            <button
              type="button"
              disabled={busy}
              aria-label={t("deleteOf", { name })}
              className={ACTION}
            >
              {t("delete")}
            </button>
          </AlertDialog.Trigger>
          <AlertDialog.Portal>
            <AlertDialog.Overlay className="fixed inset-0 z-30 bg-foreground/30" />
            <AlertDialog.Content className="fixed top-1/2 left-1/2 z-30 flex w-[calc(100%-2rem)] max-w-110 -translate-1/2 flex-col gap-3 bg-background p-6 shadow-float">
              <AlertDialog.Title className="text-subtitle">{t("confirmTitle")}</AlertDialog.Title>
              <AlertDialog.Description className="text-small text-muted">
                {t("confirmText", { name })}
                {address.is_default ? ` ${t("confirmDefault")}` : null}
              </AlertDialog.Description>
              <div className="mt-2 flex flex-wrap justify-end gap-3">
                <AlertDialog.Cancel asChild>
                  <Button variant="outline">{t("keep")}</Button>
                </AlertDialog.Cancel>
                <AlertDialog.Action asChild>
                  <Button onClick={onDelete}>{t("confirm")}</Button>
                </AlertDialog.Action>
              </div>
            </AlertDialog.Content>
          </AlertDialog.Portal>
        </AlertDialog.Root>
      </div>
    </article>
  );
}
