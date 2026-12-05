"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import { useId, useState, type FormEvent } from "react";

import { useOrderDate } from "@/components/orders/order-detail-view";
import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { Modal, ModalClose } from "@/components/ui/modal";
import { Switch } from "@/components/ui/switch";
import { TextField } from "@/components/ui/text-field";
import {
  ANSWER_MAX,
  FAQ_KINDS,
  faqFormSchema,
  FAQS_KEY,
  QUESTION_MAX,
  useAdminFaqs,
  useFaqApi,
  type AdminFaq,
  type FaqBody,
  type FaqKind,
  type FaqPatch,
  type FaqValidationKey,
} from "@/lib/admin/faqs";
import { ApiError, errorMessage } from "@/lib/api";
import { check } from "@/lib/auth/forms";

import { ConfirmDialog, SelectField, TextAreaField } from "./fields";
import { DataTable, FilterTabs, ListState, PageHeader, Td, Th } from "./table";

/** `/admin/faqs?kind=POLICY`; the FAQs are the default tab. */
export const faqsHref = (kind: FaqKind) => (kind === "FAQ" ? "/admin/faqs" : `/admin/faqs?kind=${kind}`);

/**
 * Screen A07 (UC21; plan C8 D1): the FAQs and the policies the FAQ page shows and the assistant
 * answers from, each shown or hidden, written, edited and deleted on the C3 routes.
 */
export function FaqsScreen({ kind }: { kind: FaqKind }) {
  const t = useTranslations("admin.faqs");
  const errors = useTranslations("errors");
  const list = useAdminFaqs(kind);
  const api = useFaqApi();
  const client = useQueryClient();
  const date = useOrderDate();
  const [dialog, setDialog] = useState<{ faq: AdminFaq | null } | null>(null);
  const [deleting, setDeleting] = useState<AdminFaq | null>(null);
  const [done, setDone] = useState<string | null>(null);
  const refresh = () => void client.invalidateQueries({ queryKey: FAQS_KEY });
  const toggle = useMutation({
    mutationFn: ({ faq, active }: { faq: AdminFaq; active: boolean }) => api.update(faq.id, { active }),
    onSuccess: (faq) => {
      setDone(faq.active ? t("shown", { question: faq.question }) : t("hidden", { question: faq.question }));
      refresh();
    },
  });
  const remove = useMutation({
    mutationFn: (faq: AdminFaq) => api.remove(faq.id),
    onSuccess: (_answer, faq) => {
      setDeleting(null);
      setDone(t("deleted", { question: faq.question }));
      refresh();
    },
  });
  const tabs = FAQ_KINDS.map((value) => ({ value, label: t(`kinds.${value}`), href: faqsHref(value) }));
  return (
    <div className="flex flex-col gap-4">
      <PageHeader title={t("title")} subtitle={t("subtitle")}>
        <Button
          onClick={() => {
            setDone(null);
            setDialog({ faq: null });
          }}
        >
          {t("add")}
        </Button>
      </PageHeader>
      <FilterTabs label={t("tabs")} tabs={tabs} current={kind} />
      {done ? <Banner tone="info">{done}</Banner> : null}
      {toggle.error ? <Banner tone="danger">{errorMessage(errors, toggle.error)}</Banner> : null}
      <ListState
        pending={list.isPending}
        error={list.error}
        empty={list.data && list.data.length === 0 ? t("empty") : null}
        onRetry={() => void list.refetch()}
      />
      {list.data?.length ? (
        <DataTable label={t("table")} busy={list.isFetching}>
          <thead>
            <tr>
              <Th className="w-1/4">{t("columns.question")}</Th>
              <Th>{t("columns.answer")}</Th>
              <Th>{t("columns.active")}</Th>
              <Th>{t("columns.updated")}</Th>
              <Th>
                <span className="sr-only">{t("columns.actions")}</span>
              </Th>
            </tr>
          </thead>
          <tbody>
            {list.data.map((faq) => (
              <tr key={faq.id} className="hover:bg-surface/60">
                <Td className="font-medium">{faq.question}</Td>
                <Td>
                  <p className="line-clamp-3 whitespace-pre-line text-muted">{faq.answer}</p>
                </Td>
                <Td>
                  <Switch
                    checked={faq.active}
                    disabled={toggle.isPending}
                    aria-label={t("activeOf", { question: faq.question })}
                    onCheckedChange={(active) => {
                      setDone(null);
                      toggle.mutate({ faq, active });
                    }}
                  />
                </Td>
                <Td className="whitespace-nowrap">{date(faq.updated_at)}</Td>
                <Td className="text-right whitespace-nowrap">
                  <span className="inline-flex gap-2">
                    <Button
                      size="sm"
                      variant="outline"
                      aria-label={t("editOf", { question: faq.question })}
                      onClick={() => {
                        setDone(null);
                        setDialog({ faq });
                      }}
                    >
                      {t("edit")}
                    </Button>
                    <Button
                      size="sm"
                      variant="ghost"
                      aria-label={t("deleteOf", { question: faq.question })}
                      onClick={() => {
                        setDone(null);
                        remove.reset();
                        setDeleting(faq);
                      }}
                    >
                      {t("delete")}
                    </Button>
                  </span>
                </Td>
              </tr>
            ))}
          </tbody>
        </DataTable>
      ) : null}
      {dialog ? (
        <FaqDialog
          faq={dialog.faq}
          kind={kind}
          onClose={() => setDialog(null)}
          onSaved={(faq) => {
            setDialog(null);
            setDone(t("saved", { question: faq.question }));
            refresh();
          }}
        />
      ) : null}
      <ConfirmDialog
        open={deleting !== null}
        onOpenChange={(open) => {
          if (!open) setDeleting(null);
        }}
        title={t("deleteTitle")}
        description={deleting ? t("deleteText", { question: deleting.question }) : ""}
        confirm={remove.isPending ? t("deleting") : t("deleteConfirm")}
        pending={remove.isPending}
        error={remove.error}
        onConfirm={() => deleting && remove.mutate(deleting)}
      />
    </div>
  );
}

type Field = "question" | "answer";
type Invalid = Partial<Record<Field, FaqValidationKey>>;

/** `POST /admin/faqs`, or `PATCH /admin/faqs/{id}` with what changed. */
function FaqDialog({
  faq,
  kind,
  onClose,
  onSaved,
}: {
  faq: AdminFaq | null;
  /** The tab a new entry starts in. */
  kind: FaqKind;
  onClose: () => void;
  onSaved: (faq: AdminFaq) => void;
}) {
  const t = useTranslations("admin.faqs");
  const a = useTranslations("admin");
  const v = useTranslations("admin.faqs.validation");
  const errors = useTranslations("errors");
  const api = useFaqApi();
  const id = useId();
  const [values, setValues] = useState<FaqBody>({
    question: faq?.question ?? "",
    answer: faq?.answer ?? "",
    kind: faq?.kind ?? kind,
    active: faq?.active ?? true,
  });
  const [own, setOwn] = useState<Invalid>({});
  const save = useMutation({
    mutationFn: (body: FaqBody | FaqPatch) => (faq ? api.update(faq.id, body) : api.create(body as FaqBody)),
    onSuccess: onSaved,
  });
  const server: Invalid = {};
  if (save.error instanceof ApiError && save.error.code === "VALIDATION_ERROR") {
    for (const { field } of save.error.fieldErrors) {
      const name = field.replace(/^body\./, "");
      if (name === "question") server.question = "questionRequired";
      if (name === "answer") server.answer = "answerRequired";
    }
  }
  const invalid = Object.keys(server).length ? server : own;
  const generic = save.error && !Object.keys(server).length ? save.error : null;

  function submit(event: FormEvent) {
    event.preventDefault();
    if (save.isPending) return;
    const checked = check(faqFormSchema, values);
    setOwn((checked.errors ?? {}) as Invalid);
    if (!checked.data) return;
    const next: FaqBody = { ...values, ...checked.data };
    if (!faq) {
      save.mutate(next);
      return;
    }
    const body: FaqPatch = {};
    if (next.question !== faq.question) body.question = next.question;
    if (next.answer !== faq.answer) body.answer = next.answer;
    if (next.kind !== faq.kind) body.kind = next.kind;
    if (next.active !== faq.active) body.active = next.active;
    if (Object.keys(body).length) save.mutate(body);
    else onClose();
  }

  return (
    <Modal
      open
      wide
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
      title={faq ? t("editTitle") : t("addTitle")}
    >
      <form noValidate onSubmit={submit} className="flex flex-col gap-4">
        <SelectField
          label={t("kind")}
          value={values.kind}
          onChange={(event) => setValues((current) => ({ ...current, kind: event.target.value as FaqKind }))}
        >
          {FAQ_KINDS.map((option) => (
            <option key={option} value={option}>
              {t(`kinds.${option}`)}
            </option>
          ))}
        </SelectField>
        <TextField
          label={t("question")}
          value={values.question}
          maxLength={QUESTION_MAX}
          autoComplete="off"
          onChange={(event) => setValues((current) => ({ ...current, question: event.target.value }))}
          error={invalid.question ? v(invalid.question) : undefined}
        />
        <TextAreaField
          label={t("answer")}
          value={values.answer}
          rows={8}
          maxLength={ANSWER_MAX}
          onChange={(event) => setValues((current) => ({ ...current, answer: event.target.value }))}
          error={invalid.answer ? v(invalid.answer) : undefined}
        />
        <div className="flex flex-col gap-1">
          <label htmlFor={`${id}-active`} className="flex cursor-pointer items-start gap-2 text-small">
            <input
              id={`${id}-active`}
              type="checkbox"
              checked={values.active}
              aria-describedby={`${id}-active-help`}
              onChange={(event) => setValues((current) => ({ ...current, active: event.target.checked }))}
              className="mt-0.5 size-4 shrink-0 accent-foreground"
            />
            <span>{t("active")}</span>
          </label>
          <p id={`${id}-active-help`} className="text-caption text-muted">
            {t("activeHelp")}
          </p>
        </div>
        {generic ? <Banner tone="danger">{errorMessage(errors, generic)}</Banner> : null}
        <div className="flex flex-wrap justify-end gap-3">
          <ModalClose asChild>
            <Button variant="outline">{a("close")}</Button>
          </ModalClose>
          <Button type="submit" disabled={save.isPending} aria-busy={save.isPending}>
            {save.isPending ? t("saving") : t("save")}
          </Button>
        </div>
      </form>
    </Modal>
  );
}
