"use client";

import { Menu } from "lucide-react";
import { useTranslations } from "next-intl";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Drawer } from "@/components/ui/drawer";
import { listHref } from "@/lib/catalog/filters";
import { categoryMenu } from "@/lib/catalog/menu";
import type { Category } from "@/lib/catalog/schemas";
import { cn } from "@/lib/utils";

import { CatalogLink } from "./catalog-link";

type Item = { key: string; label: string; href: string; sale?: boolean; children?: Item[] };

/** The header menu: new products, the categories ("Áo" for the tops) and the sale. */
function useItems(categories: Category[]): Item[] {
  const t = useTranslations("shop.nav");
  const own = ({ slug, name }: Category): Item => ({
    key: slug,
    label: name,
    href: listHref({ categories: [slug] }),
  });
  return [
    { key: "new", label: t("new"), href: "/products" },
    ...categoryMenu(categories).map((entry) =>
      entry.kind === "category"
        ? own(entry.category)
        : {
            key: "tops",
            label: t("tops"),
            href: listHref({ categories: entry.slugs }),
            children: entry.categories.map(own),
          },
    ),
    { key: "sale", label: t("sale"), href: listHref({ onSale: true }), sale: true },
  ];
}

/** Across the header on wide screens. */
export function CategoryBar({
  categories,
  className,
}: {
  categories: Category[];
  className?: string;
}) {
  const t = useTranslations("shop.nav");
  const items = useItems(categories);
  return (
    <nav aria-label={t("label")} className={className}>
      <ul className="flex items-center justify-center gap-x-1 min-[90rem]:gap-x-4">
        {items.map((item) => (
          <li key={item.key}>
            <CatalogLink
              href={item.href}
              className={cn(
                "block px-1.5 py-3 text-small whitespace-nowrap underline-offset-8 hover:underline",
                item.sale && "text-sale",
              )}
            >
              {item.label}
            </CatalogLink>
          </li>
        ))}
      </ul>
    </nav>
  );
}

/** The same menu behind a button, where the header has no room for it. */
export function CategoryDrawer({
  categories,
  className,
}: {
  categories: Category[];
  className?: string;
}) {
  const t = useTranslations("shop.nav");
  const items = useItems(categories);
  const [open, setOpen] = useState(false);

  const link = (item: Item, nested = false) => (
    <CatalogLink
      href={item.href}
      onClick={() => setOpen(false)}
      className={cn(
        "flex min-h-11 items-center underline-offset-4 hover:underline",
        nested && "pl-4 text-small text-muted",
        item.sale && "text-sale",
      )}
    >
      {item.label}
    </CatalogLink>
  );
  return (
    <div className={className}>
      <Button
        variant="ghost"
        size="icon"
        aria-label={t("open")}
        aria-haspopup="dialog"
        aria-expanded={open}
        onClick={() => setOpen(true)}
      >
        <Menu aria-hidden className="size-5" />
      </Button>
      <Drawer open={open} onOpenChange={setOpen} title={t("label")}>
        <nav aria-label={t("label")}>
          <ul>
            {items.map((item) => (
              <li key={item.key} className="border-b border-border">
                {link(item)}
                {item.children ? (
                  <ul className="pb-2">
                    {item.children.map((child) => (
                      <li key={child.key}>{link(child, true)}</li>
                    ))}
                  </ul>
                ) : null}
              </li>
            ))}
          </ul>
        </nav>
      </Drawer>
    </div>
  );
}
