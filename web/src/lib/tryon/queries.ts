"use client";

// The try-on data the screens share, kept per account. Signed addresses live 15 minutes: they
// are read again after 10 and when the window comes back (plan C10 rule 17).
import { useQueries, useQuery } from "@tanstack/react-query";

import { useAuth, useSession } from "@/lib/auth/context";
import { productQuery } from "@/lib/cart/context";
import { compareSizes, sameColor } from "@/lib/catalog/format";
import type { ProductDetail } from "@/lib/catalog/schemas";

import { useTryOnApi } from "./api";
import type { TryOnItem } from "./context";

export const SIGNED_STALE_MS = 10 * 60_000;

export const tryOnKey = (user: string | null | undefined, ...rest: unknown[]) => [
  "tryon",
  user ?? "",
  ...rest,
];

export function useConsent() {
  const api = useTryOnApi();
  const { user } = useSession();
  return useQuery({
    queryKey: tryOnKey(user?.id, "consent"),
    queryFn: () => api.getConsent(),
    staleTime: 60_000,
    retry: false,
  });
}

export function usePhotos(enabled = true) {
  const api = useTryOnApi();
  const { user } = useSession();
  return useQuery({
    queryKey: tryOnKey(user?.id, "photos"),
    queryFn: () => api.listPhotos(),
    staleTime: SIGNED_STALE_MS,
    refetchOnWindowFocus: true,
    enabled,
    retry: false,
  });
}

export function useQuota(enabled = true) {
  const api = useTryOnApi();
  const { user } = useSession();
  return useQuery({
    queryKey: tryOnKey(user?.id, "quota"),
    queryFn: () => api.getQuota(),
    staleTime: 30_000,
    enabled,
    retry: false,
  });
}

export function useWebcamAvailability(enabled = true) {
  const api = useTryOnApi();
  const { user } = useSession();
  return useQuery({
    queryKey: tryOnKey(user?.id, "webcam"),
    queryFn: () => api.webcamAvailability(),
    staleTime: 30_000,
    enabled,
    retry: false,
  });
}

/** A garment of the box: its product, the colours it can be tried on in, the colour shown. */
export type Garment = {
  product: ProductDetail;
  /** Colours with a reference photo (ADR 0003): the flat lay, or a photo for every colour. */
  colors: string[];
  /** The colour to open on (D5: the first one when the request names none). */
  initial: string | null;
};

/** The colours of `product` that have a photo to try on from. */
export function tryOnColors(product: ProductDetail): string[] {
  const colors = [...new Set(product.variants.map((variant) => variant.color))];
  return colors.filter((color) =>
    product.images.some((image) => image.color === null || image.color === color),
  );
}

/** The variant a colour is tried on with: the first by size (plan C10 rule 2). */
export function canonicalVariant(product: ProductDetail, color: string): string | null {
  const own = product.variants
    .filter((variant) => variant.color === color)
    .sort((a, b) => compareSizes(a.size, b.size));
  return own[0]?.id ?? null;
}

export function useGarments(items: TryOnItem[]) {
  const { coreApi } = useAuth();
  const queries = useQueries({
    queries: items.map((item) => productQuery(coreApi, item.slug)),
  });
  const pending = queries.some((query) => query.isPending);
  const error = queries.find((query) => query.error)?.error ?? null;
  const garments: Garment[] = pending || error
    ? []
    : queries.map((query, index) => {
        const product = query.data!;
        const colors = tryOnColors(product);
        const item = items[index];
        const ofVariant = product.variants.find((variant) => variant.id === item.variantId)?.color;
        const wanted = ofVariant ?? item.color ?? null;
        const initial =
          (wanted ? colors.find((color) => sameColor(color, wanted)) : undefined) ??
          colors[0] ??
          null;
        return { product, colors, initial };
      });
  return { pending, error, garments, refetch: () => queries.forEach((query) => query.refetch()) };
}
