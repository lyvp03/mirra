import { CartButton } from "@/components/cart/cart-button";
import type { Category } from "@/lib/catalog/schemas";
import type { FreeRule } from "@/lib/catalog/settings";

import { AccountMenu } from "./account-menu";
import { CategoryBar, CategoryDrawer } from "./category-nav";
import { Logo } from "./logo";
import { Search } from "./search";

export function Header({
  categories,
  showTryOn,
  freeRules = null,
}: {
  categories: Category[];
  showTryOn: boolean;
  /** For the mini-cart's free-delivery line; `null`: unknown. */
  freeRules?: FreeRule[] | null;
}) {
  return (
    <header className="border-b border-border">
      <div className="container-page grid h-14 grid-cols-[1fr_auto_1fr] items-center page-xl:flex page-xl:h-16 page-xl:gap-4">
        <CategoryDrawer categories={categories} className="-ml-2 page-xl:hidden" />
        <Logo />
        <CategoryBar categories={categories} className="hidden page-xl:block page-xl:flex-1" />
        <div className="-mr-2 flex items-center justify-end">
          <Search categories={categories} showTryOn={showTryOn} />
          <AccountMenu />
          <CartButton freeRules={freeRules} />
        </div>
      </div>
    </header>
  );
}
