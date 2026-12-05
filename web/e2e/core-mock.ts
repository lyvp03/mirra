// The core API as the browser tests see it. The production build calls it at /api/v1.
import type { BrowserContext, Page, Route } from "@playwright/test";

import {
  adminReview,
  CUSTOMER_ID,
  customerDetail,
  pageOf,
  reportSummary,
  settingItems,
  SIZE_CHART_ID,
  sizeChart,
  STAFF_ROWS,
  staffRow,
} from "../src/test/administration-data.mjs";
import { CATEGORIES } from "../src/test/catalog-data.mjs";
import { adminFaq, adminProduct, PRODUCT_ID, SIZE_CHARTS } from "../src/test/products-data.mjs";

export const USER = {
  id: "5f0c1f0e-0000-4000-8000-000000000001",
  email: "thuha.ng@gmail.com",
  full_name: "Nguyễn Thu Hà",
  phone: null as string | null,
  role: "CUSTOMER",
  email_verified: false,
};

type Answer = {
  status: number;
  body?: unknown;
  /** A `text/event-stream` body instead of JSON (`GET /orders/{code}/payment/stream`). */
  sse?: string;
  /** Any other body, e.g. the report's CSV (plan C9), with its type and headers. */
  file?: { body: string; contentType: string; headers?: Record<string, string> };
};
/** `raw`: the body as text when it is not JSON (a multipart upload, plan C8). */
type Handler = (body: unknown, url?: URL, raw?: string | null) => Answer | Promise<Answer>;

export const problem = (status: number, code: string, extra: object = {}): Answer => ({
  status,
  body: { code, status, ...extra },
});

/** A stream of `payment.status` frames that then ends (the browser opens it again after 1 s). */
export const stream = (frames: string): Answer => ({ status: 200, sse: frames });

/**
 * A guest until `signedIn` is set (as a successful login does). Change `routes` to script an
 * endpoint; `unexpected` collects requests nobody answers.
 */
export async function mockCore(target: Page | BrowserContext, signedIn = false) {
  let issued = 0;
  const core = {
    signedIn,
    user: { ...USER },
    calls: [] as {
      route: string;
      token: string | null;
      body: unknown;
      /** `Idempotency-Key` (cart merge, orders) and `X-Order-Token` (a guest's order), if sent. */
      key: string | null;
      orderToken: string | null;
      query: string;
      /** The body as text when it is not JSON, e.g. `multipart/form-data`. */
      raw: string | null;
    }[],
    unexpected: [] as string[],
    routes: {} as Record<string, Handler>,
    count: (route: string) => core.calls.filter((call) => call.route === route).length,
  };
  const token = (): Answer => ({
    status: 200,
    body: { access_token: `access-${++issued}`, token_type: "Bearer", expires_in: 900 },
  });
  core.routes = {
    "POST /auth/refresh": () => (core.signedIn ? token() : problem(401, "UNAUTHENTICATED")),
    "GET /me": () => ({ status: 200, body: core.user }),
    "POST /auth/login": () => {
      core.signedIn = true;
      return token();
    },
    "POST /auth/logout": () => {
      core.signedIn = false;
      return { status: 204 };
    },
    // The header reads the cart of a signed-in Customer (C4); an empty one unless a test says.
    "GET /cart": () =>
      core.signedIn
        ? { status: 200, body: { items: [], subtotal: 0 } }
        : problem(401, "UNAUTHENTICATED"),
  };

  await target.route("**/api/v1/**", async (route: Route) => {
    const request = route.request();
    const url = new URL(request.url());
    const path = url.pathname.replace("/api/v1", "");
    const name = `${request.method()} ${path}`;
    // `postDataJSON` throws on a multipart body (a photo upload): such a body is kept as text.
    const multipart = ((await request.headerValue("content-type")) ?? "").startsWith("multipart/");
    const raw = multipart ? (request.postDataBuffer()?.toString("utf8") ?? null) : null;
    const body: unknown = multipart ? null : request.postDataJSON();
    const bearer = (await request.headerValue("authorization"))?.replace("Bearer ", "") ?? null;
    core.calls.push({
      route: name,
      token: bearer,
      body,
      key: await request.headerValue("idempotency-key"),
      orderToken: await request.headerValue("x-order-token"),
      query: url.search,
      raw,
    });
    const handler = core.routes[name];
    if (!handler) core.unexpected.push(name);
    const answer = handler ? await handler(body, url, raw) : problem(404, "NOT_FOUND");
    if (answer.file) {
      await route.fulfill({ status: answer.status, ...answer.file });
      return;
    }
    if (answer.sse !== undefined) {
      await route.fulfill({ status: answer.status, contentType: "text/event-stream", body: answer.sse });
      return;
    }
    await route.fulfill({
      status: answer.status,
      contentType: answer.status < 400 ? "application/json" : "application/problem+json",
      body: answer.status === 204 ? "" : JSON.stringify(answer.body ?? null),
    });
  });
  return core;
}

/**
 * Console and page errors, except the browser's own note about a guest's refused refresh, and
 * about the refusals a test scripts on purpose (`refused`: paths of core-api, like `/me/password`).
 */
export function collectErrors(page: Page, refused: string[] = []): string[] {
  const errors: string[] = [];
  const expected = ["/auth/refresh", ...refused].map((path) => `/api/v1${path}`);
  page.on("console", (message) => {
    if (message.type() !== "error") return;
    const url = message.location().url;
    const scripted =
      expected.some((path) => url.endsWith(path)) && /status of 4\d\d/.test(message.text());
    if (!scripted) errors.push(message.text());
  });
  page.on("pageerror", (error) => errors.push(error.message));
  return errors;
}

export function sidewaysOverflow(page: Page): Promise<number> {
  return page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
}

type Core = Awaited<ReturnType<typeof mockCore>>;
type Body = Record<string, unknown>;
type Variant = { id: string; sku: string; color: string; color_hex: string | null; size: string; weight_gram: number; stock: number; has_history: boolean };
type Image = { id: string; url: string; color: string | null; kind: "MODEL" | "FLAT_LAY"; position: number; is_tryon_reference: boolean };
type Promotion = { id: string; product_id: string; sale_price: number; starts_at: string; ends_at: string; state: string };
type Faq = ReturnType<typeof adminFaq>;
type Product = Omit<ReturnType<typeof adminProduct>, "variants" | "images" | "colours" | "price" | "sale_price" | "thumbnail_url" | "publish_missing" | "material" | "size_chart" | "name_vi"> & {
  name_vi: string | null;
  material: string | null;
  size_chart: { id: string; name: string } | null;
  price: number | null;
  sale_price: number | null;
  thumbnail_url: string | null;
  variants: Variant[];
  images: Image[];
  colours: { color: string; color_hex: string | null; has_reference: boolean }[];
  publish_missing: string[];
};

/** A text part of a multipart body, e.g. `kind` of a photo upload. */
export function formField(raw: string | null | undefined, name: string): string | null {
  const match = new RegExp(`name="${name}"\\r\\n\\r\\n([^\\r]*)`).exec(raw ?? "");
  return match ? match[1] : null;
}

/**
 * The staff product, promotion and FAQ routes of plan C8 section 2 (and C3 for the FAQs) over one
 * product in `state`, with the rules of section 4 a browser test meets: publishing needs a price,
 * a variant and a photo (`NOT_PUBLISHABLE`), try-on needs a reference per colour
 * (`FLAT_LAY_REQUIRED`), promotions may not overlap (`PROMOTION_OVERLAP`).
 */
export function mockCatalogAdmin(core: Core, media: string) {
  const state = {
    product: null as Product | null,
    promotions: [] as Promotion[],
    faqs: [adminFaq(), adminFaq({ id: "fa900000-0000-4000-8000-000000000002", kind: "POLICY", question: "Đổi trả trong bao lâu?" })] as Faq[],
    uploads: 0,
  };
  const productPath = `/admin/products/${PRODUCT_ID}`;
  const now = () => new Date().toISOString();

  /** What core derives: colours, references, the missing pieces, the counts. */
  const derive = (product: Product): Product => {
    const names = [...new Set(product.variants.map((variant) => variant.color))];
    const reference = (color: string) =>
      product.images.find((image) => image.color === color && image.kind === "FLAT_LAY") ??
      product.images.filter((image) => image.color === color && image.kind === "MODEL").sort((a, b) => a.position - b.position)[0] ??
      product.images.find((image) => image.color === null);
    const references = new Set(names.map((name) => reference(name)?.id).filter(Boolean));
    const missing = [
      ...(product.price === null ? ["PRICE"] : []),
      ...(product.variants.length ? [] : ["VARIANT"]),
      ...(product.images.length ? [] : ["IMAGE"]),
    ];
    const active = state.promotions.find((promotion) => promotion.state === "ACTIVE");
    return {
      ...product,
      colours: names.map((name) => ({
        color: name,
        color_hex: product.variants.find((variant) => variant.color === name)?.color_hex ?? null,
        has_reference: Boolean(reference(name)),
      })),
      images: product.images.map((image) => ({ ...image, is_tryon_reference: references.has(image.id) })),
      publish_missing: missing,
      variant_count: product.variants.length,
      stock_total: product.variants.reduce((sum, variant) => sum + variant.stock, 0),
      thumbnail_url: product.images[0]?.url ?? null,
      sale_price: active && product.price !== null ? Math.min(active.sale_price, product.price) : null,
      updated_at: now(),
    };
  };
  const answer = (status = 200): Answer => ({ status, body: state.product });
  const save = (product: Product) => {
    state.product = derive(product);
    return state.product;
  };
  /** `AdminProductRow`: the product without what only the editor reads. */
  const ROW_KEYS = ["id", "slug", "name", "name_vi", "category", "status", "price", "sale_price", "try_on_enabled", "ai_generated", "variant_count", "stock_total", "thumbnail_url", "updated_at"] as const;
  const row = (product: Product) => Object.fromEntries(ROW_KEYS.map((key) => [key, product[key]]));

  core.routes["GET /categories"] = () => ({ status: 200, body: { items: CATEGORIES } });
  core.routes["GET /admin/size-charts"] = () => ({ status: 200, body: { items: SIZE_CHARTS } });
  // The editor's "Đánh giá" section (plan C9 D14): none unless `mockAdministration` has some.
  core.routes["GET /admin/reviews"] ??= () => ({ status: 200, body: { items: [], page: 1, page_size: 20, total: 0 } });
  core.routes["GET /admin/products"] = (_body, url) => {
    const params = url?.searchParams;
    const items = (state.product ? [state.product] : [])
      .filter((product) => !params?.get("status") || product.status === params.get("status"))
      .filter((product) => !params?.get("category") || params.get("category")!.split(",").includes(product.category.slug))
      .filter((product) => params?.get("priced") !== "false" || product.price === null)
      .filter((product) => !params?.get("q") || product.name.toLowerCase().includes(params.get("q")!.toLowerCase()))
      .map(row);
    return { status: 200, body: { items, page: 1, page_size: 20, total: items.length } };
  };
  core.routes["POST /admin/products"] = (body) => {
    const sent = body as Body;
    const category = CATEGORIES.find((item) => item.slug === sent.category)!;
    save({
      ...(adminProduct(media) as unknown as Product),
      name: sent.name as string,
      name_vi: (sent.name_vi as string | undefined) ?? null,
      slug: (sent.slug as string | undefined) ?? "linen-shirt-dress",
      category,
      description: sent.description as string,
      material: (sent.material as string | undefined) ?? null,
      ai_generated: Boolean(sent.ai_generated),
      variants: [],
      images: [],
    });
    return answer(201);
  };
  core.routes[`GET ${productPath}`] = () => (state.product ? answer() : problem(404, "NOT_FOUND"));
  core.routes[`PATCH ${productPath}`] = (body) => {
    const product = state.product!;
    const sent = body as Body;
    if (sent.status === "PUBLISHED" && (product.price === null || !product.variants.length || !product.images.length)) {
      return problem(409, "NOT_PUBLISHABLE", { missing: derive(product).publish_missing });
    }
    save({ ...product, ...(sent as Partial<Product>) });
    return answer();
  };
  core.routes[`POST ${productPath}/variants`] = (body) => {
    const product = state.product!;
    const sent = body as Body;
    const colours = [...new Set(product.variants.map((variant) => variant.color))];
    const index = (colours.includes(sent.color as string) ? colours.indexOf(sent.color as string) : colours.length) + 1;
    const variant: Variant = {
      id: `7a110000-0000-4000-8000-${String(product.variants.length + 10).padStart(12, "0")}`,
      sku: (sent.sku as string | undefined) ?? `MR031-C${index}-${sent.size as string}`,
      color: sent.color as string,
      color_hex: product.variants.find((other) => other.color === sent.color)?.color_hex ?? ((sent.color_hex as string | undefined) ?? null),
      size: sent.size as string,
      weight_gram: (sent.weight_gram as number | undefined) ?? 300,
      stock: (sent.stock as number | undefined) ?? 0,
      has_history: Boolean(sent.stock),
    };
    save({ ...product, variants: [...product.variants, variant] });
    return { status: 201, body: variant };
  };
  core.routes[`POST ${productPath}/images`] = (_body, _url, raw) => {
    const product = state.product!;
    const color = formField(raw, "color");
    state.uploads += 1;
    const image: Image = {
      id: `1ae90000-0000-4000-8000-${String(state.uploads).padStart(12, "0")}`,
      url: `${media}/products/linh-lan-1.webp`,
      color,
      kind: (formField(raw, "kind") as Image["kind"]) ?? "MODEL",
      position: product.images.filter((other) => other.color === color).length,
      is_tryon_reference: false,
    };
    const saved = save({ ...product, images: [...product.images, image] });
    return { status: 201, body: saved.images.find((other) => other.id === image.id) };
  };
  core.routes[`PUT ${productPath}/try-on`] = (body) => {
    const product = state.product!;
    const enabled = Boolean((body as Body).enabled);
    if (enabled && product.category.slot === "ACCESSORY") {
      return problem(409, "FLAT_LAY_REQUIRED", { reason: "ACCESSORY", colors: [] });
    }
    const colors = product.colours.filter((colour) => !colour.has_reference).map((colour) => colour.color);
    if (enabled && colors.length) return problem(409, "FLAT_LAY_REQUIRED", { reason: "MISSING_REFERENCE", colors });
    save({ ...product, try_on_enabled: enabled });
    return answer();
  };
  core.routes[`PUT ${productPath}/price`] = (body) => {
    if (core.user.role !== "ADMIN") return problem(403, "FORBIDDEN");
    const sent = body as { price: number; publish: boolean };
    const priced = { ...state.product!, price: sent.price };
    if (sent.publish && (!priced.variants.length || !priced.images.length)) {
      return problem(409, "NOT_PUBLISHABLE", { missing: derive(priced).publish_missing });
    }
    save({ ...priced, status: sent.publish ? "PUBLISHED" : priced.status });
    return answer();
  };
  core.routes[`GET ${productPath}/promotions`] = () => ({ status: 200, body: { items: state.promotions } });
  core.routes[`POST ${productPath}/promotions`] = (body) => {
    const sent = body as { sale_price: number; starts_at: string; ends_at: string };
    const clash = state.promotions.find(
      (other) => other.state !== "ENDED" && sent.starts_at < other.ends_at && other.starts_at < sent.ends_at,
    );
    if (clash) return problem(409, "PROMOTION_OVERLAP", { promotion_id: clash.id });
    const promotion: Promotion = {
      id: `960e0000-0000-4000-8000-${String(state.promotions.length + 10).padStart(12, "0")}`,
      product_id: PRODUCT_ID,
      ...sent,
      state: sent.starts_at <= now() && now() < sent.ends_at ? "ACTIVE" : "SCHEDULED",
    };
    state.promotions = [promotion, ...state.promotions];
    save(state.product!);
    return { status: 201, body: promotion };
  };

  core.routes["GET /admin/faqs"] = (_body, url) => ({
    status: 200,
    body: { items: state.faqs.filter((faq) => faq.kind === (url?.searchParams.get("kind") ?? faq.kind)) },
  });
  core.routes["POST /admin/faqs"] = (body) => {
    const faq = { ...adminFaq(body as Partial<Faq>), id: `fa900000-0000-4000-8000-${String(state.faqs.length + 10).padStart(12, "0")}`, updated_at: now() };
    state.faqs = [...state.faqs, faq];
    return { status: 201, body: faq };
  };
  for (const faq of state.faqs) {
    core.routes[`PATCH /admin/faqs/${faq.id}`] = (body) => {
      const index = state.faqs.findIndex((other) => other.id === faq.id);
      state.faqs[index] = { ...state.faqs[index], ...(body as Partial<Faq>), updated_at: now() };
      return { status: 200, body: state.faqs[index] };
    };
    core.routes[`DELETE /admin/faqs/${faq.id}`] = () => {
      state.faqs = state.faqs.filter((other) => other.id !== faq.id);
      return { status: 204 };
    };
  }
  return { state, save: (change: Partial<Product>) => save({ ...(state.product ?? (adminProduct(media) as unknown as Product)), ...change }) };
}

type Row = Record<string, unknown>;

/**
 * The administration routes of plan C9 section 2 over `state`, with the rules a browser test
 * meets (section 4, ADR 0030): Admin-only routes answer FORBIDDEN to Staff; a lock needs a reason
 * for a customer; nobody locks or demotes herself (SELF) nor the last active Admin (LAST_ADMIN);
 * a used e-mail is EMAIL_TAKEN; raising `photo.retention_days` needs a newer `terms_version`
 * (TERMS_BUMP_REQUIRED); reviews are hidden and shown.
 */
export function mockAdministration(core: Core) {
  const now = () => new Date().toISOString();
  const state = {
    customer: customerDetail() as Row,
    staff: STAFF_ROWS.map((row) => ({ ...row })) as Row[],
    settings: settingItems() as Row[],
    history: {} as Record<string, Row[]>,
    chart: sizeChart() as Row,
    reviews: [adminReview()] as Row[],
    invitations: 0,
  };
  const admin = () => core.user.role === "ADMIN";
  const forbidden = () => problem(403, "FORBIDDEN");
  const refuse = (reason: string) => problem(422, "VALIDATION_ERROR", { reason, errors: [] });
  /** `CustomerRow`: the detail without its orders. */
  const rowOf = (detail: Row) =>
    Object.fromEntries(Object.entries(detail).filter(([key]) => key !== "recent_orders" && key !== "orders_by_status"));
  const activeAdmins = () => state.staff.filter((row) => row.role === "ADMIN" && row.status === "ACTIVE").length;

  core.routes["GET /admin/customers"] = (_body, url) => {
    const q = url?.searchParams.get("q")?.toLowerCase() ?? "";
    const status = url?.searchParams.get("status");
    const row = rowOf(state.customer);
    const match =
      (!status || row.status === status) &&
      (!q || [row.full_name, row.email].some((text) => String(text).toLowerCase().includes(q)) || String(row.phone).startsWith(q));
    return { status: 200, body: pageOf(match ? [row] : []) };
  };
  core.routes[`GET /admin/customers/${CUSTOMER_ID}`] = () => ({ status: 200, body: state.customer });
  core.routes[`POST /admin/customers/${CUSTOMER_ID}/lock`] = (body) => {
    if (!admin()) return forbidden();
    const reason = String((body as Row | null)?.reason ?? "").trim();
    if (!reason) return problem(422, "VALIDATION_ERROR", { errors: [{ field: "reason", message: "required" }] });
    state.customer = { ...state.customer, status: "LOCKED", locked_reason: reason };
    return { status: 200, body: rowOf(state.customer) };
  };
  core.routes[`POST /admin/customers/${CUSTOMER_ID}/unlock`] = () => {
    if (!admin()) return forbidden();
    state.customer = { ...state.customer, status: "ACTIVE", locked_reason: null };
    return { status: 200, body: rowOf(state.customer) };
  };

  const staffRoutes = (id: string) => {
    const find = () => state.staff.find((row) => row.id === id)!;
    const save = (change: Row) => {
      Object.assign(find(), change);
      return { status: 200, body: find() };
    };
    core.routes[`POST /admin/staff/${id}/invitation`] = () => {
      if (find().status !== "INVITED") return problem(409, "INVALID_TRANSITION");
      state.invitations += 1;
      save({ invitation: { expires_at: new Date(Date.now() + 86_400_000).toISOString(), expired: false } });
      return { status: 202, body: null };
    };
    core.routes[`PATCH /admin/staff/${id}`] = (body) => {
      const change = body as Row;
      const row = find();
      if (change.role && change.role !== row.role) {
        if (row.is_self) return refuse("SELF");
        if (row.role === "ADMIN" && row.status === "ACTIVE" && activeAdmins() <= 1) return refuse("LAST_ADMIN");
      }
      return save(change);
    };
    core.routes[`POST /admin/staff/${id}/lock`] = (body) => {
      const row = find();
      if (row.is_self) return refuse("SELF");
      if (row.role === "ADMIN" && row.status === "ACTIVE" && activeAdmins() <= 1) return refuse("LAST_ADMIN");
      return save({ status: "LOCKED", locked_reason: (body as Row | null)?.reason ?? null, invitation: null });
    };
    core.routes[`POST /admin/staff/${id}/unlock`] = () => save({ status: "ACTIVE", locked_reason: null });
  };
  for (const row of state.staff) staffRoutes(String(row.id));
  core.routes["GET /admin/staff"] = () => (admin() ? { status: 200, body: pageOf(state.staff) } : forbidden());
  core.routes["POST /admin/staff"] = (body) => {
    if (!admin()) return forbidden();
    const sent = body as Row;
    const used = [state.customer.email, ...state.staff.map((row) => row.email)];
    if (used.includes(sent.email)) return problem(409, "EMAIL_TAKEN");
    const id = `5f0c1f0e-0000-4000-8000-${String(100 + state.staff.length).padStart(12, "0")}`;
    const row = {
      ...staffRow(),
      ...sent,
      id,
      phone: sent.phone ?? null,
      status: "INVITED",
      created_at: now(),
      invitation: { expires_at: new Date(Date.now() + 86_400_000).toISOString(), expired: false },
    };
    state.staff = [...state.staff, row];
    state.invitations += 1;
    staffRoutes(id);
    return { status: 201, body: row };
  };
  core.routes["POST /auth/password/set"] = (body) =>
    (body as Row).token === "invite-token" ? { status: 204 } : problem(400, "TOKEN_INVALID_OR_EXPIRED");

  const setting = (key: string) => state.settings.find((item) => item.key === key)!;
  core.routes["GET /admin/settings"] = () => (admin() ? { status: 200, body: { items: state.settings } } : forbidden());
  for (const item of state.settings) {
    const key = String(item.key);
    state.history[key] = [];
    core.routes[`GET /admin/settings/${key}/history`] = () => ({ status: 200, body: pageOf(state.history[key]) });
    core.routes[`PUT /admin/settings/${key}`] = (body) => {
      if (!admin()) return forbidden();
      const { value, terms_version: terms } = body as { value: unknown; terms_version?: string };
      const write = (name: string, next: unknown) => {
        const current = setting(name);
        if (JSON.stringify(current.value) === JSON.stringify(next)) return false;
        state.history[name] = [{ value: next, previous: current.value, created_at: now(), actor: { id: core.user.id, full_name: core.user.full_name } }, ...state.history[name]];
        Object.assign(current, { value: next, updated_at: now(), updated_by: { id: core.user.id, full_name: core.user.full_name } });
        return true;
      };
      if (key === "photo.retention_days" && typeof value === "number" && value > Number(item.value)) {
        if (!terms || !(terms > String(setting("tryon.terms_version").value))) {
          return problem(422, "INVALID_SETTING_VALUE", { reason: "TERMS_BUMP_REQUIRED" });
        }
        write("tryon.terms_version", terms);
      }
      const changed = write(key, value);
      return { status: 200, body: { key, value, public: item.public, changed } };
    };
  }
  core.routes["GET /admin/size-charts"] = () => ({ status: 200, body: { items: [{ id: SIZE_CHART_ID, name: state.chart.name }] } });
  core.routes[`GET /admin/size-charts/${SIZE_CHART_ID}`] = () => ({ status: 200, body: state.chart });
  core.routes[`PUT /admin/size-charts/${SIZE_CHART_ID}`] = (body) => {
    state.chart = { id: SIZE_CHART_ID, ...(body as Row) };
    return { status: 200, body: state.chart };
  };

  core.routes["GET /admin/reports/summary"] = (_body, url) =>
    admin()
      ? { status: 200, body: { ...reportSummary(), from: url?.searchParams.get("from"), to: url?.searchParams.get("to") } }
      : forbidden();
  core.routes["GET /admin/reports/export"] = (_body, url) => {
    const name = `mirra-bao-cao-${url?.searchParams.get("from")}_${url?.searchParams.get("to")}.csv`;
    return {
      status: 200,
      file: {
        body: "\uFEFFChỉ số,Giá trị\nDoanh thu,1640000\n",
        contentType: "text/csv; charset=utf-8",
        headers: { "Content-Disposition": `attachment; filename="${name}"` },
      },
    };
  };

  core.routes["GET /admin/reviews"] = (_body, url) => {
    const hidden = url?.searchParams.get("hidden");
    const items = state.reviews.filter((row) => hidden === null || hidden === undefined || String(row.hidden) === hidden);
    return { status: 200, body: pageOf(items) };
  };
  for (const row of state.reviews) {
    core.routes[`PATCH /admin/reviews/${row.order_id}/${row.variant_id}`] = (body) => {
      row.hidden = (body as { hidden: boolean }).hidden;
      return { status: 200, body: row };
    };
  }
  return state;
}
