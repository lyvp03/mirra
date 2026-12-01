"use client";

import { useEffect } from "react";

import { CatalogError } from "@/components/shop/catalog-error";

/** Anything unforeseen on a shop page, e.g. an answer that does not fit the contract. */
export default function ShopError({ error, retry }: { error: unknown; retry: () => void }) {
  useEffect(() => console.error(error), [error]);
  return <CatalogError code="INTERNAL_ERROR" onRetry={retry} />;
}
