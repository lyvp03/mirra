// C9 WADM-E1..E6: administration in the browser (A08-A11, the A04 reviews tab and /set-password;
// plan C9 section 5) with core-api mocked by e2e/core-mock.ts (`mockAdministration`, the shapes of
// plan C9 section 2). Desktop only (B8): the mobile project skips the back office.
import { expect, test, type Page } from "@playwright/test";

import vi from "../messages/vi.json";
import { ADMIN_USER, STAFF_USER } from "../src/test/admin-data.mjs";
import { CUSTOMER_ID } from "../src/test/administration-data.mjs";
import { collectErrors, mockAdministration, mockCatalogAdmin, mockCore, sidewaysOverflow } from "./core-mock";

const PORT = Number(process.env.E2E_PORT ?? 3100);
const MEDIA = `http://127.0.0.1:${process.env.E2E_STUB_PORT ?? PORT + 100}/media`;
const t = vi.admin;

/** A signed-in Staff member or Admin whose core answers the C9 routes. */
async function signIn(page: Page, user: typeof STAFF_USER = ADMIN_USER) {
  const core = await mockCore(page, true);
  core.user = { ...user };
  const state = mockAdministration(core);
  return { core, state };
}

const bodyOf = (core: Awaited<ReturnType<typeof mockCore>>, route: string) =>
  core.calls.filter((call) => call.route === route).at(-1)?.body;

test.beforeEach(({ isMobile }) => {
  test.skip(isMobile, "The back office is desktop only (B8)");
});

test("C9 WADM-E1: Staff look a customer up; an Admin locks her with a reason", async ({ page }) => {
  const { core } = await signIn(page, STAFF_USER);
  // The back office opens on the orders (A01); none are needed here.
  core.routes["GET /admin/orders"] = () => ({ status: 200, body: { items: [], page: 1, page_size: 20, total: 0 } });
  const errors = collectErrors(page);

  await page.goto("/admin/orders");
  await page.getByRole("navigation", { name: t.nav }).getByRole("link", { name: t.customersNav }).click();
  await expect(page).toHaveURL("/admin/customers");
  await expect(page.getByRole("heading", { level: 1, name: t.customers.title })).toBeVisible();
  expect(await sidewaysOverflow(page)).toBe(0);

  await page.getByRole("searchbox", { name: t.customers.search }).fill("thuha");
  await page.getByRole("button", { name: t.customers.searchButton }).click();
  await expect(page).toHaveURL("/admin/customers?q=thuha");
  await page.getByRole("link", { name: "Xem hồ sơ Nguyễn Thu Hà" }).click();
  await expect(page).toHaveURL(`/admin/customers/${CUSTOMER_ID}`);
  await expect(page.getByRole("heading", { level: 1, name: "Nguyễn Thu Hà" })).toBeVisible();
  await expect(page.getByRole("link", { name: t.customers.allOrders })).toHaveAttribute(
    "href",
    "/admin/orders?q=thuha.ng%40gmail.com",
  );
  // Staff read; only an Admin locks and reads the traces (D1).
  await expect(page.getByRole("button", { name: t.customers.lock })).toHaveCount(0);
  await expect(page.getByRole("link", { name: t.customers.traces })).toHaveCount(0);

  core.user = { ...ADMIN_USER };
  await page.reload();
  await expect(page.getByRole("link", { name: t.customers.traces })).toHaveAttribute(
    "href",
    `/admin/traces?user_id=${CUSTOMER_ID}`,
  );
  await page.getByRole("button", { name: t.customers.lock }).click();
  const dialog = page.getByRole("dialog", { name: t.customers.lockTitle });
  await dialog.getByRole("button", { name: t.customers.lockConfirm }).click();
  await expect(dialog.getByText(t.validation.reasonRequired)).toBeVisible();
  await dialog.getByLabel(t.customers.reason).fill("Bom hàng 3 lần");
  await dialog.getByRole("button", { name: t.customers.lockConfirm }).click();
  await expect(dialog).toBeHidden();
  await expect(page.getByText("Tài khoản đang khóa. Lý do: Bom hàng 3 lần")).toBeVisible();
  expect(bodyOf(core, `POST /admin/customers/${CUSTOMER_ID}/lock`)).toEqual({ reason: "Bom hàng 3 lần" });

  await page.getByRole("button", { name: t.customers.unlock }).click();
  await page.getByRole("dialog", { name: t.customers.unlockTitle }).getByRole("button", { name: t.customers.unlock }).click();
  await expect(page.getByRole("button", { name: t.customers.lock })).toBeVisible();
  expect(core.unexpected).toEqual([]);
  expect(errors).toEqual([]);
});

test("C9 WADM-E2: an Admin invites staff, sends the link again and cannot lock herself", async ({ page }) => {
  const { core, state } = await signIn(page);
  const errors = collectErrors(page, ["/admin/staff"]);

  await page.goto("/admin/staff");
  const nav = page.getByRole("navigation", { name: t.nav });
  await expect(nav.getByRole("link", { name: t.staffNav })).toHaveAttribute("aria-current", "page");
  const table = page.getByRole("table", { name: t.staff.table });
  await expect(table.getByRole("row")).toHaveCount(4);
  const self = table.getByRole("button", { name: "Khóa Lê Minh Anh" });
  await expect(self).toBeDisabled();

  await page.getByRole("button", { name: t.staff.invite }).click();
  const dialog = page.getByRole("dialog", { name: t.staff.inviteTitle });
  await dialog.getByLabel(t.staff.fields.email).fill("thuha.ng@gmail.com");
  await dialog.getByLabel(t.staff.fields.fullName).fill("Võ Lan");
  await dialog.getByRole("button", { name: t.staff.inviteSubmit }).click();
  await expect(dialog.getByText(t.staff.emailTaken)).toBeVisible();
  await dialog.getByLabel(t.staff.fields.email).fill("lan@mirra.vn");
  await dialog.getByLabel(t.staff.fields.role).selectOption("ADMIN");
  await dialog.getByRole("button", { name: t.staff.inviteSubmit }).click();
  await expect(dialog).toBeHidden();
  await expect(page.getByText("Đã gửi lời mời tới lan@mirra.vn", { exact: false })).toBeVisible();
  await expect(table.getByRole("row")).toHaveCount(5);
  expect(bodyOf(core, "POST /admin/staff")).toEqual({ email: "lan@mirra.vn", full_name: "Võ Lan", role: "ADMIN" });

  await table.getByRole("button", { name: "Gửi lại lời mời cho Võ Lan" }).click();
  await expect(page.getByText("Đã gửi lại lời mời tới lan@mirra.vn", { exact: false })).toBeVisible();
  expect(state.invitations).toBe(2);

  await table.getByRole("button", { name: "Sửa Trần Thu Trang" }).click();
  const edit = page.getByRole("dialog", { name: t.staff.editTitle });
  await edit.getByLabel(t.staff.fields.phone).fill("0987654321");
  await edit.getByRole("button", { name: t.staff.save }).click();
  await expect(edit).toBeHidden();
  expect(bodyOf(core, `PATCH /admin/staff/${STAFF_USER.id}`)).toEqual({ phone: "0987654321" });
  await expect(table.getByText("0987654321")).toBeVisible();
  expect(core.unexpected).toEqual([]);
  expect(errors).toEqual([]);
});

test("C9 WADM-E3: the invitation link sets a password and leads to the sign-in", async ({ page }) => {
  const core = await mockCore(page);
  mockAdministration(core);
  const errors = collectErrors(page);

  await page.goto("/set-password?token=invite-token");
  await expect(page.getByRole("heading", { name: vi.setPassword.title })).toBeVisible();
  await page.getByLabel(vi.auth.fields.newPassword, { exact: true }).fill("mat-khau-moi-1");
  await page.getByLabel(vi.auth.fields.confirmNewPassword, { exact: true }).fill("mat-khau-moi-1");
  await page.getByRole("button", { name: vi.setPassword.submit }).click();
  await expect(page.getByRole("heading", { name: vi.setPassword.doneTitle })).toBeVisible();
  expect(bodyOf(core, "POST /auth/password/set")).toEqual({ token: "invite-token", password: "mat-khau-moi-1" });
  // The header has a "Đăng nhập" link too.
  await page.getByRole("main").getByRole("link", { name: vi.setPassword.signIn }).click();
  await expect(page).toHaveURL(/\/login\?next=%2Fadmin$/);
  expect(errors).toEqual([]);
});

test("C9 WADM-E4: an Admin switches the report period and downloads the CSV", async ({ page }) => {
  const { core } = await signIn(page);
  const errors = collectErrors(page);

  await page.goto("/admin/reports");
  await expect(page.getByRole("heading", { level: 1, name: t.reports.title })).toBeVisible();
  await expect(page.getByText("1.640.000đ").first()).toBeVisible();
  await expect(page.getByRole("meter", { name: t.reports.budget })).toHaveAttribute("aria-valuenow", "85");
  await expect(page.getByRole("list", { name: t.reports.revenueByDay }).getByRole("listitem")).toHaveCount(3);
  expect(await sidewaysOverflow(page)).toBe(0);

  await page.getByRole("link", { name: t.reports.presets["7d"] }).click();
  await expect(page).toHaveURL("/admin/reports?period=7d");
  await expect(page.getByRole("link", { name: t.reports.presets["7d"] })).toHaveAttribute("aria-current", "page");
  const summary = core.calls.filter((call) => call.route === "GET /admin/reports/summary").at(-1);
  expect(summary?.query).toMatch(/^\?from=\d{4}-\d{2}-\d{2}&to=\d{4}-\d{2}-\d{2}$/);

  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: t.reports.export }).click();
  const file = await download;
  expect(file.suggestedFilename()).toMatch(/^mirra-bao-cao-\d{4}-\d{2}-\d{2}_\d{4}-\d{2}-\d{2}\.csv$/);
  const exported = core.calls.find((call) => call.route === "GET /admin/reports/export");
  expect(exported?.token).toBeTruthy();
  expect(core.unexpected).toEqual([]);
  expect(errors).toEqual([]);
});

test("C9 WADM-E5: an Admin changes settings, bumps the terms with the retention and edits a size chart", async ({ page }) => {
  const { core } = await signIn(page);
  const errors = collectErrors(page, ["/admin/settings/photo.retention_days"]);
  const s = t.settings;

  await page.goto("/admin/settings");
  const tryon = page.getByRole("article", { name: s.keys.tryon_enabled });
  await tryon.getByRole("switch", { name: s.keys.tryon_enabled }).click();
  await tryon.getByRole("button", { name: s.save }).click();
  await expect(tryon.getByText(s.saved)).toBeVisible();
  expect(bodyOf(core, "PUT /admin/settings/tryon.enabled")).toEqual({ value: false });

  const retention = page.getByRole("article", { name: s.keys.photo_retention_days });
  await retention.getByRole("textbox", { name: s.keys.photo_retention_days }).fill("14");
  await retention.getByRole("button", { name: s.save }).click();
  await expect(retention.getByText(s.termsBumpRequired)).toBeVisible();
  await retention.getByRole("combobox", { name: s.termsBumpLabel }).selectOption("2026-12");
  await retention.getByRole("button", { name: s.save }).click();
  await expect(retention.getByText(s.saved)).toBeVisible();
  expect(bodyOf(core, "PUT /admin/settings/photo.retention_days")).toEqual({ value: 14, terms_version: "2026-12" });

  await retention.getByRole("button", { name: s.history }).click();
  const drawer = page.getByRole("dialog", { name: `Lịch sử: ${s.keys.photo_retention_days}` });
  await expect(drawer.getByRole("listitem")).toHaveCount(1);
  await expect(drawer.getByText(ADMIN_USER.full_name, { exact: false })).toBeVisible();
  await page.keyboard.press("Escape");

  const chart = page.getByRole("form", { name: "Bảng size Áo & đầm nữ" });
  await chart.getByRole("textbox", { name: "Ngực (bust), size M" }).fill("86-90");
  await chart.getByRole("button", { name: s.sizeCharts.save }).click();
  await expect(chart.getByText(s.sizeCharts.saved)).toBeVisible();
  expect((bodyOf(core, "PUT /admin/size-charts/5c000000-0000-4000-8000-000000000001") as { name: string }).name).toBe(
    "Áo & đầm nữ",
  );
  expect(core.unexpected).toEqual([]);
  expect(errors).toEqual([]);
});

test("C9 WADM-E6: Staff hide and show a review in the product editor", async ({ page }) => {
  const { core } = await signIn(page, STAFF_USER);
  const catalog = mockCatalogAdmin(core, MEDIA);
  catalog.save({});
  const errors = collectErrors(page);

  await page.goto(`/admin/products/${catalog.state.product!.id}`);
  await page.getByRole("navigation", { name: t.products.editor.sections }).getByRole("link", { name: t.products.reviews }).click();
  const section = page.getByRole("region", { name: t.reviews.title });
  const table = section.getByRole("table", { name: t.reviews.table });
  await expect(table.getByText("Đẹp, giao nhanh.")).toBeVisible();
  await table.getByRole("button", { name: "Ẩn đánh giá của Nguyễn Thu Hà" }).click();
  await expect(table.getByRole("button", { name: "Hiện đánh giá của Nguyễn Thu Hà" })).toBeVisible();
  const patch = core.calls.find((call) => call.route.startsWith("PATCH /admin/reviews/"));
  expect(patch?.body).toEqual({ hidden: true });

  await section.getByRole("button", { name: t.reviews.filters.visible }).click();
  await expect(section.getByText(t.reviews.emptyFiltered)).toBeVisible();
  expect(core.unexpected).toEqual([]);
  expect(errors).toEqual([]);
});
