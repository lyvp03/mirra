"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Search as SearchIcon, X } from "lucide-react";
import { useRouter } from "next/navigation";
import { useTranslations } from "next-intl";
import { Dialog } from "radix-ui";
import { useEffect, useRef, useState, type FormEvent } from "react";

import { AskMirra } from "@/components/chat/ask-mirra";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { errorMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth/context";
import { useChat } from "@/lib/chat/context";
import { apiQuery, listHref, NO_FILTERS } from "@/lib/catalog/filters";
import {
  clearRecentSearches,
  readRecentSearches,
  saveRecentSearch,
} from "@/lib/catalog/recent-searches";
import { productPageSchema, type Category } from "@/lib/catalog/schemas";
import { useCloseOnBack } from "@/lib/use-close-on-back";

import { CatalogLink } from "./catalog-link";
import { Logo } from "./logo";
import { ProductGrid } from "./product-grid";

const PREVIEW_SIZE = 8;
/** Shorter words match too much to be worth a request. */
const SHORTEST = 2;
const TYPING_PAUSE_MS = 300;

const HEADING = "mb-3 text-caption font-semibold tracking-wider uppercase";

/** `value`, once it has stopped changing for a moment. */
function useSettled(value: string): string {
  const [settled, setSettled] = useState(value);
  useEffect(() => {
    const timer = setTimeout(() => setSettled(value), TYPING_PAUSE_MS);
    return () => clearTimeout(timer);
  }, [value]);
  return settled;
}

/** Screen S03: the header entry and the search overlay behind it. */
export function Search({
  categories,
  showTryOn,
}: {
  categories: Category[];
  showTryOn: boolean;
}) {
  const t = useTranslations("search");
  const [open, setOpen] = useState(false);
  const [initial, setInitial] = useState("");
  useCloseOnBack(() => setOpen(false));
  const chat = useChat();
  const asking = useRef(false); // the chat opens once the overlay is gone
  return (
    <Dialog.Root
      open={open}
      onOpenChange={(next) => {
        // Searching again starts from the words on the page.
        if (next) {
          const here = window.location;
          setInitial(
            here.pathname === "/products" ? (new URLSearchParams(here.search).get("q") ?? "") : "",
          );
        }
        setOpen(next);
      }}
    >
      <Dialog.Trigger asChild>
        <button
          type="button"
          className="flex size-11 items-center justify-center hover:bg-surface min-[90rem]:h-10 min-[90rem]:w-48 min-[90rem]:justify-start min-[90rem]:gap-2 min-[90rem]:border-b min-[90rem]:border-foreground min-[90rem]:text-caption min-[90rem]:hover:bg-background"
        >
          <SearchIcon aria-hidden className="size-5 min-[90rem]:size-4" />
          <span className="sr-only min-[90rem]:not-sr-only">{t("open")}</span>
        </button>
      </Dialog.Trigger>
      <Dialog.Portal>
        <Dialog.Content
          aria-describedby={undefined}
          onCloseAutoFocus={(event) => {
            if (!asking.current) return; // back to the button, as usual
            asking.current = false;
            event.preventDefault();
            chat.open(null);
          }}
          className="fixed inset-0 z-30 overflow-y-auto overscroll-contain bg-background"
        >
          <Dialog.Title className="sr-only">{t("title")}</Dialog.Title>
          <SearchPanel
            initial={initial}
            categories={categories}
            showTryOn={showTryOn}
            onDone={() => setOpen(false)}
            onAsk={() => {
              asking.current = true;
              setOpen(false);
            }}
          />
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

function SearchPanel({
  initial,
  categories,
  showTryOn,
  onDone,
  onAsk,
}: {
  initial: string;
  categories: Category[];
  showTryOn: boolean;
  onDone: () => void;
  /** Leaves the overlay for the assistant. */
  onAsk: () => void;
}) {
  const t = useTranslations("search");
  const router = useRouter();
  const input = useRef<HTMLInputElement>(null);
  const [text, setText] = useState(initial);
  const [recent, setRecent] = useState(readRecentSearches);
  const q = text.trim();
  const settled = useSettled(q);

  const go = (words: string) => {
    setRecent(saveRecentSearch(words));
    onDone();
    router.push(listHref({ q: words }));
  };
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (q) go(q);
  };
  // A link inside the overlay leaves it; the words that led there are worth keeping.
  const leave = () => {
    if (q.length >= SHORTEST) saveRecentSearch(q);
    onDone();
  };

  return (
    <div className="container-page pt-3 pb-12">
      <div className="flex flex-wrap items-center gap-x-6 gap-y-2 md:flex-nowrap">
        <span className="mr-auto md:mr-0" onClick={onDone}>
          <Logo />
        </span>
        <form
          role="search"
          onSubmit={submit}
          className="order-last flex w-full items-center gap-3 border-b border-foreground focus-within:border-b-2 md:order-none md:flex-1"
        >
          <SearchIcon aria-hidden className="size-4 shrink-0" />
          <input
            ref={input}
            type="search"
            autoFocus
            aria-label={t("field")}
            placeholder={t("placeholder")}
            maxLength={100}
            value={text}
            onChange={(event) => setText(event.target.value)}
            enterKeyHint="search"
            className="h-11 min-w-0 flex-1 bg-transparent text-subtitle outline-none [&::-webkit-search-cancel-button]:hidden"
          />
          {text ? (
            <Button
              variant="link"
              size="sm"
              className="px-1 text-foreground underline"
              onClick={() => {
                setText("");
                input.current?.focus();
              }}
            >
              {t("clear")}
            </Button>
          ) : null}
        </form>
        <Dialog.Close asChild>
          <Button variant="ghost" size="icon" aria-label={t("close")}>
            <X aria-hidden className="size-5" />
          </Button>
        </Dialog.Close>
      </div>

      <div className="mt-6 grid gap-8 md:grid-cols-[17.5rem_minmax(0,1fr)] md:gap-12">
        <div className="order-last flex flex-col gap-6 md:order-none">
          {recent.length ? (
            <section aria-label={t("recent")}>
              <h2 className={HEADING}>{t("recent")}</h2>
              <ul className="flex flex-wrap gap-2">
                {recent.map((words) => (
                  <li key={words} className="max-w-full min-w-0">
                    <Button
                      variant="outline"
                      size="sm"
                      className="h-auto min-h-9 max-w-full border-border py-1.5 font-normal wrap-anywhere whitespace-normal"
                      onClick={() => go(words)}
                    >
                      {words}
                    </Button>
                  </li>
                ))}
              </ul>
              <Button
                variant="link"
                size="sm"
                className="mt-1 px-0 text-muted underline"
                onClick={() => {
                  setRecent(clearRecentSearches());
                  input.current?.focus();
                }}
              >
                {t("clearRecent")}
              </Button>
            </section>
          ) : null}
          {categories.length ? (
            <nav aria-label={t("categories")}>
              <h2 className={HEADING}>{t("categories")}</h2>
              <ul>
                {categories.map((category) => (
                  <li key={category.slug}>
                    <CatalogLink
                      href={listHref({ categories: [category.slug] })}
                      onClick={onDone}
                      className="inline-block py-1.5 text-small underline-offset-4 hover:underline"
                    >
                      {category.name}
                    </CatalogLink>
                  </li>
                ))}
              </ul>
            </nav>
          ) : null}
        </div>
        <div className="min-w-0">
          {q.length >= SHORTEST ? (
            // While the typing goes on, the results of the last pause stay.
            <Preview
              q={settled.length >= SHORTEST ? settled : q}
              ready={settled.length >= SHORTEST}
              showTryOn={showTryOn}
              onLeave={leave}
              onAsk={() => {
                leave();
                onAsk();
              }}
            />
          ) : (
            <p className="text-small text-muted">{t("hint")}</p>
          )}
        </div>
      </div>
    </div>
  );
}

function Preview({
  q,
  ready,
  showTryOn,
  onLeave,
  onAsk,
}: {
  q: string;
  ready: boolean;
  showTryOn: boolean;
  onLeave: () => void;
  onAsk: () => void;
}) {
  const t = useTranslations("search");
  const errors = useTranslations("errors");
  const retry = useTranslations("catalog");
  const { coreApi } = useAuth();
  const results = useQuery({
    queryKey: ["catalog", "search", q],
    queryFn: async ({ signal }) => {
      const query = apiQuery({ ...NO_FILTERS, q }, 1, PREVIEW_SIZE);
      const page = await coreApi.request(`/products?${query}`, {
        schema: productPageSchema,
        signal,
      });
      return { q, ...page };
    },
    enabled: ready,
    placeholderData: keepPreviousData,
    retry: false,
  });

  if (results.isError) {
    return (
      <div role="alert" className="bg-danger-soft px-4 py-3 text-small text-danger">
        <p>{errorMessage(errors, results.error)}</p>
        <Button
          variant="link"
          size="inline"
          className="mt-1 text-danger underline"
          onClick={() => void results.refetch()}
        >
          {retry("retry")}
        </Button>
      </div>
    );
  }
  const data = results.data;
  if (!data) {
    return (
      <div className="grid grid-cols-2 gap-x-2 gap-y-6 lg:grid-cols-4">
        <p role="status" className="sr-only">
          {t("searching")}
        </p>
        {Array.from({ length: 4 }, (_, index) => (
          <Skeleton key={index} className="aspect-product" />
        ))}
      </div>
    );
  }
  return (
    <section onClick={(event) => (event.target as Element).closest("a") && onLeave()}>
      <div className="mb-4 flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
        <h2 role="status" className="min-w-0 text-subtitle wrap-anywhere">
          {t("results", { count: data.total, q: data.q })}
        </h2>
        {data.total ? (
          <CatalogLink
            href={listHref({ q: data.q })}
            className="py-1 text-small underline underline-offset-4"
          >
            {t("viewAll")}
          </CatalogLink>
        ) : null}
      </div>
      {data.total ? (
        <ProductGrid
          products={data.items}
          showTryOn={showTryOn}
          heading="h3"
          className="lg:grid-cols-4"
        />
      ) : (
        <>
          <p className="border border-border p-4 text-small text-muted">{t("none")}</p>
          <AskMirra text={t("ask")} onAsk={onAsk} className="mt-3" />
        </>
      )}
    </section>
  );
}
