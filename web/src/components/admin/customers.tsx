"use client";

// Screen A08 (UC24; plan C9 section 5, D1, D9): Staff and Admin look customers up by name, e-mail
// or phone and read their orders; only an Admin locks or unlocks an account, a reason is required
// to lock. Locking ends her sessions and links in core; her orders stay as they are.
import { useMutation, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useFormatter, useTranslations } from "next-intl";
import { useId, useState, type FormEvent, type ReactNode } from "react";

import { useOrderDate } from "@/components/orders/order-detail-view";
import { OrderStatusBadge, Pill } from "@/components/orders/status-badge";
import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { Modal, ModalClose } from "@/components/ui/modal";
import {
  CUSTOMERS_KEY,
  customerHref,
  customerKey,
  customersHref,
  useAccountsApi,
  useCustomer,
  useCustomers,
  type CustomerFilter,
} from "@/lib/admin/accounts";
import {
  CUSTOMER_STATUSES,
  type CustomerDetail,
  type CustomerRow,
  type CustomerStatus,
  type UserStatus,
} from "@/lib/admin/account-schemas";
import { REASON_MAX, typedReasonSchema, type AdminValidationKey } from "@/lib/admin/forms";
import { errorMessage } from "@/lib/api";
import { check } from "@/lib/auth/forms";
import { useSession } from "@/lib/auth/context";
import { formatVnd } from "@/lib/catalog/format";
import { ORDER_STATUSES, type OrderStatus } from "@/lib/orders/schemas";

import { ConfirmDialog, TextAreaField } from "./fields";
import { adminOrderHref, adminOrdersHref } from "./orders-table";
import { DataTable, FilterTabs, ListState, PageHeader, Pagination, Td, Th } from "./table";

const STATUS_TONE = { ACTIVE: "success", LOCKED: "danger", INVITED: "info" } as const;

/** "Hoạt động", "Đã khóa", "Đã mời". */
export function AccountStatusBadge({ status }: { status: UserStatus }) {
  const t = useTranslations("admin.userStatus");
  return <Pill tone={STATUS_TONE[status]}>{t(status)}</Pill>;
}

/** "02/2026": when the account was made. */
function useMonth() {
  const format = useFormatter();
  return (iso: string) => format.dateTime(new Date(iso), { month: "2-digit", year: "numeric" });
}

export function CustomersScreen({ filter }: { filter: CustomerFilter }) {
  const t = useTranslations("admin.customers");
  const statuses = useTranslations("admin.userStatus");
  const list = useCustomers(filter);
  const tabs: { value: CustomerStatus | undefined; label: string; href: string }[] = [
    { value: undefined, label: t("all"), href: customersHref({ q: filter.q }) },
    ...CUSTOMER_STATUSES.map((status) => ({
      value: status,
      label: statuses(status),
      href: customersHref({ status, q: filter.q }),
    })),
  ];
  const filtered = Boolean(filter.q || filter.status);
  return (
    <div className="flex flex-col gap-4">
      <PageHeader title={t("title")} subtitle={t("subtitle")}>
        <SearchForm filter={filter} />
      </PageHeader>
      <FilterTabs label={t("tabs")} tabs={tabs} current={filter.status} />
      {filter.q ? <p className="text-small text-muted">{t("searching", { q: filter.q })}</p> : null}
      <ListState
        pending={list.isPending}
        error={list.error}
        empty={list.data && !list.data.items.length ? t(filtered ? "emptyFiltered" : "empty") : null}
        onRetry={() => void list.refetch()}
      />
      {list.data?.items.length ? (
        <>
          <DataTable label={t("table")} busy={list.isFetching}>
            <thead>
              <tr>
                <Th>{t("columns.customer")}</Th>
                <Th>{t("columns.email")}</Th>
                <Th>{t("columns.status")}</Th>
                <Th className="text-right">{t("columns.orders")}</Th>
                <Th className="text-right">{t("columns.spent")}</Th>
                <Th>{t("columns.lastOrder")}</Th>
                <Th>{t("columns.joined")}</Th>
                <Th>
                  <span className="sr-only">{t("open")}</span>
                </Th>
              </tr>
            </thead>
            <tbody>
              {list.data.items.map((row) => (
                <CustomerTableRow key={row.id} row={row} />
              ))}
            </tbody>
          </DataTable>
          <Pagination
            page={list.data.page}
            pageSize={list.data.page_size}
            total={list.data.total}
            href={(page) => customersHref({ ...filter, page })}
          />
        </>
      ) : null}
    </div>
  );
}

function CustomerTableRow({ row }: { row: CustomerRow }) {
  const t = useTranslations("admin.customers");
  const date = useOrderDate();
  const month = useMonth();
  return (
    <tr className="hover:bg-surface/60">
      <Td>
        <Link href={customerHref(row.id)} className="block font-medium hover:underline">
          {row.full_name}
        </Link>
        {row.phone ? <span className="block text-caption text-muted">{row.phone}</span> : null}
      </Td>
      <Td>
        <span className="block wrap-anywhere">{row.email}</span>
        <span className={row.email_verified ? "text-caption text-success" : "text-caption text-warning"}>
          {t(row.email_verified ? "verified" : "unverified")}
        </span>
      </Td>
      <Td>
        <AccountStatusBadge status={row.status} />
      </Td>
      <Td className="text-right">{row.order_count}</Td>
      <Td className="text-right whitespace-nowrap">{formatVnd(row.total_spent)}</Td>
      <Td className="whitespace-nowrap text-muted">{row.last_order_at ? date(row.last_order_at) : "—"}</Td>
      <Td className="whitespace-nowrap text-muted">{month(row.created_at)}</Td>
      <Td className="text-right">
        <Link
          href={customerHref(row.id)}
          aria-label={t("openOf", { name: row.full_name })}
          className="inline-block py-1.5 underline underline-offset-4"
        >
          {t("open")}
        </Link>
      </Td>
    </tr>
  );
}

function SearchForm({ filter }: { filter: CustomerFilter }) {
  const t = useTranslations("admin.customers");
  const router = useRouter();
  const id = useId();
  const [q, setQ] = useState(filter.q ?? "");
  function submit(event: FormEvent) {
    event.preventDefault();
    router.push(customersHref({ status: filter.status, q: q.trim() || undefined }));
  }
  return (
    <form role="search" onSubmit={submit} className="flex items-end gap-2">
      <div className="flex flex-col gap-1">
        <label htmlFor={id} className="text-caption font-medium">
          {t("search")}
        </label>
        <input
          id={id}
          type="search"
          value={q}
          maxLength={100}
          placeholder={t("searchHint")}
          onChange={(event) => setQ(event.target.value)}
          className="h-9 w-72 border border-border bg-background px-3 text-small hover:border-muted"
        />
      </div>
      <Button type="submit" size="sm" variant="outline">
        {t("searchButton")}
      </Button>
      {filter.q ? (
        <Button asChild size="sm" variant="ghost">
          <Link href={customersHref({ status: filter.status })} onClick={() => setQ("")}>
            {t("clear")}
          </Link>
        </Button>
      ) : null}
    </form>
  );
}

/** `/admin/customers/{id}`: the account, her orders by status, the last ten, and the lock. */
export function CustomerDetailScreen({ id }: { id: string }) {
  const t = useTranslations("admin.customers");
  const detail = useCustomer(id);
  return (
    <div className="flex max-w-240 flex-col gap-6">
      <Link href="/admin/customers" className="text-small underline underline-offset-4">
        {t("back")}
      </Link>
      {detail.data ? (
        <CustomerDetailView customer={detail.data} />
      ) : (
        <ListState pending={detail.isPending} error={detail.error} empty={null} onRetry={() => void detail.refetch()} />
      )}
    </div>
  );
}

function Fact({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex flex-col gap-0.5">
      <dt className="text-caption text-muted">{label}</dt>
      <dd className="text-small wrap-anywhere">{children}</dd>
    </div>
  );
}

function CustomerDetailView({ customer }: { customer: CustomerDetail }) {
  const t = useTranslations("admin.customers");
  const statuses = useTranslations("orders.status");
  const date = useOrderDate();
  const { user } = useSession();
  const admin = user?.role === "ADMIN";
  const byStatus = ORDER_STATUSES.filter((status) => customer.orders_by_status[status]);
  return (
    <>
      <PageHeader title={customer.full_name} subtitle={customer.email}>
        <div className="flex flex-wrap items-center gap-3">
          <AccountStatusBadge status={customer.status} />
          {admin ? <LockControls customer={customer} /> : null}
        </div>
      </PageHeader>
      {customer.status === "LOCKED" ? (
        <Banner tone="info">
          {customer.locked_reason ? t("lockedBecause", { reason: customer.locked_reason }) : t("locked")}
        </Banner>
      ) : null}

      <section aria-labelledby="customer-account" className="flex flex-col gap-3 border border-border p-6">
        <h2 id="customer-account" className="text-subtitle">
          {t("account")}
        </h2>
        <dl className="grid grid-cols-2 gap-4 md:grid-cols-4">
          <Fact label={t("columns.email")}>
            {customer.email}
            <span className={customer.email_verified ? "block text-caption text-success" : "block text-caption text-warning"}>
              {t(customer.email_verified ? "verified" : "unverified")}
            </span>
          </Fact>
          <Fact label={t("phone")}>{customer.phone ?? "—"}</Fact>
          <Fact label={t("joinedAt")}>{date(customer.created_at)}</Fact>
          <Fact label={t("columns.lastOrder")}>{customer.last_order_at ? date(customer.last_order_at) : "—"}</Fact>
          <Fact label={t("columns.orders")}>{customer.order_count}</Fact>
          <Fact label={t("columns.spent")}>{formatVnd(customer.total_spent)}</Fact>
        </dl>
        <div className="flex flex-wrap gap-4 text-small">
          <Link href={adminOrdersHref({ q: customer.email })} className="underline underline-offset-4">
            {t("allOrders")}
          </Link>
          {admin ? (
            <Link
              href={`/admin/traces?user_id=${encodeURIComponent(customer.id)}`}
              className="underline underline-offset-4"
            >
              {t("traces")}
            </Link>
          ) : null}
        </div>
      </section>

      <section aria-labelledby="customer-statuses" className="flex flex-col gap-3">
        <h2 id="customer-statuses" className="text-subtitle">
          {t("byStatus")}
        </h2>
        {byStatus.length ? (
          <ul className="flex flex-wrap gap-3 text-small">
            {byStatus.map((status: OrderStatus) => (
              <li key={status} className="border border-border px-3 py-2">
                <span className="text-muted">{statuses(status)}</span>{" "}
                <span className="font-semibold">{customer.orders_by_status[status]}</span>
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-small text-muted">{t("noOrders")}</p>
        )}
      </section>

      <section aria-labelledby="customer-orders" className="flex flex-col gap-3">
        <h2 id="customer-orders" className="text-subtitle">
          {t("recentOrders")}
        </h2>
        {customer.recent_orders.length ? (
          <DataTable label={t("recentOrders")}>
            <thead>
              <tr>
                <Th>{t("orderColumns.code")}</Th>
                <Th>{t("orderColumns.date")}</Th>
                <Th>{t("orderColumns.status")}</Th>
                <Th className="text-right">{t("orderColumns.total")}</Th>
              </tr>
            </thead>
            <tbody>
              {customer.recent_orders.map((order) => (
                <tr key={order.id}>
                  <Td className="font-medium">
                    <Link href={adminOrderHref(order.id)} className="underline underline-offset-4">
                      {order.code}
                    </Link>
                  </Td>
                  <Td className="text-muted">{date(order.created_at)}</Td>
                  <Td>
                    <OrderStatusBadge status={order.status} />
                  </Td>
                  <Td className="text-right">{formatVnd(order.total)}</Td>
                </tr>
              ))}
            </tbody>
          </DataTable>
        ) : (
          <p className="text-small text-muted">{t("noOrders")}</p>
        )}
      </section>
    </>
  );
}

/** "Khóa tài khoản" with its reason, or "Mở khóa" (Admin, UC24.2). */
function LockControls({ customer }: { customer: CustomerDetail }) {
  const t = useTranslations("admin.customers");
  const client = useQueryClient();
  const api = useAccountsApi();
  const [unlocking, setUnlocking] = useState(false);
  const done = (row: CustomerRow) => {
    client.setQueryData<CustomerDetail>(customerKey(customer.id), (current) => (current ? { ...current, ...row } : current));
    void client.invalidateQueries({ queryKey: [...CUSTOMERS_KEY, "list"] });
  };
  const unlock = useMutation({
    mutationFn: () => api.unlockCustomer(customer.id),
    onSuccess: (row) => {
      setUnlocking(false);
      done(row);
    },
  });
  if (customer.status === "LOCKED") {
    return (
      <>
        <Button
          size="sm"
          variant="outline"
          onClick={() => {
            unlock.reset();
            setUnlocking(true);
          }}
        >
          {t("unlock")}
        </Button>
        <ConfirmDialog
          open={unlocking}
          onOpenChange={setUnlocking}
          title={t("unlockTitle")}
          description={t("unlockText", { name: customer.full_name })}
          confirm={t("unlock")}
          pending={unlock.isPending}
          error={unlock.error}
          onConfirm={() => unlock.mutate()}
        />
      </>
    );
  }
  return <LockDialog name={customer.full_name} lock={(reason) => api.lockCustomer(customer.id, reason)} onDone={done} />;
}

/** The lock dialog: a reason of 1 to 255 characters is required (UC24.2). */
function LockDialog({
  name,
  lock,
  onDone,
}: {
  name: string;
  lock: (reason: string) => Promise<CustomerRow>;
  onDone: (row: CustomerRow) => void;
}) {
  const t = useTranslations("admin.customers");
  const a = useTranslations("admin");
  const v = useTranslations("admin.validation");
  const errors = useTranslations("errors");
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState("");
  const [invalid, setInvalid] = useState<AdminValidationKey | null>(null);
  const mutation = useMutation({
    mutationFn: lock,
    onSuccess: (row) => {
      setOpen(false);
      onDone(row);
    },
  });

  function reset(next: boolean) {
    setOpen(next);
    if (!next) return;
    setReason("");
    setInvalid(null);
    mutation.reset();
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    if (mutation.isPending) return;
    const checked = check(typedReasonSchema, { reason });
    setInvalid((checked.errors?.reason as AdminValidationKey | undefined) ?? null);
    if (checked.data) mutation.mutate(checked.data.reason);
  }

  return (
    <>
      <Button size="sm" onClick={() => reset(true)}>
        {t("lock")}
      </Button>
      <Modal open={open} onOpenChange={reset} title={t("lockTitle")} description={t("lockText", { name })}>
        <form noValidate onSubmit={submit} className="flex flex-col gap-4">
          <TextAreaField
            label={t("reason")}
            value={reason}
            rows={3}
            maxLength={REASON_MAX}
            onChange={(event) => setReason(event.target.value)}
            error={invalid ? v(invalid) : undefined}
            help={t("reasonHelp")}
          />
          {mutation.error ? <Banner tone="danger">{errorMessage(errors, mutation.error)}</Banner> : null}
          <div className="flex flex-wrap justify-end gap-3">
            <ModalClose asChild>
              <Button variant="outline">{a("close")}</Button>
            </ModalClose>
            <Button type="submit" disabled={mutation.isPending} aria-busy={mutation.isPending}>
              {t("lockConfirm")}
            </Button>
          </div>
        </form>
      </Modal>
    </>
  );
}
