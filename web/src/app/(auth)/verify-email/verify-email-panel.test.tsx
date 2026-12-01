// WID-02: S13, opening the link of the verification e-mail.
import { fireEvent, screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { CUSTOMER, fakeCore, GUEST_ROUTES, json, problem, signedInRoutes } from "@/test/core";
import { renderApp } from "@/test/render";

import vi_ from "../../../../messages/vi.json";
import { VerifyEmailPanel } from "./verify-email-panel";

const text = vi_.verifyEmail;
const heading = (name: string) => screen.findByRole("heading", { name });
const expired = () => problem(400, "TOKEN_INVALID_OR_EXPIRED");

describe("VerifyEmailPanel", () => {
  it("sends the token once and offers a guest to sign in", async () => {
    const core = fakeCore({ ...GUEST_ROUTES, "POST /auth/verify-email": () => json(204) });

    renderApp(<VerifyEmailPanel token="abc" />, core); // StrictMode: effects run twice

    expect(await heading(text.successTitle)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: text.signIn })).toHaveAttribute("href", "/login");
    expect(core.count("POST /auth/verify-email")).toBe(1);
    expect(core.calls.find((call) => call.route === "POST /auth/verify-email")?.body).toEqual({
      token: "abc",
    });
    expect(core.count("POST /auth/refresh")).toBe(1);
  });

  it("refreshes the session of a signed-in user afterwards", async () => {
    let verified = false;
    const core = fakeCore({
      ...signedInRoutes(),
      "GET /me": () => json(200, { ...CUSTOMER, email_verified: verified }),
      "POST /auth/verify-email": () => {
        verified = true;
        return json(204);
      },
    });

    const { session } = renderApp(<VerifyEmailPanel token="abc" />, core);

    expect(await heading(text.successTitle)).toBeInTheDocument();
    const routes = core.calls.map((call) => call.route);
    expect(routes.lastIndexOf("POST /auth/refresh")).toBeGreaterThan(
      routes.indexOf("POST /auth/verify-email"),
    );
    expect(session.getState().user?.email_verified).toBe(true);
    expect(screen.queryByRole("link", { name: text.signIn })).not.toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("sends a guest with a used link to sign in", async () => {
    const core = fakeCore({ ...GUEST_ROUTES, "POST /auth/verify-email": expired });

    renderApp(<VerifyEmailPanel token="used" />, core);

    expect(await heading(text.invalidTitle)).toBeInTheDocument();
    expect(await screen.findByText(text.invalidGuestText)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: text.signIn })).toHaveAttribute("href", "/login");
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
    expect(core.count("POST /auth/verify-email")).toBe(1);
  });

  it("offers a signed-in user a new link", async () => {
    const core = fakeCore({
      ...signedInRoutes(),
      "POST /auth/verify-email": expired,
      "POST /auth/resend-verification": () => json(202),
    });
    renderApp(<VerifyEmailPanel token="used" />, core);

    fireEvent.click(await screen.findByRole("button", { name: text.resend }));

    expect(await screen.findByText(vi_.resend.sent)).toBeInTheDocument();
    expect(core.count("POST /auth/resend-verification")).toBe(1);
  });

  it("tells a verified user that nothing is left to do", async () => {
    const core = fakeCore({
      ...signedInRoutes({ ...CUSTOMER, email_verified: true }),
      "POST /auth/verify-email": expired,
    });

    renderApp(<VerifyEmailPanel token="used" />, core);

    expect(await screen.findByText(text.alreadyVerified)).toBeInTheDocument();
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
  });

  it("treats an address without a token as a bad link", async () => {
    const core = fakeCore(GUEST_ROUTES);

    renderApp(<VerifyEmailPanel token="" />, core);

    expect(await screen.findByText(text.invalidGuestText)).toBeInTheDocument();
    expect(core.calls.map((call) => call.route)).toEqual(["POST /auth/refresh"]);
  });

  it("can try again when the server did not answer", async () => {
    const core = fakeCore({
      ...GUEST_ROUTES,
      "POST /auth/verify-email": () => Promise.reject(new TypeError("offline")),
    });
    renderApp(<VerifyEmailPanel token="abc" />, core);
    expect(await heading(text.errorTitle)).toBeInTheDocument();
    expect(screen.getByText(vi_.errors.NETWORK_ERROR)).toBeInTheDocument();

    core.routes["POST /auth/verify-email"] = () => json(204);
    fireEvent.click(screen.getByRole("button", { name: text.retry }));

    await waitFor(async () => expect(await heading(text.successTitle)).toBeInTheDocument());
    expect(core.count("POST /auth/verify-email")).toBe(2);
  });
});
