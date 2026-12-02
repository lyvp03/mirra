// What the guest's cart looks like with the catalog of now (plan C4 rule 6, D6 option A): the
// same lines as core-api answers a Customer, so both carts are shown by the same screens.
import type { ProductDetail } from "@/lib/catalog/schemas";

import type { GuestLine } from "./guest";
import type { Cart, CartLine } from "./schemas";

export type ProductVariant = ProductDetail["variants"][number];

/** The photo of a colour: its first, else the product's first. */
export function thumbnailOf(product: ProductDetail, color: string): string | null {
  const own = product.images.find((image) => image.color === color);
  return (own ?? product.images[0])?.url ?? null;
}

/** "Chỉ còn n" as core-api reports it: the stock when it is below the quantity. */
function stockOf(variant: ProductVariant, quantity: number) {
  if (!variant.in_stock) return { in_stock: false, available: 0 };
  // `low_stock` is the stock once it is low (ADR 0016); otherwise there is plenty.
  if (variant.low_stock !== null && variant.low_stock < quantity) {
    return { in_stock: false, available: variant.low_stock };
  }
  return { in_stock: true, available: null };
}

/**
 * The cart of `lines`, priced from `products` (by slug; `null`: the product is gone). Lines whose
 * product or variant is gone are left out and returned as `dropped`.
 */
export function guestCartView(
  lines: GuestLine[],
  products: Map<string, ProductDetail | null>,
): { cart: Cart; dropped: GuestLine[] } {
  const items: CartLine[] = [];
  const dropped: GuestLine[] = [];
  for (const line of lines) {
    const product = products.get(line.product_slug);
    const variant = product?.variants.find((item) => item.id === line.variant_id);
    if (!product || !variant) {
      dropped.push(line);
      continue;
    }
    items.push({
      variant_id: variant.id,
      product_id: product.id,
      product_slug: product.slug,
      product_name: product.name,
      color: variant.color,
      size: variant.size,
      quantity: line.quantity,
      unit_price: variant.effective_price,
      original_price: product.price,
      thumbnail_url: thumbnailOf(product, variant.color),
      ...stockOf(variant, line.quantity),
      purchasable: true,
    });
  }
  const subtotal = items.reduce((sum, item) => sum + (item.unit_price ?? 0) * item.quantity, 0);
  return { cart: { items, subtotal }, dropped };
}
