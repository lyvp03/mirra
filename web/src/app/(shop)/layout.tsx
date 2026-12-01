import { Footer } from "@/components/shop/footer";
import { Header } from "@/components/shop/header";
import { PromoBar } from "@/components/shop/promo-bar";

export default function ShopLayout({ children }: LayoutProps<"/">) {
  return (
    <div className="flex min-h-dvh flex-col">
      <PromoBar />
      <Header />
      <main className="container-page flex-1">{children}</main>
      <Footer />
    </div>
  );
}
