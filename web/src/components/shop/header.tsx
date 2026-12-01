import type { Category } from "@/lib/catalog/schemas";

import { AccountMenu } from "./account-menu";
import { CategoryBar, CategoryDrawer } from "./category-nav";
import { Logo } from "./logo";
import { Search } from "./search";

// The cart joins the header with its screens (roadmap C4).
export function Header({
  categories,
  showTryOn,
}: {
  categories: Category[];
  showTryOn: boolean;
}) {
  return (
    <header className="border-b border-border">
      <div className="container-page grid h-14 grid-cols-[1fr_auto_1fr] items-center xl:flex xl:h-16 xl:gap-4">
        <CategoryDrawer categories={categories} className="-ml-2 xl:hidden" />
        <Logo />
        <CategoryBar categories={categories} className="hidden xl:block xl:flex-1" />
        <div className="-mr-2 flex items-center justify-end">
          <Search categories={categories} showTryOn={showTryOn} />
          <AccountMenu />
        </div>
      </div>
    </header>
  );
}
