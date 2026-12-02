// WPAC-07 (account part): the profile S15 and the address book S16 in the browser, desktop and
// 390 px, with the core API mocked (plan C4 section 2 shapes). Not a single real request.
import { expect, test, type Page } from "@playwright/test";

import vi from "../messages/vi.json";
import { collectErrors, mockCore, problem, sidewaysOverflow, USER } from "./core-mock";

type Address = {
  id: string;
  receiver_name: string;
  phone: string;
  province_code: string;
  province_name: string;
  ward_code: string;
  ward_name: string;
  street: string;
  is_default: boolean;
};

const PROVINCES = [
  { code: "98", name: "Tỉnh Thử Hai" },
  { code: "99", name: "Tỉnh Thử" },
];
const WARDS: Record<string, { code: string; name: string }[]> = {
  "98": [{ code: "98001", name: "Xã Bên Kia" }],
  "99": [
    { code: "99001", name: "Phường Một" },
    { code: "99002", name: "Phường Hoàng Liệt" },
  ],
};

const t = vi.addresses;
const field = (page: Page, label: string) =>
  page.getByRole("main").getByLabel(label, { exact: true });

/** A signed-in customer whose addresses live in `book`. */
async function signedIn(page: Page, book: Address[] = []) {
  const core = await mockCore(page, true);
  let next = book.length + 1;
  const unit = (code: string) => {
    const province = PROVINCES.find((item) => item.code === code);
    return province?.name ?? "";
  };
  core.routes["GET /cart"] = () => ({ status: 200, body: { items: [], subtotal: 0 } });
  core.routes["PATCH /me"] = (body) => {
    core.user = { ...core.user, ...(body as object) };
    return { status: 200, body: core.user };
  };
  core.routes["GET /me/addresses"] = () => ({ status: 200, body: { items: book } });
  core.routes["POST /me/addresses"] = (body) => {
    const input = body as Omit<Address, "id" | "province_name" | "ward_name">;
    const made: Address = {
      ...input,
      id: `a-${next++}`,
      province_name: unit(input.province_code),
      ward_name: WARDS[input.province_code].find((ward) => ward.code === input.ward_code)!.name,
      is_default: book.length === 0 || input.is_default === true,
    };
    if (made.is_default) book.forEach((item) => (item.is_default = false));
    book.unshift(made);
    return { status: 201, body: made };
  };
  core.routes["GET /provinces"] = () => ({ status: 200, body: { items: PROVINCES } });
  for (const [code, items] of Object.entries(WARDS)) {
    core.routes[`GET /provinces/${code}/wards`] = () => ({ status: 200, body: { items } });
  }
  return { core, book };
}

test("a guest who opens the profile is sent to sign in, and comes back to it", async ({
  page,
}) => {
  await mockCore(page);
  await page.goto("/account/profile");
  await expect(page).toHaveURL("/login?next=%2Faccount%2Fprofile");

  await page.getByRole("main").getByLabel(vi.auth.fields.email, { exact: true }).fill(USER.email);
  await page
    .getByRole("main")
    .getByLabel(vi.auth.fields.password, { exact: true })
    .fill("matkhau12");
  await page.getByRole("main").getByRole("button", { name: vi.login.submit }).click();

  await expect(page).toHaveURL("/account/profile");
  await expect(page.getByRole("heading", { name: vi.profile.title, exact: true })).toBeVisible();
});

test("a sign-in screen never sends the user to another site", async ({ page }) => {
  await mockCore(page);
  await page.goto("/login?next=%2F%2Fevil.test%2F");
  await page.getByRole("main").getByLabel(vi.auth.fields.email, { exact: true }).fill(USER.email);
  await page
    .getByRole("main")
    .getByLabel(vi.auth.fields.password, { exact: true })
    .fill("matkhau12");
  await page.getByRole("main").getByRole("button", { name: vi.login.submit }).click();

  await expect(page).toHaveURL("/");
});

test("a customer edits the profile and is not signed out by a wrong password", async ({
  page,
}) => {
  const { core } = await signedIn(page);
  core.routes["POST /me/password"] = () => problem(401, "INVALID_CREDENTIALS");
  // The browser logs the refused password itself; that refusal is the point of the test.
  const errors = collectErrors(page, ["/me/password"]);
  await page.goto("/");

  await page.getByRole("banner").getByRole("button", { name: USER.full_name }).click();
  await page.getByRole("menuitem", { name: vi.account.profile }).click();
  await expect(page).toHaveURL("/account/profile");
  await expect(page.getByRole("heading", { name: vi.profile.title, exact: true })).toBeVisible();
  await expect(page.getByText("Xin chào, Thu Hà")).toBeVisible();

  await field(page, vi.auth.fields.fullName).fill("Trần Thu Hà");
  await field(page, vi.auth.fields.phone).fill("0912345678");
  await page.getByRole("button", { name: vi.profile.save }).click();
  await expect(page.getByText(vi.profile.saved)).toBeVisible();
  await expect(page.getByRole("banner").getByRole("button", { name: "Trần Thu Hà" })).toBeVisible();
  expect(core.calls.find((call) => call.route === "PATCH /me")?.body).toEqual({
    full_name: "Trần Thu Hà",
    phone: "0912345678",
  });

  await field(page, vi.profile.currentPassword).fill("sai-mat-khau");
  await field(page, vi.auth.fields.newPassword).fill("matkhau-moi-12");
  await field(page, vi.auth.fields.confirmNewPassword).fill("matkhau-moi-12");
  await page.getByRole("button", { name: vi.profile.changePassword }).click();
  await expect(page.getByText(vi.profile.wrongPassword)).toBeVisible();
  // Still signed in, and the session was not refreshed for that 401.
  await expect(page.getByRole("heading", { name: vi.profile.title, exact: true })).toBeVisible();
  expect(core.count("POST /auth/refresh")).toBe(1);

  expect(await sidewaysOverflow(page)).toBe(0);
  expect(core.unexpected).toEqual([]);
  expect(errors).toEqual([]);
});

test("a customer adds two addresses, finds a ward by search and changes the default", async ({
  page,
}) => {
  const { core, book } = await signedIn(page);
  core.routes["PATCH /me/addresses/a-2"] = () => {
    book.forEach((item) => (item.is_default = item.id === "a-2"));
    book.sort((a, b) => Number(b.is_default) - Number(a.is_default));
    return { status: 200, body: book[0] };
  };
  const errors = collectErrors(page);
  await page.goto("/account/addresses");
  await expect(page.getByText(t.empty)).toBeVisible();

  async function add(name: string, ward: string, search: string) {
    await page.getByRole("button", { name: t.add }).click();
    await field(page, t.receiver).fill(name);
    await field(page, t.phone).fill("0912345678");
    await field(page, t.province).selectOption("99");
    await page.getByRole("searchbox", { name: t.wardSearch }).fill(search);
    await field(page, t.ward).selectOption(ward);
    await field(page, t.street).fill("Số 12, ngõ 90 Linh Đàm");
    await page.getByRole("button", { name: t.save }).click();
    await expect(page.getByRole("article", { name })).toBeVisible();
  }

  await add("Nguyễn Thu Hà", "99002", "hoang liet");
  const first = page.getByRole("article", { name: "Nguyễn Thu Hà" });
  await expect(first.getByText(t.default)).toBeVisible();
  await expect(first.getByText("Số 12, ngõ 90 Linh Đàm, Phường Hoàng Liệt, Tỉnh Thử")).toBeVisible();

  await add("Nguyễn Thu Hà (Cơ quan)", "99001", "mot");
  await page
    .getByRole("article", { name: "Nguyễn Thu Hà (Cơ quan)" })
    .getByRole("button", { name: /làm mặc định/ })
    .click();
  await expect(page.getByText(t.defaultChanged)).toBeVisible();
  await expect(
    page.getByRole("article", { name: "Nguyễn Thu Hà (Cơ quan)" }).getByText(t.default),
  ).toBeVisible();

  expect(core.calls.filter((call) => call.route === "POST /me/addresses")[0]?.body).toMatchObject({
    province_code: "99",
    ward_code: "99002",
    is_default: true,
  });
  expect(await sidewaysOverflow(page)).toBe(0);
  expect(core.unexpected).toEqual([]);
  expect(errors).toEqual([]);
});

test("deleting an address asks first", async ({ page }) => {
  const { core, book } = await signedIn(page, [
    {
      id: "a-1",
      receiver_name: "Nguyễn Thu Hà",
      phone: "0912345678",
      province_code: "99",
      province_name: "Tỉnh Thử",
      ward_code: "99001",
      ward_name: "Phường Một",
      street: "Số 1",
      is_default: true,
    },
  ]);
  core.routes["DELETE /me/addresses/a-1"] = () => {
    book.splice(0, 1);
    return { status: 204 };
  };
  await page.goto("/account/addresses");

  await page.getByRole("button", { name: /^Xóa địa chỉ của/ }).click();
  const dialog = page.getByRole("alertdialog", { name: t.confirmTitle });
  await expect(dialog).toContainText(t.confirmDefault);
  await dialog.getByRole("button", { name: t.confirm }).click();

  await expect(page.getByText(t.deleted)).toBeVisible();
  await expect(page.getByText(t.empty)).toBeVisible();
  expect(core.count("DELETE /me/addresses/a-1")).toBe(1);
});
