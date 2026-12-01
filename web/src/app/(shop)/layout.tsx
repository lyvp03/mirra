import { ShopFrame } from "@/components/shop/shop-frame";

export default function ShopLayout({ children }: LayoutProps<"/">) {
  return <ShopFrame>{children}</ShopFrame>;
}
