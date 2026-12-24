// C9 WADM-04: the settings A11 (UC27; plan C9 section 5, D20-D23): groups, an editor per kind,
// the default and the last change, Save and "Khôi phục mặc định", the history drawer, the
// warnings (terms, retention with its terms bump, budget under this month's spend), and the size
// chart editor. Against a fake core-api.
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { vietnamToday } from "@/lib/admin/report-period";
import { ADMIN, STAFF } from "@/test/admin";
import { ADMIN_ID, pageOf, reportSummary, settingItems, SIZE_CHART_ID, sizeChart } from "@/test/administration";
import { fakeCore, json, problem, signedInRoutes, type Call } from "@/test/core";
import { renderApp } from "@/test/render";

import vi_ from "../../../messages/vi.json";
import { SettingsScreen } from "./settings";

vi.mock("next/navigation", () => ({
  usePathname: () => "/admin/settings",
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
}));

const t = vi_.admin.settings;
const put = (key: string) => `PUT /admin/settings/${key}`;

function admin(routes: Record<string, (call: Call) => Response> = {}) {
  return fakeCore({
    ...signedInRoutes(ADMIN),
    "GET /admin/settings": () => json(200, { items: settingItems() }),
    "GET /admin/size-charts": () => json(200, { items: [{ id: SIZE_CHART_ID, name: "Áo & đầm nữ" }] }),
    [`GET /admin/size-charts/${SIZE_CHART_ID}`]: () => json(200, sizeChart()),
    ...routes,
  });
}

/** The card of one setting, by its name. */
async function card(name: string) {
  return within(await screen.findByRole("article", { name }));
}

describe("the settings A11 (C9 WADM-04)", () => {
  it("is the Admin's only", async () => {
    const core = fakeCore(signedInRoutes(STAFF));
    renderApp(<SettingsScreen />, core);

    expect(await screen.findByText(vi_.admin.adminOnly)).toBeInTheDocument();
    expect(core.count("GET /admin/settings")).toBe(0);
  });

  it("groups the keys and shows each with its default, its last change and the public badge", async () => {
    renderApp(<SettingsScreen />, admin());

    expect(await screen.findByRole("heading", { level: 2, name: t.groups.shipping })).toBeInTheDocument();
    const retention = await card(t.keys.photo_retention_days);
    expect(retention.getByText(t.public)).toBeInTheDocument();
    expect(retention.getByText("photo.retention_days")).toBeInTheDocument();
    expect(retention.getByText(t.default).nextSibling).toHaveTextContent("30");
    expect(retention.getByText(t.changed).nextSibling).toHaveTextContent("Lê Minh Anh");
    const budget = await card(t.keys.ai_budget_usd_month);
    expect(budget.queryByText(t.public)).not.toBeInTheDocument();
    expect(budget.getByText(t.changed).nextSibling).toHaveTextContent(t.neverChanged);
  });

  it("saves a switch, and says when nothing changed", async () => {
    let changed = true;
    const core = admin({
      [put("tryon.enabled")]: () => {
        const answer = { key: "tryon.enabled", value: false, public: true, changed };
        changed = false;
        return json(200, answer);
      },
    });
    renderApp(<SettingsScreen />, core);

    const tryon = await card(t.keys.tryon_enabled);
    const save = tryon.getByRole("button", { name: t.save });
    expect(save).toBeDisabled();
    fireEvent.click(tryon.getByRole("switch", { name: t.keys.tryon_enabled }));
    fireEvent.click(save);

    expect(await tryon.findByText(t.saved)).toBeInTheDocument();
    expect(core.calls.find((call) => call.route === put("tryon.enabled"))?.body).toEqual({ value: false });
  });

  it("edits a contact channel (ADR 0046): its pattern checked here, empty allowed to hide it", async () => {
    // As Pydantic writes `support.phone` (core_api/domain/settings.py).
    const phone = {
      key: "support.phone",
      group: "support",
      value: "0912 345 678",
      default: "",
      public: true,
      schema: { maxLength: 20, pattern: "^(?:\\+?\\d[\\d .]{6,18}\\d)?$", type: "string" },
      updated_at: null,
      updated_by: null,
    };
    const core = admin({
      "GET /admin/settings": () => json(200, { items: [...settingItems(), phone] }),
      [put("support.phone")]: () => json(200, { key: "support.phone", value: "", public: true, changed: true }),
    });
    renderApp(<SettingsScreen />, core);

    expect(await screen.findByRole("heading", { level: 2, name: t.groups.support })).toBeInTheDocument();
    const card_ = await card(t.keys.support_phone);
    expect(card_.getByText(t.help.support_phone)).toBeInTheDocument();
    // The empty default reads as empty, not as nothing.
    expect(card_.getByText(t.default).nextSibling).toHaveTextContent(t.notSet);
    const input = card_.getByRole("textbox", { name: t.keys.support_phone });
    const save = card_.getByRole("button", { name: t.save });

    fireEvent.change(input, { target: { value: "gọi em" } });
    expect(input).toHaveAccessibleDescription(t.errors.pattern);
    expect(save).toBeDisabled();

    fireEvent.change(input, { target: { value: "" } });
    expect(input).not.toHaveAttribute("aria-invalid");
    fireEvent.click(save);
    expect(await card_.findByText(t.saved)).toBeInTheDocument();
    expect(core.calls.find((call) => call.route === put("support.phone"))?.body).toEqual({ value: "" });
  });

  it("checks a number against its bounds before saving", async () => {
    renderApp(<SettingsScreen />, admin());

    const retention = await card(t.keys.photo_retention_days);
    const input = retention.getByRole("textbox", { name: t.keys.photo_retention_days });
    expect(input).toHaveAccessibleDescription(t.between.replace("{min}", "1").replace("{max}", "30"));
    fireEvent.change(input, { target: { value: "45" } });

    expect(input).toHaveAccessibleDescription(t.errors.max.replace("{max}", "30"));
    expect(input).toHaveAttribute("aria-invalid", "true");
    expect(retention.getByRole("button", { name: t.save })).toBeDisabled();
  });

  it("raises the retention only together with a newer terms version (D20)", async () => {
    const core = admin({
      [put("photo.retention_days")]: ({ body }) =>
        (body as { terms_version?: string }).terms_version
          ? json(200, { key: "photo.retention_days", value: 14, public: true, changed: true })
          : problem(422, "INVALID_SETTING_VALUE", { reason: "TERMS_BUMP_REQUIRED" }),
    });
    renderApp(<SettingsScreen />, core);

    const retention = await card(t.keys.photo_retention_days);
    fireEvent.change(retention.getByRole("textbox", { name: t.keys.photo_retention_days }), { target: { value: "14" } });
    expect(retention.getByText(t.retentionRaise)).toBeInTheDocument();
    fireEvent.click(retention.getByRole("button", { name: t.save }));
    expect(await retention.findByText(t.termsBumpRequired)).toBeInTheDocument();

    const bump = retention.getByRole("combobox", { name: t.termsBumpLabel });
    expect(within(bump).getAllByRole("option").map((option) => option.textContent)).toEqual([t.termsBumpNone, "2026-12", "2026-12-modal", "2026-12-openai"]);
    fireEvent.change(bump, { target: { value: "2026-12" } });
    fireEvent.click(retention.getByRole("button", { name: t.save }));

    expect(await retention.findByText(t.saved)).toBeInTheDocument();
    expect(core.calls.filter((call) => call.route === put("photo.retention_days")).map((call) => call.body)).toEqual([
      { value: 14 },
      { value: 14, terms_version: "2026-12" },
    ]);
  });

  it("offers only terms versions with a text and warns that customers accept again", async () => {
    renderApp(<SettingsScreen />, admin());

    const terms = await card(t.keys.tryon_terms_version);
    const select = terms.getByRole("combobox", { name: t.keys.tryon_terms_version });
    expect(within(select).getAllByRole("option").map((option) => option.textContent)).toEqual(["2026-11", "2026-12", "2026-12-modal", "2026-12-openai"]);
    expect(terms.queryByText(t.termsWarning)).not.toBeInTheDocument();
    fireEvent.change(select, { target: { value: "2026-12" } });
    expect(terms.getByText(t.termsWarning)).toBeInTheDocument();
  });

  it("warns when the budget falls under this month's spend", async () => {
    const today = vietnamToday();
    const core = admin({
      [`GET /admin/reports/summary?from=${today.slice(0, 7)}-01&to=${today}`]: () => json(200, reportSummary()),
    });
    renderApp(<SettingsScreen />, core);

    const budget = await card(t.keys.ai_budget_usd_month);
    fireEvent.change(budget.getByRole("textbox", { name: t.keys.ai_budget_usd_month }), { target: { value: "50" } });
    expect(await budget.findByText(/85,00/)).toHaveTextContent(t.budgetWarning.split(" (")[0]);
    fireEvent.change(budget.getByRole("textbox", { name: t.keys.ai_budget_usd_month }), { target: { value: "120" } });
    await waitFor(() => expect(budget.queryByText(/85,00/)).not.toBeInTheDocument());
  });

  it("edits the fee tiers as a table, an empty distance meaning any", async () => {
    const core = admin({
      [put("shipping.tiers")]: ({ body }) =>
        json(200, { key: "shipping.tiers", value: (body as { value: unknown }).value, public: false, changed: true }),
    });
    renderApp(<SettingsScreen />, core);

    const tiers = await card(t.keys.shipping_tiers);
    fireEvent.click(tiers.getByRole("button", { name: t.addRow }));
    const cell = (field: string, row: number) =>
      tiers.getByRole("textbox", { name: t.cell.replace("{field}", field).replace("{row}", String(row)) });
    fireEvent.change(cell(t.fields.max_km, 2), { target: { value: "30" } });
    fireEvent.change(cell(t.fields.fee, 2), { target: { value: "25000" } });
    fireEvent.change(cell(t.fields.fee, 3), { target: { value: "40000" } });
    expect(cell(t.fields.max_km, 3)).toHaveAttribute("placeholder", t.noLimit);
    fireEvent.click(tiers.getByRole("button", { name: t.save }));

    await tiers.findByText(t.saved);
    expect(core.calls.find((call) => call.route === put("shipping.tiers"))?.body).toEqual({
      value: [
        { max_km: 10, fee: 18000 },
        { max_km: 30, fee: 25000 },
        { max_km: null, fee: 40000 },
      ],
    });
  });

  it("fills the default back, and shows the history of a key in a drawer", async () => {
    const core = admin({
      "GET /admin/settings/photo.retention_days/history?page=1&page_size=10": () =>
        json(
          200,
          pageOf([{ value: 7, previous: 30, created_at: "2026-12-01T03:00:00Z", actor: { id: ADMIN_ID, full_name: "Lê Minh Anh" } }]),
        ),
    });
    renderApp(<SettingsScreen />, core);

    const retention = await card(t.keys.photo_retention_days);
    fireEvent.click(retention.getByRole("button", { name: t.restore }));
    expect(retention.getByRole("textbox", { name: t.keys.photo_retention_days })).toHaveValue("30");
    expect(retention.getByText(t.defaultFilled)).toBeInTheDocument();

    fireEvent.click(retention.getByRole("button", { name: t.history }));
    const drawer = await screen.findByRole("dialog", { name: t.historyTitle.replace("{name}", t.keys.photo_retention_days) });
    const row = await within(drawer).findByRole("listitem");
    expect(row).toHaveTextContent("Lê Minh Anh");
    expect(row).toHaveTextContent(`${t.historyBefore} 30`);
    expect(row).toHaveTextContent(`${t.historyAfter} 7`);
  });

  it("edits a size chart and saves it", async () => {
    const s = t.sizeCharts;
    const core = admin({
      [`PUT /admin/size-charts/${SIZE_CHART_ID}`]: ({ body }) => json(200, { id: SIZE_CHART_ID, ...(body as object) }),
    });
    renderApp(<SettingsScreen />, core);

    const form = within(await screen.findByRole("form", { name: s.formOf.replace("{name}", "Áo & đầm nữ") }));
    const bust = vi_.sizeGuide.measures.bust;
    fireEvent.change(form.getByRole("textbox", { name: s.cell.replace("{name}", `${bust} (bust)`).replace("{size}", "M") }), {
      target: { value: "86-90" },
    });
    fireEvent.click(form.getByRole("button", { name: s.addRow }));
    fireEvent.click(form.getByRole("button", { name: s.save }));
    expect(await form.findByText(s.errors.sizes)).toBeInTheDocument();

    fireEvent.change(form.getByRole("textbox", { name: s.sizeOf.replace("{row}", "3") }), { target: { value: "L" } });
    fireEvent.click(form.getByRole("button", { name: s.save }));
    expect(await form.findByText(s.saved)).toBeInTheDocument();
    expect(core.calls.find((call) => call.route.startsWith("PUT /admin/size-charts"))?.body).toEqual({
      name: "Áo & đầm nữ",
      measurements: {
        measures: ["bust", "waist"],
        rows: [
          { size: "S", bust: "82-85", waist: "62-66", weight_kg: "40-47" },
          { size: "M", bust: "86-90", waist: "67-71", weight_kg: "47-54" },
          { size: "L" },
        ],
      },
    });
  });
});
