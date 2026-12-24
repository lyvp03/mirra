// WF-03, WID-03 and WCAT-01: the shop frame, its menu and promo bar, the language switch, the
// account entry and the banner.
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { DEFAULT_TRYON_SETTINGS, UNKNOWN_SETTINGS } from "@/lib/catalog/settings";
import { CATEGORIES } from "@/test/catalog";
import { CUSTOMER, fakeCore, GUEST_ROUTES, json, problem, signedInRoutes } from "@/test/core";
import { renderApp } from "@/test/render";

import en from "../../../messages/en.json";
import viMessages from "../../../messages/vi.json";
import { Button } from "../ui/button";
import { ShopFrame } from "./shop-frame";

const setLocale = vi.hoisted(() => vi.fn(async () => {}));
vi.mock("@/i18n/actions", () => ({ setLocale }));
const path = vi.hoisted(() => ({ current: "/" }));
vi.mock("next/navigation", () => ({
  usePathname: () => path.current,
  useRouter: () => ({ push: vi.fn() }),
}));

beforeEach(() => {
  path.current = "/";
});

const frame = <ShopFrame>content</ShopFrame>;
/** What a screen reader hears of a text: the promo bar shows its line twice, one copy hidden. */
const announced = (text: string | RegExp) =>
  screen.getAllByText(text).filter((element) => !element.closest("[aria-hidden]"));
/** Radix menus open on pointer down or with the keyboard. */
const openMenu = (name: string) =>
  fireEvent.keyDown(screen.getByRole("button", { name }), { key: "Enter" });

describe("shop frame", () => {
  it.each([
    ["vi", viMessages],
    ["en", en],
  ] as const)("shows its texts in %s", async (locale, messages) => {
    renderApp(frame, fakeCore(GUEST_ROUTES), locale);

    expect(screen.getByRole("link", { name: "Mirra" })).toHaveAttribute("href", "/");
    const { delivery, returns, tryOn } = messages.shop.promo;
    for (const item of [delivery, returns, tryOn]) {
      expect(announced(item)).toHaveLength(1);
    }
    // Without the settings the bar announces the default threshold.
    expect(announced(/499K.*30 km/)).toHaveLength(1);
    for (const line of [
      messages.shop.slogan,
      messages.shop.tagline,
      messages.shop.warehouse,
      messages.shop.copyright,
    ]) {
      expect(screen.getByText(line)).toBeInTheDocument();
    }
  });

  it("keeps the slogan to the home page", () => {
    path.current = "/cart";
    renderApp(frame, fakeCore(GUEST_ROUTES));

    expect(screen.queryByText(viMessages.shop.slogan)).not.toBeInTheDocument();
    // The rest of the footer stays.
    expect(screen.getByText(viMessages.shop.tagline)).toBeInTheDocument();
    expect(screen.getByText(viMessages.shop.copyright)).toBeInTheDocument();
  });

  it("announces the free-shipping threshold of the settings", () => {
    renderApp(
      <ShopFrame
        settings={{
          freeRules: [{ minSubtotal: 650_000, maxKm: null }],
          tryOnEnabled: false,
          tryOn: DEFAULT_TRYON_SETTINGS,
          paymentTimeoutMinutes: 15,
          support: null,
        }}
      >
        content
      </ShopFrame>,
      fakeCore(GUEST_ROUTES),
    );

    expect(announced("Freeship đơn từ 650K")).toHaveLength(1);
    // The running text is the line twice; the second copy is not read out.
    expect(screen.getAllByText("Freeship đơn từ 650K")).toHaveLength(2);
    expect(screen.queryByText(viMessages.shop.promo.tryOn)).not.toBeInTheDocument();
  });

  it("announces no free shipping when no rule gives any", () => {
    renderApp(
      <ShopFrame settings={{ ...UNKNOWN_SETTINGS, freeRules: [] }}>
        content
      </ShopFrame>,
      fakeCore(GUEST_ROUTES),
    );

    expect(screen.queryByText(/Freeship/)).not.toBeInTheDocument();
  });

  it("lists the categories in the header, with the tops as one entry", async () => {
    renderApp(<ShopFrame categories={CATEGORIES}>content</ShopFrame>, fakeCore(GUEST_ROUTES));
    const menu = within(screen.getByRole("navigation", { name: "Danh mục" }));

    expect(menu.getAllByRole("link").map((link) => link.textContent)).toEqual([
      "Mới",
      "Áo",
      "Quần",
      "Chân váy",
      "Đầm & váy liền",
      "Jumpsuit",
      "Áo khoác",
      "Giày dép",
      "Túi xách",
      "Sale",
    ]);
    expect(menu.getByRole("link", { name: "Áo" })).toHaveAttribute(
      "href",
      "/products?category=ao-so-mi-ao-kieu,ao-thun-croptop,ao-len-cardigan",
    );
    expect(menu.getByRole("link", { name: "Sale" })).toHaveAttribute(
      "href",
      "/products?on_sale=true",
    );

    fireEvent.click(screen.getByRole("button", { name: "Mở menu danh mục" }));
    const drawer = within(screen.getByRole("dialog", { name: "Danh mục" }));
    const tee = drawer.getByRole("link", { name: "Áo thun & croptop" });
    expect(tee).toHaveAttribute("href", "/products?category=ao-thun-croptop");

    tee.addEventListener("click", (event) => event.preventDefault()); // jsdom cannot navigate
    fireEvent.click(tee);
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());

    // Going back changes the page under an open drawer, so it closes too.
    fireEvent.click(screen.getByRole("button", { name: "Mở menu danh mục" }));
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    fireEvent.popState(window);
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  });

  it("promises returns within 7 days", () => {
    expect(viMessages.shop.promo.returns).toContain("7 ngày");
    expect(en.shop.promo.returns).toContain("7 days");
  });

  it("links only to pages that exist", async () => {
    renderApp(frame, fakeCore(GUEST_ROUTES));
    await screen.findByRole("link", { name: "Đăng nhập" });

    const targets = screen.getAllByRole("link").map((link) => link.getAttribute("href"));

    expect(targets).toEqual([
      "/",
      "/products",
      "/products?on_sale=true",
      "/login",
      "/faq",
      "/faq#policies",
    ]);
  });

  it("marks the current language and switches to the other, in the footer", async () => {
    renderApp(frame, fakeCore(GUEST_ROUTES));
    const vietnamese = screen.getByRole("button", { name: "Tiếng Việt" });
    const english = screen.getByRole("button", { name: "English" });
    expect(screen.getByRole("contentinfo")).toContainElement(english);
    expect(vietnamese).toHaveAttribute("aria-pressed", "true");
    expect(english).toHaveAttribute("aria-pressed", "false");

    fireEvent.click(english);

    await waitFor(() => expect(setLocale).toHaveBeenCalledWith("en"));
  });
});

describe("account entry", () => {
  it("invites a guest to sign in, with no error", async () => {
    renderApp(frame, fakeCore(GUEST_ROUTES));

    expect(await screen.findByRole("link", { name: "Đăng nhập" })).toHaveAttribute(
      "href",
      "/login",
    );
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(screen.queryByRole("complementary")).not.toBeInTheDocument();
  });

  it("names a signed-in user and signs out", async () => {
    const core = fakeCore({ ...signedInRoutes(), "POST /auth/logout": () => json(204) });
    renderApp(frame, core);
    await screen.findByRole("button", { name: CUSTOMER.full_name });

    openMenu(CUSTOMER.full_name);
    expect(await screen.findByText(CUSTOMER.email)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("menuitem", { name: "Đăng xuất" }));

    expect(await screen.findByRole("link", { name: "Đăng nhập" })).toBeInTheDocument();
    expect(core.count("POST /auth/logout")).toBe(1);
  });

  it("says when signing out failed", async () => {
    const core = fakeCore({
      ...signedInRoutes(),
      "POST /auth/logout": () => problem(500, "INTERNAL_ERROR"),
    });
    renderApp(frame, core);
    await screen.findByRole("button", { name: CUSTOMER.full_name });

    openMenu(CUSTOMER.full_name);
    fireEvent.click(await screen.findByRole("menuitem", { name: "Đăng xuất" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(viMessages.account.signOutFailed);
    expect(screen.getByRole("button", { name: CUSTOMER.full_name })).toBeInTheDocument();
  });
});

describe("verify e-mail banner", () => {
  it("reminds an unverified customer and sends the link again", async () => {
    const core = fakeCore({
      ...signedInRoutes(),
      "POST /auth/resend-verification": () => json(202),
    });
    renderApp(frame, core);
    expect(await screen.findByRole("complementary")).toHaveTextContent(
      viMessages.verifyBanner.text,
    );

    fireEvent.click(screen.getByRole("button", { name: viMessages.resend.action }));

    expect(await screen.findByText(viMessages.resend.sent)).toBeInTheDocument();
    expect(core.calls.at(-1)).toMatchObject({
      route: "POST /auth/resend-verification",
      token: "token-1",
    });
  });

  it("says the address is verified already, and sends nothing", async () => {
    const core = fakeCore(signedInRoutes());
    renderApp(frame, core);
    const again = await screen.findByRole("button", { name: viMessages.resend.action });
    // Verified in another tab meanwhile.
    core.routes["GET /me"] = () => json(200, { ...CUSTOMER, email_verified: true });

    fireEvent.click(again);

    const banner = screen.getByRole("complementary");
    await waitFor(() => expect(banner).toHaveTextContent(viMessages.resend.verified));
    expect(banner).not.toHaveTextContent(viMessages.verifyBanner.text);
    expect(within(banner).queryByRole("button")).not.toBeInTheDocument();
    expect(core.count("POST /auth/resend-verification")).toBe(0);
  });

  it("says why the link could not be sent", async () => {
    const core = fakeCore({
      ...signedInRoutes(),
      "POST /auth/resend-verification": () => problem(429, "RATE_LIMITED"),
    });
    renderApp(frame, core);

    fireEvent.click(await screen.findByRole("button", { name: viMessages.resend.action }));

    expect(await screen.findByRole("alert")).toHaveTextContent(viMessages.errors.RATE_LIMITED);
  });

  it.each([
    ["a verified customer", { ...CUSTOMER, email_verified: true }, "/"],
    ["staff", { ...CUSTOMER, role: "STAFF" as const }, "/"],
    ["the verification screen", CUSTOMER, "/verify-email"],
    ["the register screen", CUSTOMER, "/register"],
  ])("is not shown to %s", async (_name, user, current) => {
    path.current = current;
    renderApp(frame, fakeCore(signedInRoutes(user)));
    await screen.findByRole("button", { name: user.full_name });

    expect(screen.queryByRole("complementary")).not.toBeInTheDocument();
  });
});

describe("Button", () => {
  it("does not submit a form unless asked to", () => {
    render(<Button>Ok</Button>);
    expect(screen.getByRole("button")).toHaveAttribute("type", "button");
  });

  it("keeps a text color next to a B8 text size", () => {
    render(<Button size="default">Ok</Button>);
    expect(screen.getByRole("button")).toHaveClass("text-white", "text-body");
  });
});
