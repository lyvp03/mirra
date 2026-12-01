import type { ProductCardData } from "@/lib/catalog/schemas";
import { cn } from "@/lib/utils";

import { ProductCard, type ProductCardProps } from "./product-card";

/** Cards in two columns on mobile; `className` sets the wider screens. */
export function ProductGrid({
  products,
  className,
  eagerCount = 0,
  ...card
}: Omit<ProductCardProps, "product" | "eager"> & {
  products: ProductCardData[];
  className?: string;
  /** How many photos are visible at once. */
  eagerCount?: number;
}) {
  return (
    <ul className={cn("grid grid-cols-2 gap-x-2 gap-y-6", className)}>
      {products.map((product, index) => (
        <li key={product.id} className="min-w-0">
          <ProductCard {...card} product={product} eager={index < eagerCount} />
        </li>
      ))}
    </ul>
  );
}
