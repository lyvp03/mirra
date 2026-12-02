import { useTranslations } from "next-intl";

import { Skeleton } from "@/components/ui/skeleton";

/** The list while the server reads it. */
export default function ProductsLoading() {
  const t = useTranslations("catalog");
  return (
    <div className="pt-3 pb-4">
      <p role="status" className="sr-only">
        {t("loading")}
      </p>
      <Skeleton className="h-4 w-40" />
      <Skeleton className="my-4 h-9 w-64 max-w-full" />
      <Skeleton className="h-16 md:h-14" />
      <div className="grid grid-cols-2 gap-x-2 gap-y-6 pt-4 md:grid-cols-3 lg:grid-cols-4 page-xl:grid-cols-6">
        {Array.from({ length: 12 }, (_, index) => (
          <div key={index}>
            <Skeleton className="aspect-product" />
            <Skeleton className="mt-2.5 h-4 w-3/4" />
            <Skeleton className="mt-2 h-4 w-1/3" />
          </div>
        ))}
      </div>
    </div>
  );
}
