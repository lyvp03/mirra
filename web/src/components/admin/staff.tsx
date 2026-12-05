"use client";

// Screen A09 (UC25; plan C9 section 5, D3-D8): the Admin invites Staff or Admins by e-mail (a
// 24 h `/set-password` link), edits them, sends the invitation again, locks and unlocks them.
// Nothing here acts on yourself or removes the last active Admin: core refuses those with
// `VALIDATION_ERROR` and `extensions.reason` SELF or LAST_ADMIN, and the screen says why.
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import { useId, useState, type FormEvent } from "react";

import { useOrderDate } from "@/components/orders/order-detail-view";
import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { Modal, ModalClose } from "@/components/ui/modal";
import { TextField } from "@/components/ui/text-field";
import {
  inviteSchema,
  STAFF_KEY,
  staffEditSchema,
  staffRefusal,
  useAccountsApi,
  useStaffList,
} from "@/lib/admin/accounts";
import {
  STAFF_ROLES,
  type InviteBody,
  type StaffPatch,
  type StaffRole,
  type StaffRow,
} from "@/lib/admin/account-schemas";
import { REASON_MAX } from "@/lib/admin/forms";
import { ApiError, errorMessage } from "@/lib/api";
import { check, refusedFields, type FieldMessages } from "@/lib/auth/forms";
import { useSession } from "@/lib/auth/context";

import { AccountStatusBadge } from "./customers";
import { ConfirmDialog, SelectField, TextAreaField } from "./fields";
import { DataTable, ListState, PageHeader, Pagination, Td, Th } from "./table";

/** A refusal's text: why core said no to a change (D4), or its code's text. */
function useRefusal() {
  const t = useTranslations("admin.staff");
  const errors = useTranslations("errors");
  return (error: unknown) => {
    const reason = staffRefusal(error);
    return reason ? t(`refusals.${reason}`) : errorMessage(errors, error);
  };
}

export function StaffScreen({ page }: { page: number }) {
  const t = useTranslations("admin.staff");
  const a = useTranslations("admin");
  const { user } = useSession();
  const list = useStaffList(page);
  const [notice, setNotice] = useState<string | null>(null);

  if (user?.role !== "ADMIN") return <Banner tone="info">{a("adminOnly")}</Banner>;

  return (
    <div className="flex flex-col gap-4">
      <PageHeader title={t("title")} subtitle={t("subtitle")}>
        <InviteDialog onDone={(row) => setNotice(t("invited", { email: row.email }))} />
      </PageHeader>
      <p className="text-small text-muted">{t("roles")}</p>
      {notice ? <Banner tone="info">{notice}</Banner> : null}
      <ListState
        pending={list.isPending}
        error={list.error}
        empty={list.data && !list.data.items.length ? t("empty") : null}
        onRetry={() => void list.refetch()}
      />
      {list.data?.items.length ? (
        <>
          <DataTable label={t("table")} busy={list.isFetching}>
            <thead>
              <tr>
                <Th>{t("columns.name")}</Th>
                <Th>{t("columns.email")}</Th>
                <Th>{t("columns.role")}</Th>
                <Th>{t("columns.status")}</Th>
                <Th>{t("columns.invitation")}</Th>
                <Th>
                  <span className="sr-only">{t("columns.actions")}</span>
                </Th>
              </tr>
            </thead>
            <tbody>
              {list.data.items.map((row) => (
                <StaffTableRow key={row.id} row={row} onNotice={setNotice} />
              ))}
            </tbody>
          </DataTable>
          <Pagination
            page={list.data.page}
            pageSize={list.data.page_size}
            total={list.data.total}
            href={(next) => (next > 1 ? `/admin/staff?page=${next}` : "/admin/staff")}
          />
        </>
      ) : null}
    </div>
  );
}

function StaffTableRow({ row, onNotice }: { row: StaffRow; onNotice: (text: string | null) => void }) {
  const t = useTranslations("admin.staff");
  const roles = useTranslations("admin.role");
  const date = useOrderDate();
  const api = useAccountsApi();
  const client = useQueryClient();
  const refusal = useRefusal();
  const selfNote = useId();
  const resend = useMutation({
    mutationFn: () => api.resendInvitation(row.id),
    onSuccess: () => {
      onNotice(t("resent", { email: row.email }));
      void client.invalidateQueries({ queryKey: STAFF_KEY });
    },
  });
  return (
    <tr>
      <Td>
        <span className="block font-medium">
          {row.full_name}
          {row.is_self ? <span className="ml-2 text-caption font-normal text-muted">{t("you")}</span> : null}
        </span>
        {row.phone ? <span className="block text-caption text-muted">{row.phone}</span> : null}
      </Td>
      <Td className="wrap-anywhere">{row.email}</Td>
      <Td>{roles(row.role)}</Td>
      <Td>
        <AccountStatusBadge status={row.status} />
        {row.status === "LOCKED" && row.locked_reason ? (
          <span className="mt-1 block text-caption text-muted">{row.locked_reason}</span>
        ) : null}
      </Td>
      <Td className="text-caption">
        {row.invitation ? (
          row.invitation.expired ? (
            <span className="text-warning">{t("invitationExpired")}</span>
          ) : (
            <span>{t("invitationUntil", { date: date(row.invitation.expires_at) })}</span>
          )
        ) : (
          <span className="text-muted">—</span>
        )}
      </Td>
      <Td>
        <div className="flex flex-wrap items-center justify-end gap-2">
          <EditDialog row={row} />
          {row.status === "INVITED" ? (
            <Button
              size="sm"
              variant="outline"
              disabled={resend.isPending}
              aria-busy={resend.isPending}
              aria-label={t("resendOf", { name: row.full_name })}
              onClick={() => resend.mutate()}
            >
              {t("resend")}
            </Button>
          ) : null}
          <LockToggle row={row} describedBy={row.is_self ? selfNote : undefined} />
        </div>
        {row.is_self ? (
          <p id={selfNote} className="mt-1 text-right text-caption text-muted">
            {t("selfNote")}
          </p>
        ) : null}
        {resend.error ? (
          <p role="alert" className="mt-1 text-right text-caption text-danger">
            {refusal(resend.error)}
          </p>
        ) : null}
      </Td>
    </tr>
  );
}

type InviteValues = { email: string; full_name: string; phone: string; role: StaffRole };
const EMPTY: InviteValues = { email: "", full_name: "", phone: "", role: "STAFF" };

/** "Mời nhân viên" (UC25.1, D3, D6). */
function InviteDialog({ onDone }: { onDone: (row: StaffRow) => void }) {
  const t = useTranslations("admin.staff");
  const a = useTranslations("admin");
  const roles = useTranslations("admin.role");
  const validation = useTranslations("auth.validation");
  const errors = useTranslations("errors");
  const api = useAccountsApi();
  const client = useQueryClient();
  const [open, setOpen] = useState(false);
  const [values, setValues] = useState<InviteValues>(EMPTY);
  const [invalid, setInvalid] = useState<FieldMessages<string>>({});
  const invite = useMutation({
    mutationFn: (body: InviteBody) => api.invite(body),
    onSuccess: (row) => {
      setOpen(false);
      onDone(row);
      void client.invalidateQueries({ queryKey: STAFF_KEY });
    },
  });

  function reset(next: boolean) {
    setOpen(next);
    if (!next) return;
    setValues(EMPTY);
    setInvalid({});
    invite.reset();
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    if (invite.isPending) return;
    const checked = check(inviteSchema, values);
    setInvalid(checked.errors ?? {});
    if (!checked.data) return;
    const { phone, ...rest } = checked.data;
    invite.mutate(phone ? { ...rest, phone } : rest);
  }

  const refused = refusedFields(invite.error, {
    email: "emailInvalid",
    full_name: "fullNameInvalid",
    phone: "phoneInvalid",
  });
  const wrong = { ...refused, ...invalid };
  const taken = invite.error instanceof ApiError && invite.error.code === "EMAIL_TAKEN";
  const generic = invite.error && !taken && !Object.keys(refused).length ? invite.error : null;
  const set = (field: keyof InviteValues) => (value: string) => setValues((current) => ({ ...current, [field]: value }));

  return (
    <>
      <Button onClick={() => reset(true)}>{t("invite")}</Button>
      <Modal open={open} onOpenChange={reset} title={t("inviteTitle")} description={t("inviteText")}>
        <form noValidate onSubmit={submit} className="flex flex-col gap-4">
          <TextField
            label={t("fields.email")}
            type="email"
            autoComplete="off"
            value={values.email}
            onChange={(event) => set("email")(event.target.value)}
            error={wrong.email ? validation(wrong.email) : taken ? t("emailTaken") : undefined}
          />
          <TextField
            label={t("fields.fullName")}
            autoComplete="off"
            value={values.full_name}
            onChange={(event) => set("full_name")(event.target.value)}
            error={wrong.full_name ? validation(wrong.full_name) : undefined}
          />
          <TextField
            label={t("fields.phone")}
            type="tel"
            autoComplete="off"
            value={values.phone}
            onChange={(event) => set("phone")(event.target.value)}
            help={t("fields.optional")}
            error={wrong.phone ? validation(wrong.phone) : undefined}
          />
          <SelectField label={t("fields.role")} value={values.role} onChange={(event) => set("role")(event.target.value)}>
            {STAFF_ROLES.map((role) => (
              <option key={role} value={role}>
                {roles(role)}
              </option>
            ))}
          </SelectField>
          {generic ? <Banner tone="danger">{errorMessage(errors, generic)}</Banner> : null}
          <div className="flex flex-wrap justify-end gap-3">
            <ModalClose asChild>
              <Button variant="outline">{a("close")}</Button>
            </ModalClose>
            <Button type="submit" disabled={invite.isPending} aria-busy={invite.isPending}>
              {t("inviteSubmit")}
            </Button>
          </div>
        </form>
      </Modal>
    </>
  );
}

type EditValues = { full_name: string; phone: string; role: StaffRole };
const editValues = (row: StaffRow): EditValues => ({ full_name: row.full_name, phone: row.phone ?? "", role: row.role });

/** "Sửa": the name, the phone and the role; the e-mail is read-only (D7). */
function EditDialog({ row }: { row: StaffRow }) {
  const t = useTranslations("admin.staff");
  const a = useTranslations("admin");
  const roles = useTranslations("admin.role");
  const validation = useTranslations("auth.validation");
  const api = useAccountsApi();
  const client = useQueryClient();
  const refusal = useRefusal();
  const [open, setOpen] = useState(false);
  const [values, setValues] = useState<EditValues>(() => editValues(row));
  const [invalid, setInvalid] = useState<FieldMessages<string>>({});
  const save = useMutation({
    mutationFn: (patch: StaffPatch) => api.updateStaff(row.id, patch),
    onSuccess: () => {
      setOpen(false);
      void client.invalidateQueries({ queryKey: STAFF_KEY });
    },
  });

  function reset(next: boolean) {
    setOpen(next);
    if (!next) return;
    setValues(editValues(row));
    setInvalid({});
    save.reset();
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    if (save.isPending) return;
    const checked = check(staffEditSchema, values);
    setInvalid(checked.errors ?? {});
    if (!checked.data) return;
    const patch: StaffPatch = {};
    if (checked.data.full_name !== row.full_name) patch.full_name = checked.data.full_name;
    if (checked.data.phone !== (row.phone ?? "")) patch.phone = checked.data.phone || null;
    if (checked.data.role !== row.role) patch.role = checked.data.role;
    if (!Object.keys(patch).length) {
      setOpen(false);
      return;
    }
    save.mutate(patch);
  }

  const refused = refusedFields(save.error, { full_name: "fullNameInvalid", phone: "phoneInvalid" });
  const wrong = { ...refused, ...invalid };
  const generic = save.error && !Object.keys(refused).length ? save.error : null;
  const roleChanged = values.role !== row.role;

  return (
    <>
      <Button size="sm" variant="outline" aria-label={t("editOf", { name: row.full_name })} onClick={() => reset(true)}>
        {t("edit")}
      </Button>
      <Modal open={open} onOpenChange={reset} title={t("editTitle")} description={row.email}>
        <form noValidate onSubmit={submit} className="flex flex-col gap-4">
          <TextField label={t("fields.email")} value={row.email} readOnly help={t("emailFixed")} />
          <TextField
            label={t("fields.fullName")}
            value={values.full_name}
            onChange={(event) => setValues({ ...values, full_name: event.target.value })}
            error={wrong.full_name ? validation(wrong.full_name) : undefined}
          />
          <TextField
            label={t("fields.phone")}
            type="tel"
            value={values.phone}
            onChange={(event) => setValues({ ...values, phone: event.target.value })}
            help={t("fields.optional")}
            error={wrong.phone ? validation(wrong.phone) : undefined}
          />
          <SelectField
            label={t("fields.role")}
            value={values.role}
            disabled={row.is_self}
            help={row.is_self ? t("selfRole") : roleChanged ? t("roleChange") : undefined}
            onChange={(event) => setValues({ ...values, role: event.target.value as StaffRole })}
          >
            {STAFF_ROLES.map((role) => (
              <option key={role} value={role}>
                {roles(role)}
              </option>
            ))}
          </SelectField>
          {generic ? <Banner tone="danger">{refusal(generic)}</Banner> : null}
          <div className="flex flex-wrap justify-end gap-3">
            <ModalClose asChild>
              <Button variant="outline">{a("close")}</Button>
            </ModalClose>
            <Button type="submit" disabled={save.isPending} aria-busy={save.isPending}>
              {t("save")}
            </Button>
          </div>
        </form>
      </Modal>
    </>
  );
}

/** "Khóa" with an optional reason, or "Mở khóa"; never on yourself (D4). */
function LockToggle({ row, describedBy }: { row: StaffRow; describedBy?: string }) {
  const t = useTranslations("admin.staff");
  const a = useTranslations("admin");
  const api = useAccountsApi();
  const client = useQueryClient();
  const refusal = useRefusal();
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState("");
  const locked = row.status === "LOCKED";
  const change = useMutation({
    mutationFn: () => (locked ? api.unlockStaff(row.id) : api.lockStaff(row.id, reason.trim() || undefined)),
    onSuccess: () => {
      setOpen(false);
      void client.invalidateQueries({ queryKey: STAFF_KEY });
    },
  });
  const label = t(locked ? "unlock" : "lock");
  const show = (next: boolean) => {
    setOpen(next);
    if (next) {
      setReason("");
      change.reset();
    }
  };
  const trigger = (
    <Button
      size="sm"
      variant={locked ? "outline" : "default"}
      disabled={row.is_self}
      aria-describedby={describedBy}
      aria-label={t(locked ? "unlockOf" : "lockOf", { name: row.full_name })}
      onClick={() => show(true)}
    >
      {label}
    </Button>
  );
  if (locked) {
    return (
      <>
        {trigger}
        <ConfirmDialog
          open={open}
          onOpenChange={show}
          title={t("unlockTitle")}
          description={t("unlockText", { name: row.full_name })}
          confirm={label}
          pending={change.isPending}
          error={change.error}
          errorText={change.error ? refusal(change.error) : null}
          onConfirm={() => change.mutate()}
        />
      </>
    );
  }
  return (
    <>
      {trigger}
      <Modal open={open} onOpenChange={show} title={t("lockTitle")} description={t("lockText", { name: row.full_name })}>
        <form
          noValidate
          onSubmit={(event) => {
            event.preventDefault();
            if (!change.isPending && [...reason.trim()].length <= REASON_MAX) change.mutate();
          }}
          className="flex flex-col gap-4"
        >
          <TextAreaField
            label={t("reason")}
            value={reason}
            rows={3}
            maxLength={REASON_MAX}
            help={t("reasonOptional")}
            onChange={(event) => setReason(event.target.value)}
          />
          {change.error ? <Banner tone="danger">{refusal(change.error)}</Banner> : null}
          <div className="flex flex-wrap justify-end gap-3">
            <ModalClose asChild>
              <Button variant="outline">{a("close")}</Button>
            </ModalClose>
            <Button type="submit" disabled={change.isPending} aria-busy={change.isPending}>
              {label}
            </Button>
          </div>
        </form>
      </Modal>
    </>
  );
}
