import { ShopFrame } from "@/components/shop/shop-frame";
import { getFrameData } from "@/lib/catalog/server";

export default async function AuthLayout({ children }: LayoutProps<"/">) {
  return <ShopFrame {...await getFrameData()}>{children}</ShopFrame>;
}
