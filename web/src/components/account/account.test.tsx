// WPAC-02, WPAC-03: the account frame, the profile S15 and the address book S16, against a fake
// core-api.
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { Address } from "@/lib/account/schemas";
import type { User } from "@/lib/auth/schemas";
import {
  CUSTOMER,
  fakeCore,
  GUEST_ROUTES,
  json,
  problem,
  signedInRoutes,
  tokenAnswer,
} from "@/test/core";
import { renderApp } from "@/test/render";
import { watchScrolling } from "@/test/scroll";

import vi_ from "../../../messages/vi.json";
import { AccountFrame, givenName } from "./account-frame";
import { AddressBook } from "./address-book";
import { changesOf } from "./address-form";
import { ProfileScreen } from "./profile-screen";

const navigation = vi.hoisted(() => ({ path: "/account/profile", replace: vi.fn() }));
vi.mock("next/navigation", () => ({
  usePathname: () => navigation.path,
  useRouter: () => ({ replace: navigation.replace, push: vi.fn() }),
}));

watchScrolling();

beforeEach(() => {
  navigation.path = "/account/profile";
  navigation.replace.mockReset();
});

const STAFF: User = { ...CUSTOMER, role: "STAFF" };
const t = vi_.addresses;

describe("the account frame", () => {
  it("sends a guest to the sign-in screen and shows nothing private", async () => {
    renderApp(<AccountFrame>secret</AccountFrame>, fakeCore(GUEST_ROUTES));

    await waitFor(() =>
      expect(navigation.replace).toHaveBeenCalledWith("/login?next=%2Faccount%2Fprofile"),
    );
    expect(screen.queryByText("secret")).not.toBeInTheDocument();
  });

  it("greets a customer by the given name and offers the profile and the addresses", async () => {
    renderApp(<AccountFrame>inside</AccountFrame>, fakeCore(signedInRoutes()));

    const nav = await screen.findByRole("navigation", { name: vi_.account.menu });
    expect(within(nav).getByText("Xin chào, Thu Hà")).toBeInTheDocument();
    expect(within(nav).getByRole("link", { name: "Hồ sơ" })).toHaveAttribute(
      "aria-current",
      "page",
    );
    expect(within(nav).getByRole("link", { name: "Sổ địa chỉ" })).toHaveAttribute(
      "href",
      "/account/addresses",
    );
    expect(screen.getByText("inside")).toBeInTheDocument();
  });

  it("offers Staff the profile only", async () => {
    renderApp(<AccountFrame>inside</AccountFrame>, fakeCore(signedInRoutes(STAFF)));

    const nav = await screen.findByRole("navigation", { name: vi_.account.menu });
    expect(within(nav).queryByRole("link", { name: "Sổ địa chỉ" })).not.toBeInTheDocument();
  });

  it("goes back to the shop after signing out here", async () => {
    const core = fakeCore({ ...signedInRoutes(), "POST /auth/logout": () => json(204) });
    renderApp(<AccountFrame>inside</AccountFrame>, core);

    fireEvent.click(await screen.findByRole("button", { name: "Đăng xuất" }));

    await waitFor(() => expect(navigation.replace).toHaveBeenCalledWith("/"));
  });

  it("knows the given name of a Vietnamese full name", () => {
    expect(givenName("Nguyễn Thu Hà")).toBe("Thu Hà");
    expect(givenName("Hà")).toBe("Hà");
    expect(givenName("Trần Thị Bảy")).toBe("Bảy");
    expect(givenName("Nguyễn Văn An")).toBe("An");
    expect(givenName("Nguyễn Thị Lan Anh")).toBe("Lan Anh");
    expect(givenName("Lê Thị")).toBe("Thị");
  });
});

describe("the profile", () => {
  async function show(routes: Parameters<typeof fakeCore>[0] = {}) {
    const core = fakeCore({ ...signedInRoutes(), ...routes });
    renderApp(<ProfileScreen />, core);
    await screen.findByRole("heading", { name: "Hồ sơ" });
    return core;
  }
  const profile = () => within(screen.getByRole("form", { name: "Hồ sơ" }));
  const passwords = () => within(screen.getByRole("form", { name: "Đổi mật khẩu" }));

  it("saves the name and clears the phone, then reads the account again", async () => {
    let user = { ...CUSTOMER, phone: "0912345678" };
    const core = await show({
      "GET /me": () => json(200, user),
      "PATCH /me": (call: { body: unknown }) => {
        user = { ...user, ...(call.body as object) };
        return json(200, user);
      },
    });
    await waitFor(() => expect(profile().getByLabelText("Số điện thoại")).toHaveValue("0912345678"));

    fireEvent.change(profile().getByLabelText("Họ và tên"), { target: { value: " Trần Thu Hà " } });
    fireEvent.change(profile().getByLabelText("Số điện thoại"), { target: { value: "" } });
    fireEvent.click(profile().getByRole("button", { name: "Lưu thay đổi" }));

    expect(await screen.findByText(vi_.profile.saved)).toBeInTheDocument();
    expect(core.calls.find((call) => call.route === "PATCH /me")).toMatchObject({
      token: "token-1",
      body: { full_name: "Trần Thu Hà", phone: null },
    });
    expect(core.count("GET /me")).toBe(2);
  });

  it("shows the e-mail as it is, with whether it is verified", async () => {
    await show();

    expect(profile().getByLabelText("Email")).toHaveAttribute("readonly");
    expect(profile().getByText("Chưa xác thực")).toBeInTheDocument();
  });

  it("sends nothing while the name is empty", async () => {
    const core = await show();

    fireEvent.change(profile().getByLabelText("Họ và tên"), { target: { value: " " } });
    fireEvent.click(profile().getByRole("button", { name: "Lưu thay đổi" }));

    expect(await profile().findByText("Bạn nhập họ và tên.")).toBeInTheDocument();
    expect(core.count("PATCH /me")).toBe(0);
  });

  function fillPasswords(current: string, next: string, again = next) {
    fireEvent.change(passwords().getByLabelText("Mật khẩu hiện tại"), {
      target: { value: current },
    });
    fireEvent.change(passwords().getByLabelText("Mật khẩu mới"), { target: { value: next } });
    fireEvent.change(passwords().getByLabelText("Nhập lại mật khẩu mới"), {
      target: { value: again },
    });
    fireEvent.click(passwords().getByRole("button", { name: "Đổi mật khẩu" }));
  }

  it("keeps the user signed in after a wrong current password", async () => {
    const core = await show({ "POST /me/password": () => problem(401, "INVALID_CREDENTIALS") });

    fillPasswords("wrong-one", "new-password");

    expect(await passwords().findByText(vi_.profile.wrongPassword)).toBeInTheDocument();
    expect(passwords().getByLabelText("Mật khẩu hiện tại")).toHaveAttribute(
      "aria-invalid",
      "true",
    );
    expect(core.count("POST /auth/refresh")).toBe(1);
    expect(core.count("POST /me/password")).toBe(1);
    expect(screen.getByRole("heading", { name: "Hồ sơ" })).toBeInTheDocument();
  });

  it("changes the password and keeps the new session", async () => {
    const core = await show({ "POST /me/password": () => tokenAnswer("after-change") });

    fillPasswords("old-password", "new-password");

    expect(await screen.findByText(vi_.profile.passwordChanged)).toBeInTheDocument();
    expect(core.calls.find((call) => call.route === "POST /me/password")?.body).toEqual({
      current_password: "old-password",
      new_password: "new-password",
    });
    expect(passwords().getByLabelText("Mật khẩu mới")).toHaveValue("");
  });

  it.each([
    ["WEAK_PASSWORD", 422, vi_.errors.WEAK_PASSWORD],
    ["LOGIN_TEMPORARILY_LOCKED", 429, vi_.errors.LOGIN_TEMPORARILY_LOCKED],
  ])("says why %s refused the change", async (code, status, text) => {
    await show({ "POST /me/password": () => problem(status, code) });

    fillPasswords("old-password", "new-password");

    expect(await screen.findByText(text)).toBeInTheDocument();
  });

  it("checks the two new passwords before sending", async () => {
    const core = await show();

    fillPasswords("old-password", "new-password", "other-password");

    expect(await passwords().findByText("Hai mật khẩu chưa khớp")).toBeInTheDocument();
    expect(core.count("POST /me/password")).toBe(0);
  });
});

const address = (n: number, change: Partial<Address> = {}): Address => ({
  id: `a-${n}`,
  receiver_name: `Người nhận ${n}`,
  phone: "0912345678",
  province_code: "99",
  province_name: "Tỉnh Thử",
  ward_code: "99001",
  ward_name: "Phường Một",
  street: `Số ${n}`,
  is_default: false,
  ...change,
});

const UNITS = {
  "GET /provinces": () =>
    json(200, { items: [{ code: "98", name: "Tỉnh Khác" }, { code: "99", name: "Tỉnh Thử" }] }),
  "GET /provinces/99/wards": () =>
    json(200, {
      items: [
        { code: "99001", name: "Phường Một" },
        { code: "99002", name: "Phường Hoàng Liệt" },
      ],
    }),
};

describe("the address book", () => {
  beforeEach(() => {
    navigation.path = "/account/addresses";
  });

  function show(list: Address[], routes: Parameters<typeof fakeCore>[0] = {}) {
    let items = list;
    const core = fakeCore({
      ...signedInRoutes(),
      ...UNITS,
      "GET /me/addresses": () => json(200, { items }),
      ...routes,
    });
    renderApp(<AddressBook />, core);
    return { core, set: (next: Address[]) => (items = next) };
  }

  it("lists the addresses with the default one marked", async () => {
    show([address(1, { is_default: true }), address(2)]);

    const first = await screen.findByRole("article", { name: "Người nhận 1" });
    expect(within(first).getByText("Mặc định")).toBeInTheDocument();
    expect(within(first).getByText("Số 1, Phường Một, Tỉnh Thử")).toBeInTheDocument();
    expect(within(first).queryByRole("button", { name: /làm mặc định/ })).not.toBeInTheDocument();
    const second = screen.getByRole("article", { name: "Người nhận 2" });
    expect(within(second).getByRole("button", { name: t.makeDefaultOf.replace("{name}", "Người nhận 2") })).toBeInTheDocument();
  });

  it("adds the first address, chosen province then a ward found by search", async () => {
    const { core, set } = show([], {
      "POST /me/addresses": (call: { body: unknown }) => {
        set([address(1, { is_default: true })]);
        return json(201, { ...address(1, { is_default: true }), ...(call.body as object) });
      },
    });
    expect(await screen.findByText(t.empty)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: t.add }));
    const form = within(await screen.findByRole("form", { name: t.addTitle }));
    expect(form.getByRole("checkbox", { name: t.makeDefaultBox })).toBeDisabled();
    expect(form.getByText(t.firstIsDefault)).toBeInTheDocument();
    fireEvent.change(form.getByLabelText(t.receiver), { target: { value: "Nguyễn Thu Hà" } });
    fireEvent.change(form.getByLabelText(t.phone), { target: { value: "0912345678" } });
    await waitFor(() => expect(form.getByLabelText(t.province)).toBeEnabled());
    fireEvent.change(form.getByLabelText(t.province), { target: { value: "99" } });
    await waitFor(() => expect(form.getByLabelText(t.ward)).toBeEnabled());
    fireEvent.change(form.getByRole("searchbox", { name: t.wardSearch }), {
      target: { value: "hoang liet" },
    });
    expect(within(form.getByLabelText(t.ward)).queryByText("Phường Một")).not.toBeInTheDocument();
    fireEvent.change(form.getByLabelText(t.ward), { target: { value: "99002" } });
    fireEvent.change(form.getByLabelText(t.street), { target: { value: "Số 12, ngõ 90" } });
    fireEvent.click(form.getByRole("button", { name: t.save }));

    expect(await screen.findByText(t.saved)).toBeInTheDocument();
    expect(core.calls.find((call) => call.route === "POST /me/addresses")?.body).toEqual({
      receiver_name: "Nguyễn Thu Hà",
      phone: "0912345678",
      province_code: "99",
      ward_code: "99002",
      street: "Số 12, ngõ 90",
      is_default: true,
    });
    expect(await screen.findByRole("article", { name: "Người nhận 1" })).toBeInTheDocument();
  });

  it("names the ward core-api refused", async () => {
    show([address(1, { is_default: true })], {
      "PATCH /me/addresses/a-1": () => problem(422, "INVALID_WARD"),
    });
    const card = await screen.findByRole("article", { name: "Người nhận 1" });

    fireEvent.click(within(card).getByRole("button", { name: /^Sửa/ }));
    const form = within(await screen.findByRole("form", { name: t.editTitle }));
    await waitFor(() => expect(form.getByLabelText(t.ward)).toBeEnabled());
    fireEvent.change(form.getByLabelText(t.ward), { target: { value: "99002" } });
    fireEvent.click(form.getByRole("button", { name: t.save }));

    expect(await form.findByText(t.validation.wardInvalid)).toBeInTheDocument();
  });

  it("stops adding at five addresses", async () => {
    show([1, 2, 3, 4, 5].map((n) => address(n, { is_default: n === 1 })));

    expect(await screen.findByText(t.limit.replace("{max}", "5"))).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: t.add })).not.toBeInTheDocument();
  });

  it("says when core-api finds the book full, and shows the book as it is now", async () => {
    // The other four were added in another tab while the form was open.
    const { core, set } = show([address(1, { is_default: true })], {
      "POST /me/addresses": () => {
        set([1, 2, 3, 4, 5].map((n) => address(n, { is_default: n === 1 })));
        return problem(409, "ADDRESS_LIMIT_REACHED");
      },
    });

    fireEvent.click(await screen.findByRole("button", { name: t.add }));
    const form = within(await screen.findByRole("form", { name: t.addTitle }));
    fireEvent.change(form.getByLabelText(t.receiver), { target: { value: "Hà" } });
    fireEvent.change(form.getByLabelText(t.phone), { target: { value: "0912345678" } });
    await waitFor(() => expect(form.getByLabelText(t.province)).toBeEnabled());
    fireEvent.change(form.getByLabelText(t.province), { target: { value: "99" } });
    await waitFor(() => expect(form.getByLabelText(t.ward)).toBeEnabled());
    fireEvent.change(form.getByLabelText(t.ward), { target: { value: "99001" } });
    fireEvent.change(form.getByLabelText(t.street), { target: { value: "Số 1" } });
    fireEvent.click(form.getByRole("button", { name: t.save }));

    expect(await form.findByText(vi_.errors.ADDRESS_LIMIT_REACHED)).toBeInTheDocument();
    await waitFor(() => expect(core.count("GET /me/addresses")).toBe(2));
    expect(await screen.findByText(t.limit.replace("{max}", "5"))).toBeInTheDocument();

    fireEvent.click(form.getByRole("button", { name: t.cancel }));

    expect(screen.getAllByRole("article")).toHaveLength(5);
    expect(screen.queryByRole("button", { name: t.add })).not.toBeInTheDocument();
  });

  it("makes another address the default", async () => {
    const { core } = show([address(1, { is_default: true }), address(2)], {
      "PATCH /me/addresses/a-2": () => json(200, address(2, { is_default: true })),
    });
    const card = await screen.findByRole("article", { name: "Người nhận 2" });

    fireEvent.click(within(card).getByRole("button", { name: /làm mặc định/ }));

    expect(await screen.findByText(t.defaultChanged)).toBeInTheDocument();
    expect(core.calls.find((call) => call.route === "PATCH /me/addresses/a-2")?.body).toEqual({
      is_default: true,
    });
  });

  it("deletes an address only once it is confirmed", async () => {
    const { core, set } = show([address(1, { is_default: true }), address(2)], {
      "DELETE /me/addresses/a-2": () => {
        set([address(1, { is_default: true })]);
        return json(204);
      },
    });
    const card = await screen.findByRole("article", { name: "Người nhận 2" });

    fireEvent.click(within(card).getByRole("button", { name: /^Xóa/ }));
    const dialog = within(await screen.findByRole("alertdialog", { name: t.confirmTitle }));
    fireEvent.click(dialog.getByRole("button", { name: t.keep }));
    expect(core.count("DELETE /me/addresses/a-2")).toBe(0);

    fireEvent.click(within(card).getByRole("button", { name: /^Xóa/ }));
    fireEvent.click(
      within(await screen.findByRole("alertdialog")).getByRole("button", { name: t.confirm }),
    );

    expect(await screen.findByText(t.deleted)).toBeInTheDocument();
    await waitFor(() =>
      expect(screen.queryByRole("article", { name: "Người nhận 2" })).not.toBeInTheDocument(),
    );
  });

  it("asks core-api nothing for Staff", async () => {
    const core = fakeCore(signedInRoutes(STAFF));
    renderApp(<AddressBook />, core);

    expect(await screen.findByText(t.customersOnly)).toBeInTheDocument();
    expect(core.count("GET /me/addresses")).toBe(0);
  });
});

describe("changesOf", () => {
  it("sends only what changed, the province with its ward", () => {
    const before = address(1, { is_default: true });
    const input = {
      receiver_name: before.receiver_name,
      phone: before.phone,
      province_code: "99",
      ward_code: "99002",
      street: before.street,
      is_default: true,
    };

    expect(changesOf(before, input)).toEqual({ province_code: "99", ward_code: "99002" });
    expect(changesOf(address(2), { ...input, ward_code: "99001", is_default: true })).toEqual({
      receiver_name: "Người nhận 1",
      street: "Số 1",
      is_default: true,
    });
  });
});
