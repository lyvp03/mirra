import { useTranslations } from "next-intl";

// Placeholder until the catalog arrives (roadmap C2, screen S01).
export default function HomePage() {
  const t = useTranslations("home");
  return (
    <section className="py-16">
      <h1 className="text-hero-mobile md:text-hero">{t("title")}</h1>
      <p className="mt-4 max-w-xl text-muted">{t("intro")}</p>
    </section>
  );
}
