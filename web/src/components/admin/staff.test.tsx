// C9 WADM-02: the staff A09 (UC25; plan C9 section 5, D3-D8) and the invitation's /set-password
// page: Admin only; invitations with their checks and EMAIL_TAKEN; resend; edit sending only what
// changed; the refusals SELF and LAST_ADMIN in words; nothing to lock on yourself. Against a fake
// core-api.
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { SetPasswordForm } from "@/app/(auth)/set-password/set-password-form";
import { ADMIN, STAFF } from "@/test/admin";
import { INVITED_ID, pageOf, STAFF_ID, STAFF_ROWS, staffRow } from "@/test/administration";
import { fakeCore, GUEST_ROUTES, json, problem, signedInRoutes } from "@/test/core";
import { renderApp } from "@/test/render";

import vi_ from "../../../messages/vi.json";
import { StaffScreen } from "./staff";

vi.mock("next/navigation", () => ({
  usePathname: () => "/admin/staff",
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
}));

const t = vi_.admin.staff;
const LIST = "GET /admin/staff?page=1&page_size=20";
const named = (text: string, name: string) => text.replace("{name}", name);

function admin(routes: Parameters<typeof fakeCore>[0] = {}) {
  return fakeCore({ ...signedInRoutes(ADMIN), [LIST]: () => json(200, pageOf(STAFF_ROWS)), ...routes });
}

describe("the staff A09 (C9 WADM-02)", () => {
  it("is the Admin's only", async () => {
    const core = fakeCore(signedInRoutes(STAFF));
    renderApp(<StaffScreen page={1} />, core);

    expect(await screen.findByText(vi_.admin.adminOnly)).toBeInTheDocument();
    expect(core.count(LIST)).toBe(0);
  });

  it("lists roles, states and invitations; yourself cannot be locked", async () => {
    renderApp(<StaffScreen page={1} />, admin());

    const rows = within(await screen.findByRole("table", { name: t.table })).getAllByRole("row");
    expect(rows[1]).toHaveTextContent(t.you);
    expect(rows[1]).toHaveTextContent(vi_.admin.role.ADMIN);
    const selfLock = within(rows[1]).getByRole("button", { name: named(t.lockOf, "Lê Minh Anh") });
    expect(selfLock).toBeDisabled();
    expect(selfLock).toHaveAccessibleDescription(t.selfNote);
    expect(rows[2]).toHaveTextContent(vi_.admin.userStatus.ACTIVE);
    expect(within(rows[2]).queryByRole("button", { name: named(t.resendOf, "Trần Thu Trang") })).not.toBeInTheDocument();
    expect(rows[3]).toHaveTextContent(vi_.admin.userStatus.INVITED);
    expect(rows[3]).toHaveTextContent(t.invitationUntil.split(" {date}")[0]);
  });

  it("invites a staff member after checking the form, and names a used e-mail", async () => {
    let taken = true;
    const core = admin({
      "POST /admin/staff": ({ body }) => {
        if (taken) {
          taken = false;
          return problem(409, "EMAIL_TAKEN");
        }
        return json(201, staffRow({ id: "new", ...(body as object), status: "INVITED" }));
      },
    });
    renderApp(<StaffScreen page={1} />, core);

    fireEvent.click(await screen.findByRole("button", { name: t.invite }));
    const dialog = await screen.findByRole("dialog", { name: t.inviteTitle });
    fireEvent.click(within(dialog).getByRole("button", { name: t.inviteSubmit }));
    expect(await within(dialog).findByText(vi_.auth.validation.emailRequired)).toBeInTheDocument();
    expect(within(dialog).getByText(vi_.auth.validation.fullNameRequired)).toBeInTheDocument();
    expect(core.count("POST /admin/staff")).toBe(0);

    fireEvent.change(within(dialog).getByRole("textbox", { name: t.fields.email }), { target: { value: "lan@mirra.vn" } });
    fireEvent.change(within(dialog).getByRole("textbox", { name: t.fields.fullName }), { target: { value: " Võ Lan " } });
    fireEvent.change(within(dialog).getByRole("combobox", { name: t.fields.role }), { target: { value: "ADMIN" } });
    fireEvent.click(within(dialog).getByRole("button", { name: t.inviteSubmit }));
    expect(await within(dialog).findByText(t.emailTaken)).toBeInTheDocument();

    fireEvent.click(within(dialog).getByRole("button", { name: t.inviteSubmit }));
    expect(await screen.findByText(t.invited.replace("{email}", "lan@mirra.vn"))).toBeInTheDocument();
    expect(core.calls.filter((call) => call.route === "POST /admin/staff").at(-1)?.body).toEqual({
      email: "lan@mirra.vn",
      full_name: "Võ Lan",
      role: "ADMIN",
    });
  });

  it("sends an invitation again", async () => {
    const core = admin({ [`POST /admin/staff/${INVITED_ID}/invitation`]: () => json(202, null) });
    renderApp(<StaffScreen page={1} />, core);

    fireEvent.click(await screen.findByRole("button", { name: named(t.resendOf, "Phạm Mai") }));
    expect(await screen.findByText(t.resent.replace("{email}", "moi@mirra.vn"))).toBeInTheDocument();
  });

  it("edits only what changed and warns that a new role signs out", async () => {
    const core = admin({ [`PATCH /admin/staff/${STAFF_ID}`]: () => json(200, staffRow({ role: "ADMIN" })) });
    renderApp(<StaffScreen page={1} />, core);

    fireEvent.click(await screen.findByRole("button", { name: named(t.editOf, "Trần Thu Trang") }));
    const dialog = await screen.findByRole("dialog", { name: t.editTitle });
    expect(within(dialog).getByRole("textbox", { name: t.fields.email })).toHaveAttribute("readonly");
    fireEvent.change(within(dialog).getByRole("combobox", { name: t.fields.role }), { target: { value: "ADMIN" } });
    expect(within(dialog).getByText(t.roleChange)).toBeInTheDocument();
    fireEvent.click(within(dialog).getByRole("button", { name: t.save }));

    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(core.calls.find((call) => call.route.startsWith("PATCH"))?.body).toEqual({ role: "ADMIN" });
  });

  it("explains why core refused to remove the last Admin", async () => {
    const core = admin({
      [`POST /admin/staff/${STAFF_ID}/lock`]: () =>
        problem(422, "VALIDATION_ERROR", { reason: "LAST_ADMIN", errors: [] }),
    });
    renderApp(<StaffScreen page={1} />, core);

    fireEvent.click(await screen.findByRole("button", { name: named(t.lockOf, "Trần Thu Trang") }));
    const dialog = await screen.findByRole("dialog", { name: t.lockTitle });
    fireEvent.change(within(dialog).getByRole("textbox", { name: t.reason }), { target: { value: "Nghỉ việc" } });
    fireEvent.click(within(dialog).getByRole("button", { name: t.lock }));

    expect(await within(dialog).findByRole("alert")).toHaveTextContent(t.refusals.LAST_ADMIN);
    expect(core.calls.find((call) => call.route.endsWith("/lock"))?.body).toEqual({ reason: "Nghỉ việc" });
  });

  it("explains a refusal on yourself, and unlocks a locked member", async () => {
    const core = admin({
      [LIST]: () => json(200, pageOf([staffRow({ status: "LOCKED", locked_reason: "Nghỉ phép" })])),
      [`POST /admin/staff/${STAFF_ID}/unlock`]: () => problem(422, "VALIDATION_ERROR", { reason: "SELF", errors: [] }),
    });
    renderApp(<StaffScreen page={1} />, core);

    expect(await screen.findByText("Nghỉ phép")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: named(t.unlockOf, "Trần Thu Trang") }));
    const dialog = await screen.findByRole("dialog", { name: t.unlockTitle });
    fireEvent.click(within(dialog).getByRole("button", { name: t.unlock }));
    expect(await within(dialog).findByRole("alert")).toHaveTextContent(t.refusals.SELF);
  });
});

describe("the invitation link /set-password (C9 WADM-02)", () => {
  const p = vi_.setPassword;
  const fields = vi_.auth.fields;

  it("sets the password with the token and leads to the sign-in", async () => {
    const core = fakeCore({ ...GUEST_ROUTES, "POST /auth/password/set": () => json(204) });
    renderApp(<SetPasswordForm token="invite-token" />, core);

    fireEvent.change(screen.getByLabelText(fields.newPassword), { target: { value: "short" } });
    fireEvent.click(screen.getByRole("button", { name: p.submit }));
    expect(await screen.findByText(vi_.auth.validation.passwordTooShort)).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText(fields.newPassword), { target: { value: "mat-khau-moi-1" } });
    fireEvent.change(screen.getByLabelText(fields.confirmNewPassword), { target: { value: "mat-khau-moi-1" } });
    fireEvent.click(screen.getByRole("button", { name: p.submit }));

    expect(await screen.findByRole("heading", { name: p.doneTitle })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: p.signIn })).toHaveAttribute("href", "/login?next=%2Fadmin");
    expect(core.calls.find((call) => call.route === "POST /auth/password/set")?.body).toEqual({
      token: "invite-token",
      password: "mat-khau-moi-1",
    });
  });

  it("says when the link is used or expired", async () => {
    const core = fakeCore({ ...GUEST_ROUTES, "POST /auth/password/set": () => problem(400, "TOKEN_INVALID_OR_EXPIRED") });
    renderApp(<SetPasswordForm token="old" />, core);

    fireEvent.change(screen.getByLabelText(fields.newPassword), { target: { value: "mat-khau-moi-1" } });
    fireEvent.change(screen.getByLabelText(fields.confirmNewPassword), { target: { value: "mat-khau-moi-1" } });
    fireEvent.click(screen.getByRole("button", { name: p.submit }));

    expect(await screen.findByRole("heading", { name: p.invalidTitle })).toBeInTheDocument();
  });

  it("says so at once without a token", () => {
    renderApp(<SetPasswordForm token="" />, fakeCore(GUEST_ROUTES));

    expect(screen.getByRole("heading", { name: p.invalidTitle })).toBeInTheDocument();
  });
});
