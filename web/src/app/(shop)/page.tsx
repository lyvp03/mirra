import { getTranslations } from "next-intl/server";

import { CatalogError } from "@/components/shop/catalog-error";
import { Hero } from "@/components/shop/hero";
import { CategoryBanner, ProductRow } from "@/components/shop/home";
import { ApiError } from "@/lib/api";
import { getHome, type HomeRow } from "@/lib/catalog/home";

// Screen S01.
export default async function HomePage() {
  let home: Awaited<ReturnType<typeof getHome>>;
  try {
    home = await getHome();
  } catch (error) {
    if (!(error instanceof ApiError)) throw error;
    return <CatalogError code={error.code} />;
  }
  const t = await getTranslations("home");
  const showTryOn = home.settings.tryOnEnabled;
  const row = ({ key, name, slugs, products }: HomeRow) => (
    <ProductRow
      key={key}
      title={name ?? t("tops")}
      slugs={slugs}
      products={products}
      showTryOn={showTryOn}
    />
  );
  return (
    <div className="flex flex-col gap-12 pb-4 md:gap-16">
      <Hero />
      {home.latest.length ? (
        <ProductRow
          title={t("new")}
          slugs={[]}
          products={home.latest}
          showTryOn={showTryOn}
          isNew
        />
      ) : (
        <p className="text-center text-muted">{t("empty")}</p>
      )}
      {home.above.map(row)}
      {home.banners.length ? (
        <div className="grid gap-4 md:grid-cols-2">
          {home.banners.map((banner) => (
            <CategoryBanner key={banner.key} row={banner} />
          ))}
        </div>
      ) : null}
      {home.below.map(row)}
    </div>
  );
}
