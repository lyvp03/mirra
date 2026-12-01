import { ShopFrame } from "@/components/shop/shop-frame";

export default function AuthLayout({ children }: LayoutProps<"/">) {
  return <ShopFrame>{children}</ShopFrame>;
}
