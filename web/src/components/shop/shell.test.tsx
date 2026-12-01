// WF-03: the shop frame and the language switch.
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import type { ReactNode } from "react";
import { describe, expect, it, vi } from "vitest";

import en from "../../../messages/en.json";
import viMessages from "../../../messages/vi.json";
import { Button } from "../ui/button";
import { Footer } from "./footer";
import { Header } from "./header";
import { PromoBar } from "./promo-bar";

const setLocale = vi.hoisted(() => vi.fn(async () => {}));
vi.mock("@/i18n/actions", () => ({ setLocale }));

function inLanguage(locale: "vi" | "en", children: ReactNode) {
  const messages = locale === "vi" ? viMessages : en;
  return render(
    <NextIntlClientProvider locale={locale} messages={messages} timeZone="Asia/Ho_Chi_Minh">
      {children}
    </NextIntlClientProvider>,
  );
}

describe("shop frame", () => {
  it.each([
    ["vi", viMessages],
    ["en", en],
  ] as const)("shows its texts in %s", (locale, messages) => {
    inLanguage(
      locale,
      <>
        <PromoBar />
        <Header />
        <Footer />
      </>,
    );

    expect(screen.getByRole("link", { name: "Mirra" })).toHaveAttribute("href", "/");
    expect(screen.getByText(messages.shop.promo)).toBeInTheDocument();
    expect(screen.getByText(messages.shop.tagline)).toBeInTheDocument();
  });

  it("marks the current language and switches to the other", async () => {
    inLanguage("vi", <Header />);
    const vietnamese = screen.getByRole("button", { name: "Tiếng Việt" });
    const english = screen.getByRole("button", { name: "English" });
    expect(vietnamese).toHaveAttribute("aria-pressed", "true");
    expect(english).toHaveAttribute("aria-pressed", "false");

    fireEvent.click(english);

    await waitFor(() => expect(setLocale).toHaveBeenCalledWith("en"));
  });
});

describe("Button", () => {
  it("does not submit a form unless asked to", () => {
    render(<Button>Ok</Button>);
    expect(screen.getByRole("button")).toHaveAttribute("type", "button");
  });

  it("keeps a text color next to a B8 text size", () => {
    render(<Button size="default">Ok</Button>);
    expect(screen.getByRole("button")).toHaveClass("text-white", "text-small");
  });
});
