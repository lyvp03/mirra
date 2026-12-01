// WID-02: S14, asking for a reset link and setting a new password.
import { fireEvent, screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { fakeCore, GUEST_ROUTES, json, problem, signedInRoutes } from "@/test/core";
import { renderApp } from "@/test/render";

import vi_ from "../../../../messages/vi.json";
import { PasswordResetForm } from "./password-reset-form";

const text = vi_.resetPassword;

function type(label: string, value: string) {
  fireEvent.change(screen.getByLabelText(label), { target: { value } });
}

function save(first = "matkhaumoi1", second = first) {
  type("Mật khẩu mới", first);
  type("Nhập lại mật khẩu mới", second);
  fireEvent.click(screen.getByRole("button", { name: text.submit }));
}

describe("the forgot step", () => {
  it("answers the same whether or not the account exists", async () => {
    const core = fakeCore({ ...GUEST_ROUTES, "POST /auth/password/forgot": () => json(202) });
    renderApp(<PasswordResetForm token="" />, core);

    type("Email", "thuha.ng@gmail.com");
    fireEvent.click(screen.getByRole("button", { name: text.forgotSubmit }));

    expect(await screen.findByRole("status")).toHaveTextContent(text.forgotSent);
    expect(core.calls.at(-1)?.body).toEqual({ email: "thuha.ng@gmail.com" });
    expect(screen.getByRole("link", { name: text.back })).toHaveAttribute("href", "/login");
  });

  it("checks the e-mail first", () => {
    const core = fakeCore(GUEST_ROUTES);
    renderApp(<PasswordResetForm token="" />, core);

    fireEvent.click(screen.getByRole("button", { name: text.forgotSubmit }));

    expect(screen.getByLabelText("Email")).toHaveAccessibleDescription(
      vi_.auth.validation.emailRequired,
    );
    expect(core.count("POST /auth/password/forgot")).toBe(0);
  });

  it("explains a rate limit", async () => {
    const core = fakeCore({
      ...GUEST_ROUTES,
      "POST /auth/password/forgot": () => problem(429, "RATE_LIMITED"),
    });
    renderApp(<PasswordResetForm token="" />, core);

    type("Email", "a@b.vn");
    fireEvent.click(screen.getByRole("button", { name: text.forgotSubmit }));

    expect(await screen.findByRole("alert")).toHaveTextContent(vi_.errors.RATE_LIMITED);
    expect(screen.queryByText(text.forgotSent)).not.toBeInTheDocument();
  });
});

describe("the new password step", () => {
  it("wants the password twice", () => {
    const core = fakeCore(GUEST_ROUTES);
    renderApp(<PasswordResetForm token="abc" />, core);

    save("matkhaumoi1", "matkhaumoi");

    expect(screen.getByLabelText("Nhập lại mật khẩu mới")).toHaveAccessibleDescription(
      "Hai mật khẩu chưa khớp",
    );
    expect(core.count("POST /auth/password/reset")).toBe(0);
  });

  it("saves it and offers to sign in", async () => {
    const core = fakeCore({ ...GUEST_ROUTES, "POST /auth/password/reset": () => json(204) });
    renderApp(<PasswordResetForm token="abc" />, core);

    save();

    expect(await screen.findByRole("heading", { name: text.doneTitle })).toBeInTheDocument();
    expect(core.calls.find((call) => call.route === "POST /auth/password/reset")?.body).toEqual({
      token: "abc",
      new_password: "matkhaumoi1",
    });
    expect(screen.getByRole("link", { name: text.signIn })).toHaveAttribute("href", "/login");
  });

  it("drops the session the reset has ended", async () => {
    const core = fakeCore(signedInRoutes());
    core.routes["POST /auth/password/reset"] = () => {
      core.routes["POST /auth/refresh"] = () => problem(401, "UNAUTHENTICATED");
      return json(204);
    };
    const { session } = renderApp(<PasswordResetForm token="abc" />, core);
    await waitFor(() => expect(session.getState().status).toBe("signedIn"));

    save();

    expect(await screen.findByRole("heading", { name: text.doneTitle })).toBeInTheDocument();
    expect(session.getState().status).toBe("guest");
  });

  it.each([
    [400, "TOKEN_INVALID_OR_EXPIRED", {}],
    [422, "VALIDATION_ERROR", { errors: [{ field: "token", message: "too long" }] }],
  ])("offers a new link after %i %s", async (status, code, extra) => {
    const core = fakeCore({
      ...GUEST_ROUTES,
      "POST /auth/password/reset": () => problem(status, code, extra),
    });
    renderApp(<PasswordResetForm token="old" />, core);

    save();

    expect(await screen.findByRole("heading", { name: text.invalidTitle })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: text.requestNew })).toHaveAttribute(
      "href",
      "/reset-password",
    );
  });

  it("shows a weak password at the field", async () => {
    const core = fakeCore({
      ...GUEST_ROUTES,
      "POST /auth/password/reset": () => problem(422, "WEAK_PASSWORD"),
    });
    renderApp(<PasswordResetForm token="abc" />, core);

    save();

    await waitFor(() =>
      expect(screen.getByLabelText("Mật khẩu mới")).toHaveAccessibleDescription(
        vi_.errors.WEAK_PASSWORD,
      ),
    );
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });
});
