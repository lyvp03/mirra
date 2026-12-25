// WID-02: S11, signing in.
import { fireEvent, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { CUSTOMER, fakeCore, GUEST_ROUTES, json, problem, tokenAnswer } from "@/test/core";
import { renderApp } from "@/test/render";
import { watchScrolling } from "@/test/scroll";

import vi_ from "../../../../messages/vi.json";
import { LoginForm } from "./login-form";

const router = vi.hoisted(() => ({ replace: vi.fn() }));
vi.mock("next/navigation", () => ({ useRouter: () => router }));

const scrolled = watchScrolling();

beforeEach(() => router.replace.mockClear());

function signIn(email = CUSTOMER.email, password = "matkhau12") {
  fireEvent.change(screen.getByLabelText("Email"), { target: { value: email } });
  fireEvent.change(screen.getByLabelText("Mật khẩu"), { target: { value: password } });
  fireEvent.click(screen.getByRole("button", { name: "Đăng nhập" }));
}

function form(login: () => Response, next?: string) {
  const core = fakeCore({
    ...GUEST_ROUTES,
    "POST /auth/login": login,
    "GET /me": () => json(200, CUSTOMER),
  });
  renderApp(<LoginForm next={next} />, core);
  return core;
}

describe("LoginForm", () => {
  it("checks the fields before sending anything", () => {
    const core = form(() => tokenAnswer("t"));

    signIn("not-an-email", "");

    expect(screen.getByLabelText("Email")).toBeInvalid();
    expect(screen.getByLabelText("Email")).toHaveAccessibleDescription(
      vi_.auth.validation.emailInvalid,
    );
    expect(screen.getByLabelText("Mật khẩu")).toHaveAccessibleDescription(
      vi_.auth.validation.passwordRequired,
    );
    expect(core.count("POST /auth/login")).toBe(0);
  });

  it("brings the first wrong field into view and focuses it", () => {
    form(() => tokenAnswer("t"));

    signIn("not-an-email", "");

    expect(screen.getByLabelText("Email")).toHaveFocus();
    expect(scrolled()).toEqual([screen.getByLabelText("Email")]);
  });

  it("focuses the password field when the password is refused", async () => {
    form(() => problem(401, "INVALID_CREDENTIALS", { attempts_remaining: 3 }));

    signIn();

    await waitFor(() => expect(screen.getByLabelText("Mật khẩu")).toHaveFocus());
    expect(scrolled()).toEqual([screen.getByLabelText("Mật khẩu")]);
  });

  it("brings a message above the form into view", async () => {
    form(() => problem(403, "ACCOUNT_LOCKED"));

    signIn();

    const alert = await screen.findByRole("alert");
    await waitFor(() => expect(alert).toHaveFocus());
    expect(scrolled()).toEqual([alert]);
  });

  it.each([
    ["STAFF", "/admin"], // ADR 0052
    ["ADMIN", "/admin"],
    ["CUSTOMER", "/"],
  ])("sends a %s to %s", async (role, target) => {
    const core = form(() => tokenAnswer("t"));
    core.routes["GET /me"] = () => json(200, { ...CUSTOMER, role });

    signIn();

    await waitFor(() => expect(router.replace).toHaveBeenCalledWith(target));
    expect(router.replace).toHaveBeenCalledTimes(router.replace.mock.calls.filter(([to]) => to === target).length);
    expect(core.calls.find((call) => call.route === "POST /auth/login")?.body).toEqual({
      email: CUSTOMER.email,
      password: "matkhau12",
    });
  });

  it("goes back to the page that sent the user to sign in", async () => {
    form(() => tokenAnswer("t"), "/account/addresses");

    signIn();

    await waitFor(() => expect(router.replace).toHaveBeenCalledWith("/account/addresses"));
  });

  it("brings an Admin back to the page she came from, not to the dashboard", async () => {
    const core = form(() => tokenAnswer("t"), "/admin/refunds");
    core.routes["GET /me"] = () => json(200, { ...CUSTOMER, role: "ADMIN" });

    signIn();

    await waitFor(() => expect(router.replace).toHaveBeenCalledWith("/admin/refunds"));
    expect(router.replace).not.toHaveBeenCalledWith("/admin");
  });

  it.each([
    [1, "Email hoặc mật khẩu không đúng. Còn 1 lần thử trước khi tạm khóa."],
    [0, "Email hoặc mật khẩu không đúng. Đăng nhập tạm khóa 15 phút."],
  ])("says that %i attempts remain", async (left, text) => {
    form(() => problem(401, "INVALID_CREDENTIALS", { attempts_remaining: left }));

    signIn();

    await waitFor(() =>
      expect(screen.getByLabelText("Mật khẩu")).toHaveAccessibleDescription(text),
    );
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(router.replace).not.toHaveBeenCalled();
  });

  it("says until when sign-in is locked, on the local clock", async () => {
    const lockedUntil = new Date(2026, 11, 1, 15, 42).toISOString();
    form(() => problem(429, "LOGIN_TEMPORARILY_LOCKED", { locked_until: lockedUntil }));

    signIn();

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Tài khoản tạm khóa đến 15:42, hoặc đặt lại mật khẩu ngay.",
    );
    expect(screen.getByRole("link", { name: "đặt lại mật khẩu" })).toHaveAttribute(
      "href",
      "/reset-password",
    );
  });

  it.each([
    [403, "ACCOUNT_LOCKED"],
    [429, "RATE_LIMITED"],
    [429, "LOGIN_TEMPORARILY_LOCKED"], // without a time
  ] as const)("explains %i %s", async (status, code) => {
    form(() => problem(status, code));

    signIn();

    expect(await screen.findByRole("alert")).toHaveTextContent(vi_.errors[code]);
  });

  it("puts a field core-api refused at that field", async () => {
    form(() =>
      problem(422, "VALIDATION_ERROR", { errors: [{ field: "email", message: "bad" }] }),
    );

    signIn();

    await waitFor(() =>
      expect(screen.getByLabelText("Email")).toHaveAccessibleDescription(
        vi_.auth.validation.emailInvalid,
      ),
    );
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("links to the other account screens", () => {
    form(() => tokenAnswer("t"));

    expect(screen.getByRole("link", { name: "Quên mật khẩu?" })).toHaveAttribute(
      "href",
      "/reset-password",
    );
    expect(screen.getByRole("link", { name: "Đăng ký" })).toHaveAttribute("href", "/register");
  });
});
