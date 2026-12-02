import { Minus, Plus } from "lucide-react";
import { useTranslations } from "next-intl";

import { AskMirra } from "@/components/chat/ask-mirra";
import type { Faq } from "@/lib/faqs/schemas";

import { Breadcrumb } from "./breadcrumb";

// The sections of the page, in order. The footer links to `#policies`.
const SECTIONS = [
  { kind: "FAQ", id: "questions" },
  { kind: "POLICY", id: "policies" },
] as const;

/**
 * Screen S25: the questions and the policies. The database has no topics (ADR 0017), so the
 * two kinds are the sections. The browser's own disclosures: they work before any script and a
 * search of the page finds what is in them.
 */
export function FaqList({ items }: { items: Faq[] }) {
  const t = useTranslations("faq");
  const catalog = useTranslations("catalog");
  const sections = SECTIONS.map((section) => ({
    ...section,
    entries: items.filter((item) => item.kind === section.kind),
  })).filter((section) => section.entries.length);

  return (
    <div className="pt-3 pb-12">
      <Breadcrumb crumbs={[{ label: catalog("home"), href: "/" }, { label: t("crumb") }]} />
      <h1 className="py-4 text-title-mobile md:py-6 md:text-title">{t("title")}</h1>
      <div className="grid gap-8 md:grid-cols-[13.75rem_minmax(0,1fr)] md:items-start md:gap-12">
        <nav aria-label={t("sections")} className="md:sticky md:top-4">
          <ul className="flex flex-wrap gap-x-2 md:flex-col">
            {sections.map(({ kind, id }) => (
              <li key={id}>
                <a href={`#${id}`} className="block px-3 py-2 text-small hover:bg-surface">
                  {t(`kinds.${kind}`)}
                </a>
              </li>
            ))}
          </ul>
        </nav>
        <div className="flex max-w-190 min-w-0 flex-col gap-8">
          {sections.length ? null : <p className="text-muted">{t("empty")}</p>}
          {sections.map(({ kind, id, entries }, section) => (
            <section key={id} id={id} aria-labelledby={`${id}-title`} className="scroll-mt-4">
              <h2 id={`${id}-title`} className="mb-2 text-subtitle">
                {t(`kinds.${kind}`)}
              </h2>
              <div className="border-t border-border">
                {entries.map((entry, index) => (
                  <details
                    key={entry.id}
                    open={section === 0 && index === 0}
                    className="group border-b border-border"
                  >
                    <summary className="flex min-h-12 cursor-pointer list-none items-center justify-between gap-3 py-2 [&::-webkit-details-marker]:hidden">
                      <span className="min-w-0 wrap-anywhere">{entry.question}</span>
                      <Plus aria-hidden className="size-4 shrink-0 group-open:hidden" />
                      <Minus aria-hidden className="hidden size-4 shrink-0 group-open:block" />
                    </summary>
                    <p className="pb-3 text-small wrap-anywhere whitespace-pre-line text-muted">
                      {entry.answer}
                    </p>
                  </details>
                ))}
              </div>
            </section>
          ))}
          <AskMirra text={t("ask")} />
        </div>
      </div>
    </div>
  );
}
