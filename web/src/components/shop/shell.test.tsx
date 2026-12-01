// WF-03 and WID-03: the shop frame, the language switch, the account entry and the banner.
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { CUSTOMER, fakeCore, GUEST_ROUTES, json, problem, signedInRoutes } from "@/test/core";
import { renderApp } from "@/test/render";

import en from "../../../messages/en.json";
import viMessages from "../../../messages/vi.json";
import { Button } from "../ui/button";
import { ShopFrame } from "./shop-frame";

const setLocale = vi.hoisted(() => vi.fn(async () => {}));
vi.mock("@/i18n/actions", () => ({ setLocale }));
const path = vi.hoisted(() => ({ current: "/" }));
vi.mock("next/navigation", () => ({ usePathname: () => path.current }));

beforeEach(() => {
  path.current = "/";
});

const frame = <ShopFrame>content</ShopFrame>;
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
    for (const item of Object.values(messages.shop.promo)) {
      expect(screen.getByText(item)).toBeInTheDocument();
    }
    for (const line of [
      messages.shop.slogan,
      messages.shop.tagline,
      messages.shop.warehouse,
      messages.shop.copyright,
    ]) {
      expect(screen.getByText(line)).toBeInTheDocument();
    }
  });

  it("promises returns within 7 days", () => {
    expect(viMessages.shop.promo.returns).toContain("7 ngày");
    expect(viMessages.shop.promo.short).toContain("7 ngày");
    expect(en.shop.promo.returns).toContain("7 days");
  });

  it("links only to pages that exist", async () => {
    renderApp(frame, fakeCore(GUEST_ROUTES));
    await screen.findByRole("link", { name: "Đăng nhập" });

    const targets = screen.getAllByRole("link").map((link) => link.getAttribute("href"));

    expect(targets).toEqual(["/", "/login"]);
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
