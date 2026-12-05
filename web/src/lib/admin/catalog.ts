"use client";

// The product routes of core-api for the staff (B5 3-3, 3-4; plan C8 section 2) and the product
// draft of ai-service (B5 4-1), with the queries A03 and A04 read them with. Every call carries
// the session; core checks the role again (B5 2-6): a Staff member sending a price gets 403.
import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo } from "react";

import { aiApi as appAiApi } from "@/lib/api";
import type { ApiClient } from "@/lib/api/client";
import { ApiError } from "@/lib/api/errors";
import { useAuth, useSession } from "@/lib/auth/context";
import { categoryListSchema, type Category } from "@/lib/catalog/schemas";

import { ADMIN_KEY, PAGE_SIZE, retry } from "./api";
import {
  adminImageSchema,
  adminProductPageSchema,
  adminProductSchema,
  adminVariantSchema,
  imageListSchema,
  productDraftSchema,
  promotionListSchema,
  promotionSchema,
  sizeChartListSchema,
  type AdminImage,
  type AdminProduct,
  type AdminProductPage,
  type AdminVariant,
  type ImagePatch,
  type ImageUpload,
  type ProductBody,
  type ProductDraft,
  type ProductPatch,
  type ProductStatus,
  type Promotion,
  type PromotionBody,
  type SizeChart,
  type VariantBody,
  type VariantPatch,
} from "./catalog-schemas";
import { isStaff } from "./forms";

const TIMEOUT_MS = 15_000;
/** A photo travels to core and is re-encoded there; the AI draft waits for a model. */
const UPLOAD_TIMEOUT_MS = 60_000;
const DRAFT_TIMEOUT_MS = 90_000;

/** The filters of A03, all in the address (D19). */
export type ProductFilter = {
  q?: string;
  category?: string;
  status?: ProductStatus;
  /** `true`: only products without a price ("Chưa có giá"). */
  unpriced: boolean;
  page: number;
};

export type CatalogAdminApi = {
  listProducts(filter: ProductFilter): Promise<AdminProductPage>;
  getProduct(id: string): Promise<AdminProduct>;
  createProduct(body: ProductBody): Promise<AdminProduct>;
  updateProduct(id: string, body: ProductPatch): Promise<AdminProduct>;
  deleteProduct(id: string): Promise<void>;
  addVariant(productId: string, body: VariantBody): Promise<AdminVariant>;
  updateVariant(id: string, body: VariantPatch): Promise<AdminVariant>;
  deleteVariant(id: string): Promise<void>;
  uploadImage(productId: string, upload: ImageUpload): Promise<AdminImage>;
  updateImage(id: string, body: ImagePatch): Promise<AdminImage[]>;
  deleteImage(id: string): Promise<void>;
  setTryOn(productId: string, enabled: boolean): Promise<AdminProduct>;
  /** Admin only (B5 3-4); `publish` runs the publish rules (D2). */
  setPrice(productId: string, body: { price: number; publish: boolean }): Promise<AdminProduct>;
  listPromotions(productId: string): Promise<Promotion[]>;
  createPromotion(productId: string, body: PromotionBody): Promise<Promotion>;
  updatePromotion(id: string, body: PromotionBody): Promise<Promotion>;
  deletePromotion(id: string): Promise<void>;
  listSizeCharts(): Promise<SizeChart[]>;
  listCategories(): Promise<Category[]>;
  /** UC18 on ai-service: 1–4 photos and a note; nothing is stored. */
  draft(files: Blob[], note: string): Promise<ProductDraft>;
};

function query(params: Record<string, string | number | boolean | undefined>): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== "") search.set(key, String(value));
  }
  return search.toString();
}

/**
 * @param core core-api with the session's access token.
 * @param ai ai-service with the same session.
 */
export function createCatalogAdminApi(core: ApiClient, ai: ApiClient): CatalogAdminApi {
  const signal = (ms = TIMEOUT_MS) => AbortSignal.timeout(ms);
  const product = (id: string) => `/admin/products/${encodeURIComponent(id)}`;
  const variant = (id: string) => `/admin/variants/${encodeURIComponent(id)}`;
  const image = (id: string) => `/admin/images/${encodeURIComponent(id)}`;
  const promotion = (id: string) => `/admin/promotions/${encodeURIComponent(id)}`;
  return {
    listProducts: ({ q, category, status, unpriced, page }) =>
      core.request(
        `/admin/products?${query({ q, category, status, priced: unpriced ? false : undefined, page, page_size: PAGE_SIZE })}`,
        { schema: adminProductPageSchema, signal: signal() },
      ),
    getProduct: (id) => core.request(product(id), { schema: adminProductSchema, signal: signal() }),
    createProduct: (body) =>
      core.request("/admin/products", { method: "POST", body, schema: adminProductSchema, signal: signal() }),
    updateProduct: (id, body) =>
      core.request(product(id), { method: "PATCH", body, schema: adminProductSchema, signal: signal() }),
    deleteProduct: (id) => core.request(product(id), { method: "DELETE", signal: signal() }),
    addVariant: (productId, body) =>
      core.request(`${product(productId)}/variants`, {
        method: "POST",
        body,
        schema: adminVariantSchema,
        signal: signal(),
      }),
    updateVariant: (id, body) =>
      core.request(variant(id), { method: "PATCH", body, schema: adminVariantSchema, signal: signal() }),
    deleteVariant: (id) => core.request(variant(id), { method: "DELETE", signal: signal() }),
    uploadImage: (productId, { file, kind, color, position }) => {
      // FormData: the browser writes the multipart content type with its boundary.
      const form = new FormData();
      form.append("file", file, file instanceof File ? file.name : "image");
      form.append("kind", kind);
      if (color !== null) form.append("color", color);
      if (position !== undefined) form.append("position", String(position));
      return core.request(`${product(productId)}/images`, {
        method: "POST",
        body: form,
        schema: adminImageSchema,
        signal: signal(UPLOAD_TIMEOUT_MS),
      });
    },
    updateImage: async (id, body) =>
      (await core.request(image(id), { method: "PATCH", body, schema: imageListSchema, signal: signal() })).items,
    deleteImage: (id) => core.request(image(id), { method: "DELETE", signal: signal() }),
    setTryOn: (productId, enabled) =>
      core.request(`${product(productId)}/try-on`, {
        method: "PUT",
        body: { enabled },
        schema: adminProductSchema,
        signal: signal(),
      }),
    setPrice: (productId, body) =>
      core.request(`${product(productId)}/price`, {
        method: "PUT",
        body,
        schema: adminProductSchema,
        signal: signal(),
      }),
    listPromotions: async (productId) =>
      (await core.request(`${product(productId)}/promotions`, { schema: promotionListSchema, signal: signal() }))
        .items,
    createPromotion: (productId, body) =>
      core.request(`${product(productId)}/promotions`, {
        method: "POST",
        body,
        schema: promotionSchema,
        signal: signal(),
      }),
    updatePromotion: (id, body) =>
      core.request(promotion(id), { method: "PATCH", body, schema: promotionSchema, signal: signal() }),
    deletePromotion: (id) => core.request(promotion(id), { method: "DELETE", signal: signal() }),
    listSizeCharts: async () =>
      (await core.request("/admin/size-charts", { schema: sizeChartListSchema, signal: signal() })).items,
    listCategories: async () =>
      (await core.request("/categories", { schema: categoryListSchema, signal: signal() })).items,
    draft: (files, note) => {
      const form = new FormData();
      // One `images` part per photo (B5 4-1).
      files.forEach((file, index) => form.append("images", file, file instanceof File ? file.name : `photo-${index}`));
      if (note) form.append("note", note);
      return ai.request("/product-drafts", {
        method: "POST",
        body: form,
        schema: productDraftSchema,
        signal: signal(DRAFT_TIMEOUT_MS),
      });
    },
  };
}

export function useCatalogAdminApi(): CatalogAdminApi {
  const { coreApi, aiApi } = useAuth();
  return useMemo(() => createCatalogAdminApi(coreApi, aiApi ?? appAiApi), [coreApi, aiApi]);
}

export const PRODUCTS_KEY = [...ADMIN_KEY, "products"] as const;
export const productsKey = (filter: ProductFilter) =>
  [...PRODUCTS_KEY, filter.q ?? "", filter.category ?? "", filter.status ?? "", filter.unpriced, filter.page] as const;
export const productKey = (id: string) => [...ADMIN_KEY, "product", id] as const;
export const promotionsKey = (productId: string) => [...ADMIN_KEY, "promotions", productId] as const;
export const sizeChartsKey = [...ADMIN_KEY, "size-charts"] as const;
const categoriesKey = [...ADMIN_KEY, "categories"] as const;

function useStaff(): boolean {
  const { user } = useSession();
  return isStaff(user);
}

/** Screen A03. */
export function useAdminProducts(filter: ProductFilter) {
  const api = useCatalogAdminApi();
  return useQuery({
    queryKey: productsKey(filter),
    queryFn: () => api.listProducts(filter),
    enabled: useStaff(),
    retry,
    placeholderData: keepPreviousData,
  });
}

/** Screen A04 of an existing product. */
export function useAdminProduct(id: string) {
  const api = useCatalogAdminApi();
  return useQuery({ queryKey: productKey(id), queryFn: () => api.getProduct(id), enabled: useStaff(), retry });
}

/** The promotions of a product: Admin only (B5 3-4). */
export function usePromotions(productId: string) {
  const api = useCatalogAdminApi();
  const { user } = useSession();
  return useQuery({
    queryKey: promotionsKey(productId),
    queryFn: () => api.listPromotions(productId),
    enabled: user?.role === "ADMIN",
    retry,
  });
}

/** The size charts (D14); they change rarely. */
export function useSizeCharts() {
  const api = useCatalogAdminApi();
  return useQuery({
    queryKey: sizeChartsKey,
    queryFn: () => api.listSizeCharts(),
    enabled: useStaff(),
    retry,
    staleTime: 5 * 60_000,
  });
}

/** The seeded categories with their slot (`GET /categories`; read-only, D14). */
export function useAdminCategories() {
  const api = useCatalogAdminApi();
  return useQuery({
    queryKey: categoriesKey,
    queryFn: () => api.listCategories(),
    enabled: useStaff(),
    retry,
    staleTime: 5 * 60_000,
  });
}

/**
 * After a write: the product as core answered it goes into the cache, or is read again when the
 * answer was a part of it (a variant, a photo, a promotion); the lists are read again later.
 */
export function useProductCache(id: string) {
  const client = useQueryClient();
  return useMemo(
    () => ({
      put(product: AdminProduct) {
        client.setQueryData(productKey(product.id), product);
        void client.invalidateQueries({ queryKey: PRODUCTS_KEY });
      },
      refresh() {
        void client.invalidateQueries({ queryKey: productKey(id) });
        void client.invalidateQueries({ queryKey: PRODUCTS_KEY });
      },
      /** A new price: the promotions are judged against it again ("not below the price"). */
      rereadPromotions() {
        void client.invalidateQueries({ queryKey: promotionsKey(id) });
      },
      refreshPromotions() {
        void client.invalidateQueries({ queryKey: promotionsKey(id) });
        void client.invalidateQueries({ queryKey: productKey(id) });
        void client.invalidateQueries({ queryKey: PRODUCTS_KEY });
      },
    }),
    [client, id],
  );
}

/** A list member of a refusal, such as `missing` of `NOT_PUBLISHABLE` or `colors` of `FLAT_LAY_REQUIRED`. */
export function problemList(error: unknown, member: string): string[] {
  if (!(error instanceof ApiError)) return [];
  const value = error.problem[member];
  return Array.isArray(value) ? value.filter((item): item is string => typeof item === "string") : [];
}

/** A text member of a refusal, such as `promotion_id` of `PROMOTION_OVERLAP`. */
export function problemText(error: unknown, member: string): string | null {
  if (!(error instanceof ApiError)) return null;
  const value = error.problem[member];
  return typeof value === "string" ? value : null;
}
