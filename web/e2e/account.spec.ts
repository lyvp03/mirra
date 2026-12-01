// WID-04: the account screens (S11-S14) in the browser, with the core API mocked.
import { expect, test, type Page } from "@playwright/test";

import vi from "../messages/vi.json";
import { collectErrors, mockCore, problem, sidewaysOverflow, USER } from "./core-mock";

test.use({ timezoneId: "Asia/Ho_Chi_Minh" });

const heading = (page: Page, name: string) => page.getByRole("heading", { name, exact: true });
const field = (page: Page, label: string) => page.getByLabel(label, { exact: true });
const banner = (page: Page) => page.getByRole("complementary", { name: vi.verifyBanner.label });
const accountButton = (page: Page) =>
  page.getByRole("banner").getByRole("button", { name: USER.full_name });
const signInEntry = (page: Page) =>
  page.getByRole("banner").getByRole("link", { name: vi.account.signIn });

async function signIn(page: Page, password = "matkhau12") {
  await field(page, vi.auth.fields.email).fill(USER.email);
  await field(page, vi.auth.fields.password).fill(password);
  await page.getByRole("main").getByRole("button", { name: vi.login.submit }).click();
}

test("signing in, staying signed in after a reload, and signing out", async ({ page }) => {
  const core = await mockCore(page);
  const errors = collectErrors(page);
  await page.goto("/");
  await signInEntry(page).click();
  await expect(heading(page, vi.login.title)).toBeVisible();

  await signIn(page);

  await expect(page).toHaveURL("/");
  await expect(accountButton(page)).toBeVisible();
  await expect(banner(page)).toContainText(vi.verifyBanner.text);

  // The access token is nowhere a script or a later visit could read it.
  const kept = await page.evaluate(() =>
    JSON.stringify([{ ...localStorage }, { ...sessionStorage }, document.cookie]),
  );
  expect(kept).not.toContain("access-");

  await page.reload();
  await expect(accountButton(page)).toBeVisible();

  await accountButton(page).click();
  await expect(page.getByText(USER.email)).toBeVisible();
  await page.getByRole("menuitem", { name: vi.account.signOut }).click();

  await expect(signInEntry(page)).toBeVisible();
  await expect(banner(page)).toHaveCount(0);
  expect(core.calls.find((call) => call.route === "POST /auth/logout")?.token).toMatch(/^access-/);
  expect(core.unexpected).toEqual([]);
  expect(errors).toEqual([]);
});

test("wrong passwords are counted down to a lock with its local time", async ({ page }) => {
  const core = await mockCore(page);
  core.routes["POST /auth/login"] = () =>
    problem(401, "INVALID_CREDENTIALS", { attempts_remaining: 1 });
  await page.goto("/login");

  await signIn(page, "sai-mat-khau");

  await expect(
    page.getByText("Email hoặc mật khẩu không đúng. Còn 1 lần thử trước khi tạm khóa."),
  ).toBeVisible();

  core.routes["POST /auth/login"] = () =>
    problem(429, "LOGIN_TEMPORARILY_LOCKED", { locked_until: "2026-12-01T08:42:00Z" });
  await signIn(page, "sai-mat-khau");

  await expect(page.getByRole("main").getByRole("alert")).toContainText(
    "Tài khoản tạm khóa đến 15:42",
  );
  await expect(page).toHaveURL("/login");
  expect(core.unexpected).toEqual([]);
});

test("registering signs in, asks to check the inbox and can send again", async ({ page }) => {
  const core = await mockCore(page);
  core.routes["POST /auth/register"] = () => ({ status: 201, body: USER });
  core.routes["POST /auth/resend-verification"] = () => ({ status: 202 });
  await page.goto("/register");

  await page.getByRole("button", { name: vi.register.submit }).click();
  await expect(page.getByText(vi.auth.validation.termsRequired)).toBeVisible();

  await field(page, vi.auth.fields.fullName).fill(USER.full_name);
  await field(page, vi.auth.fields.email).fill(USER.email);
  await field(page, vi.auth.fields.password).fill("matkhau12");
  await field(page, vi.auth.fields.confirmPassword).fill("matkhau12");
  await page.getByRole("checkbox").check();
  await page.getByRole("button", { name: vi.register.submit }).click();

  await expect(heading(page, vi.checkInbox.title)).toBeVisible();
  await expect(page.getByRole("main")).toContainText(USER.email);
  await expect(accountButton(page)).toBeVisible();
  await expect(banner(page)).toHaveCount(0); // the screen says it already

  await page.getByRole("button", { name: vi.resend.action }).click();

  await expect(page.getByText(vi.resend.sent)).toBeVisible();
  expect(core.count("POST /auth/register")).toBe(1);
  expect(core.count("POST /auth/resend-verification")).toBe(1);
  await page.getByRole("link", { name: vi.verifyEmail.home }).click();
  await expect(banner(page)).toBeVisible();
  expect(core.unexpected).toEqual([]);
});

test("a taken e-mail is explained at its field", async ({ page }) => {
  const core = await mockCore(page);
  core.routes["POST /auth/register"] = () => problem(409, "EMAIL_TAKEN");
  await page.goto("/register");

  await field(page, vi.auth.fields.fullName).fill(USER.full_name);
  await field(page, vi.auth.fields.email).fill(USER.email);
  await field(page, vi.auth.fields.password).fill("matkhau12");
  await field(page, vi.auth.fields.confirmPassword).fill("matkhau12");
  await page.getByRole("checkbox").check();
  await page.getByRole("button", { name: vi.register.submit }).click();

  await expect(field(page, vi.auth.fields.email)).toHaveAttribute("aria-invalid", "true");
  await expect(page.getByRole("link", { name: "đặt lại mật khẩu" })).toBeVisible();
});

test("opening the verification link while signed in verifies once", async ({ page }) => {
  const core = await mockCore(page, true);
  core.routes["POST /auth/verify-email"] = () => {
    core.user.email_verified = true;
    return { status: 204 };
  };

  await page.goto("/verify-email?token=abc");

  await expect(heading(page, vi.verifyEmail.successTitle)).toBeVisible();
  await expect(accountButton(page)).toBeVisible();
  await expect.poll(() => core.count("POST /auth/refresh")).toBe(2); // restore, then verified
  await page.getByRole("link", { name: vi.verifyEmail.home }).click();
  await expect(page).toHaveURL("/");
  await expect(accountButton(page)).toBeVisible();
  await expect(banner(page)).toHaveCount(0);
  expect(core.count("POST /auth/verify-email")).toBe(1);
  expect(core.unexpected).toEqual([]);
});

test("a used verification link sends a guest to sign in", async ({ page }) => {
  const core = await mockCore(page);
  core.routes["POST /auth/verify-email"] = () => problem(400, "TOKEN_INVALID_OR_EXPIRED");

  await page.goto("/verify-email?token=used");

  await expect(heading(page, vi.verifyEmail.invalidTitle)).toBeVisible();
  await page.getByRole("main").getByRole("link", { name: vi.verifyEmail.signIn }).click();
  await expect(heading(page, vi.login.title)).toBeVisible();
  expect(core.count("POST /auth/verify-email")).toBe(1);
});

test("a forgotten password is reset through the e-mailed link", async ({ page }) => {
  const core = await mockCore(page);
  core.routes["POST /auth/password/forgot"] = () => ({ status: 202 });
  core.routes["POST /auth/password/reset"] = () => ({ status: 204 });
  await page.goto("/login");
  await page.getByRole("link", { name: vi.login.forgot }).click();
  await expect(heading(page, vi.resetPassword.forgotTitle)).toBeVisible();

  await field(page, vi.auth.fields.email).fill(USER.email);
  await page.getByRole("button", { name: vi.resetPassword.forgotSubmit }).click();
  await expect(page.getByText(vi.resetPassword.forgotSent)).toBeVisible();

  await page.goto("/reset-password?token=abc");
  await field(page, vi.auth.fields.newPassword).fill("matkhaumoi1");
  await field(page, vi.auth.fields.confirmNewPassword).fill("matkhaumoi");
  await page.getByRole("button", { name: vi.resetPassword.submit }).click();
  await expect(page.getByText(vi.auth.validation.passwordMismatch)).toBeVisible();

  await field(page, vi.auth.fields.confirmNewPassword).fill("matkhaumoi1");
  await page.getByRole("button", { name: vi.resetPassword.submit }).click();

  await expect(heading(page, vi.resetPassword.doneTitle)).toBeVisible();
  expect(core.calls.find((call) => call.route === "POST /auth/password/reset")?.body).toEqual({
    token: "abc",
    new_password: "matkhaumoi1",
  });
  expect(core.unexpected).toEqual([]);
});

test("an expired reset link offers a new one", async ({ page }) => {
  const core = await mockCore(page);
  core.routes["POST /auth/password/reset"] = () => problem(400, "TOKEN_INVALID_OR_EXPIRED");
  await page.goto("/reset-password?token=old");

  await field(page, vi.auth.fields.newPassword).fill("matkhaumoi1");
  await field(page, vi.auth.fields.confirmNewPassword).fill("matkhaumoi1");
  await page.getByRole("button", { name: vi.resetPassword.submit }).click();
  await page.getByRole("link", { name: vi.resetPassword.requestNew }).click();

  await expect(heading(page, vi.resetPassword.forgotTitle)).toBeVisible();
});

test("tabs refresh one after another, and sign out together", async ({ context }) => {
  const core = await mockCore(context, true);
  let running = 0;
  let most = 0;
  const answer = core.routes["POST /auth/refresh"];
  core.routes["POST /auth/refresh"] = async (body) => {
    most = Math.max(most, ++running);
    await new Promise((done) => setTimeout(done, 250));
    running -= 1;
    return answer(body);
  };
  const first = await context.newPage();
  const second = await context.newPage();
  const third = await context.newPage();
  const pages = [first, second, third];

  await Promise.all(pages.map((page) => page.goto("/")));
  for (const page of pages) await expect(accountButton(page)).toBeVisible();

  expect(most).toBe(1);
  expect(core.count("POST /auth/refresh")).toBe(3);

  await first.bringToFront();
  await accountButton(first).click();
  await first.getByRole("menuitem", { name: vi.account.signOut }).click();

  for (const page of pages) await expect(signInEntry(page)).toBeVisible();
});

for (const path of [
  "/login",
  "/register",
  "/reset-password",
  "/reset-password?token=abc",
  "/verify-email?token=used",
]) {
  test(`${path} opens without errors or sideways scrolling`, async ({ page }) => {
    const core = await mockCore(page);
    core.routes["POST /auth/verify-email"] = () => ({ status: 204 });
    const errors = collectErrors(page);

    await page.goto(path);

    await expect(page.getByRole("main").getByRole("heading", { level: 1 })).toBeVisible();
    await expect(signInEntry(page)).toBeVisible();
    expect(await sidewaysOverflow(page)).toBeLessThanOrEqual(0);
    expect(core.unexpected).toEqual([]);
    expect(errors).toEqual([]);
  });
}
