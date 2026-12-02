// WID-02: S12 registering, then state 1 of S13.
import { fireEvent, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { CUSTOMER, fakeCore, GUEST_ROUTES, json, problem, tokenAnswer } from "@/test/core";
import { renderApp } from "@/test/render";
import { watchScrolling } from "@/test/scroll";

import vi_ from "../../../../messages/vi.json";
import { RegisterForm } from "./register-form";

const router = vi.hoisted(() => ({ replace: vi.fn() }));
vi.mock("next/navigation", () => ({ useRouter: () => router }));

const scrolled = watchScrolling();

beforeEach(() => router.replace.mockClear());

function type(label: string, value: string) {
  fireEvent.change(screen.getByLabelText(label), { target: { value } });
}

function submit(phone = "") {
  type("Họ và tên", "Nguyễn Thu Hà");
  type("Email", CUSTOMER.email);
  type("Số điện thoại", phone);
  type("Mật khẩu", "matkhau12");
  type("Nhập lại mật khẩu", "matkhau12");
  fireEvent.click(screen.getByRole("checkbox"));
  fireEvent.click(screen.getByRole("button", { name: "Đăng ký" }));
}

function form(register: () => Response = () => json(201, CUSTOMER)) {
  const core = fakeCore({
    ...GUEST_ROUTES,
    "POST /auth/register": register,
    "POST /auth/login": () => tokenAnswer("t"),
    "GET /me": () => json(200, CUSTOMER),
    "POST /auth/resend-verification": () => json(202),
  });
  renderApp(<RegisterForm />, core);
  return core;
}

describe("RegisterForm", () => {
  it("sends nothing while fields are wrong", () => {
    const core = form();

    fireEvent.click(screen.getByRole("button", { name: "Đăng ký" }));

    expect(screen.getByText(vi_.auth.validation.fullNameRequired)).toBeInTheDocument();
    expect(screen.getByText(vi_.auth.validation.emailRequired)).toBeInTheDocument();
    expect(screen.getByText(vi_.auth.validation.passwordTooShort)).toBeInTheDocument();
    expect(screen.getByText(vi_.auth.validation.termsRequired)).toBeInTheDocument();
    expect(core.count("POST /auth/register")).toBe(0);
  });

  it("brings the first wrong field into view and focuses it", () => {
    form();

    fireEvent.click(screen.getByRole("button", { name: "Đăng ký" }));

    expect(screen.getByLabelText("Họ và tên")).toHaveFocus();
    expect(scrolled()).toEqual([screen.getByLabelText("Họ và tên")]);
  });

  it("does so again at the next refused attempt", () => {
    form();
    const send = () => fireEvent.click(screen.getByRole("button", { name: "Đăng ký" }));
    send();
    type("Họ và tên", "Hà");

    send();

    expect(screen.getByLabelText("Email")).toHaveFocus();
  });

  it("leaves the focus alone while the fields are typed in", () => {
    form();
    fireEvent.click(screen.getByRole("button", { name: "Đăng ký" }));
    screen.getByLabelText("Email").focus();

    type("Email", "ha");

    expect(screen.getByLabelText("Email")).toHaveFocus();
  });

  it("opens the inbox panel in view, with the focus on its title", async () => {
    form();

    submit();

    const title = await screen.findByRole("heading", { name: "Kiểm tra hộp thư của bạn" });
    await waitFor(() => expect(title).toHaveFocus());
    expect(scrolled().at(-1)).toContainElement(title);
  });

  it("signs the new user in and asks to check the inbox", async () => {
    const core = form();

    submit();

    expect(
      await screen.findByRole("heading", { name: "Kiểm tra hộp thư của bạn" }),
    ).toBeInTheDocument();
    expect(screen.getByText(CUSTOMER.email)).toBeInTheDocument();
    // The repeated password stays here, and an empty phone is left out.
    expect(core.calls.find((call) => call.route === "POST /auth/register")?.body).toEqual({
      full_name: "Nguyễn Thu Hà",
      email: CUSTOMER.email,
      password: "matkhau12",
      accept_terms: true,
    });
    expect(core.calls.find((call) => call.route === "POST /auth/login")?.body).toEqual({
      email: CUSTOMER.email,
      password: "matkhau12",
    });
    expect(router.replace).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "Gửi lại email" }));

    expect(await screen.findByText(vi_.resend.sent)).toBeInTheDocument();
    expect(core.calls.at(-1)).toMatchObject({
      route: "POST /auth/resend-verification",
      token: "t",
    });
  });

  it("sends the phone number when there is one", async () => {
    const core = form();

    submit("0912345678");

    await screen.findByRole("heading", { name: "Kiểm tra hộp thư của bạn" });
    expect(core.calls.find((call) => call.route === "POST /auth/register")?.body).toMatchObject({
      phone: "0912345678",
    });
  });

  it("says the account is verified instead of sending another link", async () => {
    const core = form();
    submit();
    const again = await screen.findByRole("button", { name: "Gửi lại email" });
    core.routes["GET /me"] = () => json(200, { ...CUSTOMER, email_verified: true });

    fireEvent.click(again);

    expect(
      await screen.findByRole("heading", { name: vi_.verifyEmail.successTitle }),
    ).toBeInTheDocument();
    expect(core.count("POST /auth/resend-verification")).toBe(0);
  });

  it("still reports the new account when signing in fails", async () => {
    const core = form();
    core.routes["POST /auth/login"] = () => problem(429, "RATE_LIMITED");

    submit();

    expect(
      await screen.findByRole("heading", { name: "Kiểm tra hộp thư của bạn" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent(vi_.errors.RATE_LIMITED);
    expect(screen.getByRole("link", { name: "Đăng nhập" })).toHaveAttribute("href", "/login");
    expect(screen.queryByRole("button", { name: "Gửi lại email" })).not.toBeInTheDocument();
  });

  it("suggests signing in or resetting when the e-mail is taken", async () => {
    const core = form(() => problem(409, "EMAIL_TAKEN"));

    submit();

    await waitFor(() => expect(screen.getByLabelText("Email")).toBeInvalid());
    expect(screen.getByLabelText("Email")).toHaveAccessibleDescription(
      "Email này đã có tài khoản. Đăng nhập, đặt lại mật khẩu hoặc dùng email khác.",
    );
    expect(screen.getByRole("link", { name: "đặt lại mật khẩu" })).toHaveAttribute(
      "href",
      "/reset-password",
    );
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(core.count("POST /auth/login")).toBe(0);
    await waitFor(() => expect(screen.getByLabelText("Email")).toHaveFocus());
    expect(scrolled().at(-1)).toBe(screen.getByLabelText("Email"));
  });

  it("shows a weak password at the password field", async () => {
    form(() => problem(422, "WEAK_PASSWORD"));

    submit();

    await waitFor(() =>
      expect(screen.getByLabelText("Mật khẩu")).toHaveAccessibleDescription(
        vi_.errors.WEAK_PASSWORD,
      ),
    );
  });

  it("shows refused fields at their places", async () => {
    form(() =>
      problem(422, "VALIDATION_ERROR", {
        errors: [
          { field: "full_name", message: "bad" },
          { field: "phone", message: "bad" },
        ],
      }),
    );

    submit("0912345678");

    await waitFor(() =>
      expect(screen.getByLabelText("Họ và tên")).toHaveAccessibleDescription(
        vi_.auth.validation.fullNameInvalid,
      ),
    );
    expect(screen.getByLabelText("Số điện thoại")).toHaveAccessibleDescription(
      vi_.auth.validation.phoneInvalid,
    );
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it.each([
    [429, "RATE_LIMITED", {}],
    [422, "VALIDATION_ERROR", { errors: [{ field: "something_new", message: "bad" }] }],
  ] as const)("shows %i %s above the form", async (status, code, extra) => {
    form(() => problem(status, code, extra));

    submit();

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(vi_.errors[code]);
    await waitFor(() => expect(alert).toHaveFocus());
    expect(scrolled().at(-1)).toBe(alert);
  });
});
