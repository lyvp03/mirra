// WORD-01, WORD-02, WORD-03: the checkout (S07, M-Checkout) against a fake core-api: the quote
// that follows the form, the key kept per body, the refusals by code, and what happens to the
// cart once the order is placed.
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { Address } from "@/lib/account/schemas";
import { memoryGuestStorage } from "@/lib/cart/guest";
import type { Cart } from "@/lib/cart/schemas";
import { CHECKOUT_KEY } from "@/lib/orders/storage";
import { productBySlug } from "@/test/catalog";
import {
  CUSTOMER,
  fakeCore,
  GUEST_ROUTES,
  json,
  problem,
  signedInRoutes,
  type Call,
} from "@/test/core";
import {
  ORDER_CODE,
  placedOrder,
  quoteLine,
  quoteOf,
  UNIT_ROUTES,
  vietqrStarted,
} from "@/test/orders";
import { renderApp } from "@/test/render";
import { watchScrolling } from "@/test/scroll";

import vi_ from "../../../messages/vi.json";
import { CheckoutScreen } from "./checkout-screen";

const navigation = vi.hoisted(() => ({ push: vi.fn(), replace: vi.fn() }));
vi.mock("next/navigation", () => ({
  usePathname: () => "/checkout",
  useRouter: () => navigation,
}));

watchScrolling();

const t = vi_.checkout;
const a = vi_.addresses;
const blouse = productBySlug("suong-blouse");
const BLOUSE_M = blouse.variants.find((item) => item.color === "Kem" && item.size === "M")!.id;
const blouseLine = (quantity = 1) =>
  quoteLine({
    variant_id: BLOUSE_M,
    product_id: blouse.id,
    product_slug: "suong-blouse",
    product_name: "Suong Blouse",
    unit_price: 445_000,
    original_price: 645_000,
    quantity,
  });

const catalogRoutes = { "GET /products/suong-blouse": () => json(200, blouse) };

/** A quote route that prices the lines asked for, the fee by ward, with `problems`. */
function quoteRoute(problems: Parameters<typeof quoteOf>[2] = []) {
  return (call: Call) => {
    const body = call.body as { lines: { variant_id: string; quantity: number }[]; ward_code?: string };
    const lines = body.lines.map((line) => blouseLine(line.quantity));
    return json(200, quoteOf(lines, body.ward_code ?? null, problems));
  };
}

const quoteCalls = (core: ReturnType<typeof fakeCore>) =>
  core.calls.filter((call) => call.route === "POST /checkout/quote");
const orderCalls = (core: ReturnType<typeof fakeCore>) =>
  core.calls.filter((call) => call.route === "POST /orders");
const keyOf = (call: Call) => (call.init.headers as Record<string, string>)["Idempotency-Key"];

beforeEach(() => {
  sessionStorage.setItem(CHECKOUT_KEY, JSON.stringify({ variants: [BLOUSE_M] }));
});

afterEach(() => {
  sessionStorage.clear();
  navigation.push.mockReset();
});

function guestCheckout(routes: Parameters<typeof fakeCore>[0] = {}, quantity = 1) {
  const storage = memoryGuestStorage({
    lines: [{ variant_id: BLOUSE_M, product_slug: "suong-blouse", quantity }],
    merge_key: null,
  });
  let issued = 0;
  const core = fakeCore({
    ...GUEST_ROUTES,
    ...catalogRoutes,
    ...UNIT_ROUTES,
    "POST /checkout/quote": quoteRoute(),
    ...routes,
  });
  const view = renderApp(
    <CheckoutScreen newKey={() => `key-${++issued}`} />,
    core,
    "vi",
    undefined,
    storage,
  );
  return { core, storage, unmount: view.unmount };
}

const form = () => within(screen.getByRole("form", { name: t.title }));
const summary = () => within(screen.getByRole("region", { name: t.summary }));
const placeButton = () => summary().getByRole("button", { name: t.placeOrder });

async function fillAddress(values: { email?: string; ward?: string } = {}) {
  await screen.findByRole("form", { name: t.title });
  if (values.email !== undefined) {
    fireEvent.change(form().getByLabelText(t.email), { target: { value: values.email } });
  }
  fireEvent.change(form().getByLabelText(a.receiver), { target: { value: "Nguyễn Thu Hà" } });
  fireEvent.change(form().getByLabelText(a.phone), { target: { value: "0912345678" } });
  await waitFor(() => expect(form().getByLabelText(a.province)).toBeEnabled());
  fireEvent.change(form().getByLabelText(a.province), { target: { value: "01" } });
  await waitFor(() => expect(form().getByLabelText(a.ward)).toBeEnabled());
  fireEvent.change(form().getByLabelText(a.ward), { target: { value: values.ward ?? "00001" } });
  fireEvent.change(form().getByLabelText(a.street), { target: { value: "Số 12, ngõ 90" } });
}

describe("the quote (UC07.1)", () => {
  it("prices the chosen lines at once, the fee only once a ward is chosen", async () => {
    const { core } = guestCheckout();

    await waitFor(() => expect(quoteCalls(core)).toHaveLength(1));
    expect(quoteCalls(core)[0].body).toEqual({ lines: [{ variant_id: BLOUSE_M, quantity: 1 }] });
    await waitFor(() => expect(summary().getAllByText("445.000đ").length).toBeGreaterThan(0));
    expect(summary().getAllByText("—")).toHaveLength(2); // the fee and the total
    expect(summary().getByText(t.feeHint)).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Đơn hàng (1 sản phẩm)" })).toBeInTheDocument();

    await fillAddress();

    await waitFor(() => expect(quoteCalls(core)).toHaveLength(2));
    expect(quoteCalls(core)[1].body).toMatchObject({ ward_code: "00001" });
    await waitFor(() => expect(summary().getByText("18.000đ")).toBeInTheDocument());
    expect(summary().getByText("463.000đ")).toBeInTheDocument();
    expect(summary().getByText("khoảng 4.2 km từ kho")).toBeInTheDocument();
  });

  it("waits for the typing to settle: two quick ward changes, one quote", async () => {
    const { core } = guestCheckout();
    await waitFor(() => expect(quoteCalls(core)).toHaveLength(1));

    await fillAddress({ ward: "00001" });
    fireEvent.change(form().getByLabelText(a.ward), { target: { value: "00002" } });

    await waitFor(() => expect(quoteCalls(core)).toHaveLength(2));
    expect(quoteCalls(core)[1].body).toMatchObject({ ward_code: "00002" });
    // No further quote comes for the ward left behind.
    await new Promise((resolve) => setTimeout(resolve, 400));
    expect(quoteCalls(core)).toHaveLength(2);
  });

  it("says free delivery when the quote says so", async () => {
    guestCheckout({
      "POST /checkout/quote": (call: Call) => {
        const body = call.body as { ward_code?: string };
        return json(200, {
          ...quoteOf([blouseLine(2)], body.ward_code ?? null),
          ...(body.ward_code
            ? { shipping: { fee: 0, distance_km: 3, free: true }, total: 890_000 }
            : {}),
        });
      },
    }, 2);
    await fillAddress();

    expect(await summary().findByText(t.freeLine)).toBeInTheDocument();
    expect(summary().getByText(t.free)).toBeInTheDocument();
    expect(summary().getAllByText("890.000đ")).toHaveLength(2); // the subtotal and the total
  });

  it("shows what the quote refuses per line and fixes the bag from there", async () => {
    const { core, storage } = guestCheckout(
      {
        "POST /checkout/quote": quoteRoute([
          { variant_id: BLOUSE_M, code: "OUT_OF_STOCK", available: 1 },
        ]),
      },
      3,
    );

    const line = within(await screen.findByRole("article", { name: "Suong Blouse" }));
    expect(await line.findByText("Chỉ còn 1 — giảm số lượng để đặt hàng")).toBeInTheDocument();

    fireEvent.click(line.getByRole("button", { name: "Cập nhật giỏ: Suong Blouse" }));

    await waitFor(() => expect(storage.value.lines[0].quantity).toBe(1));
    // The changed line is quoted again.
    await waitFor(() => expect(quoteCalls(core).length).toBeGreaterThanOrEqual(2));
    expect(quoteCalls(core).at(-1)?.body).toMatchObject({
      lines: [{ variant_id: BLOUSE_M, quantity: 1 }],
    });
  });

  it("will not place an order while a line has a problem", async () => {
    const { core } = guestCheckout({
      "POST /checkout/quote": quoteRoute([{ variant_id: BLOUSE_M, code: "PRODUCT_UNAVAILABLE" }]),
    });
    await fillAddress({ email: "thuha.ng@gmail.com" });
    await waitFor(() => expect(quoteCalls(core)).toHaveLength(2));

    fireEvent.click(placeButton());

    expect(await screen.findByText(t.fixProblems)).toBeInTheDocument();
    expect(orderCalls(core)).toHaveLength(0);
  });
});

describe("placing a guest's order (UC07)", () => {
  it("checks the e-mail and the address before sending anything", async () => {
    const { core } = guestCheckout();
    await waitFor(() => expect(quoteCalls(core)).toHaveLength(1));

    fireEvent.click(placeButton());

    expect(await form().findByText(vi_.auth.validation.emailRequired)).toBeInTheDocument();
    expect(form().getByText(a.validation.receiverRequired)).toBeInTheDocument();
    expect(form().getByText(a.validation.phoneRequired)).toBeInTheDocument();
    expect(form().getByText(a.validation.provinceRequired)).toBeInTheDocument();
    expect(form().getByText(a.validation.wardRequired)).toBeInTheDocument();
    expect(form().getByText(a.validation.streetRequired)).toBeInTheDocument();
    expect(form().getByLabelText(t.email)).toHaveAttribute("aria-invalid", "true");
    expect(orderCalls(core)).toHaveLength(0);

    fireEvent.change(form().getByLabelText(t.email), { target: { value: "not-an-email" } });
    fireEvent.click(placeButton());
    expect(await form().findByText(vi_.auth.validation.emailInvalid)).toBeInTheDocument();
  });

  it("sends the body of B5 5-1 with one key, reuses it on a retry, then drops the lines", async () => {
    let attempts = 0;
    const { core, storage } = guestCheckout({
      "POST /orders": () =>
        ++attempts === 1
          ? problem(503, "INTERNAL_ERROR")
          : json(201, placedOrder({ order_token: "guest-token" })),
    });
    await fillAddress({ email: "thuha.ng@gmail.com" });
    await waitFor(() => expect(summary().getByText("463.000đ")).toBeInTheDocument());

    fireEvent.click(placeButton());
    expect(await screen.findByText(vi_.errors.INTERNAL_ERROR)).toBeInTheDocument();
    expect(orderCalls(core)).toHaveLength(1);
    expect(orderCalls(core)[0].body).toEqual({
      lines: [{ variant_id: BLOUSE_M, quantity: 1 }],
      address: {
        receiver_name: "Nguyễn Thu Hà",
        receiver_phone: "0912345678",
        ward_code: "00001",
        street: "Số 12, ngõ 90",
      },
      guest_email: "thuha.ng@gmail.com",
      payment_method: "COD",
      expected_total: 463_000,
    });
    expect(keyOf(orderCalls(core)[0])).toBe("key-1");
    expect(orderCalls(core)[0].token).toBeNull();

    fireEvent.click(placeButton());

    await waitFor(() => expect(navigation.push).toHaveBeenCalledWith(`/checkout/success/${ORDER_CODE}`));
    expect(orderCalls(core)).toHaveLength(2);
    expect(keyOf(orderCalls(core)[1])).toBe("key-1"); // the same body, the same key
    // The browser's cart drops the ordered line; the answer and the token wait for S09 and S10.
    expect(storage.value.lines).toEqual([]);
    expect(sessionStorage.getItem(CHECKOUT_KEY)).toBeNull();
    expect(JSON.parse(sessionStorage.getItem(`mirra.order.${ORDER_CODE}`)!)).toMatchObject({
      order: { code: ORDER_CODE, total: 995_000 },
      order_token: null,
    });
    expect(sessionStorage.getItem(`mirra.order_token.${ORDER_CODE}`)).toBe("guest-token");
    expect(screen.getByText(t.redirecting)).toBeInTheDocument();
  });

  it("sends one order for a double click", async () => {
    const { core } = guestCheckout({
      "POST /orders": () => json(201, placedOrder({ order_token: "guest-token" })),
    });
    await fillAddress({ email: "thuha.ng@gmail.com" });
    await waitFor(() => expect(summary().getByText("463.000đ")).toBeInTheDocument());

    fireEvent.click(placeButton());
    fireEvent.click(placeButton());

    await waitFor(() => expect(navigation.push).toHaveBeenCalledWith(`/checkout/success/${ORDER_CODE}`));
    expect(orderCalls(core)).toHaveLength(1);
  });

  it("places a VietQR order and opens the payment screen (WPAY-01)", async () => {
    const { core } = guestCheckout({
      "POST /orders": () =>
        json(
          201,
          placedOrder({
            order: { ...placedOrder().order, status: "AWAITING_PAYMENT" },
            payment: vietqrStarted("2026-12-03T07:35:00Z"),
            order_token: "guest-token",
          }),
        ),
    });
    await fillAddress({ email: "thuha.ng@gmail.com" });
    await waitFor(() => expect(summary().getByText("463.000đ")).toBeInTheDocument());

    fireEvent.click(form().getByRole("radio", { name: /VietQR/ }));
    expect(form().getByRole("radio", { name: /VietQR/ })).toBeChecked();
    expect(form().getByRole("radio", { name: /COD/ })).not.toBeChecked();
    fireEvent.click(placeButton());

    await waitFor(() =>
      expect(navigation.push).toHaveBeenCalledWith(`/checkout/payment/${ORDER_CODE}`),
    );
    expect(orderCalls(core)[0].body).toMatchObject({ payment_method: "VIETQR", expected_total: 463_000 });
    // S09 and S08 find the answer and the guest's token in the tab, as for COD.
    expect(JSON.parse(sessionStorage.getItem(`mirra.order.${ORDER_CODE}`)!)).toMatchObject({
      order: { status: "AWAITING_PAYMENT" },
      payment: { method: "VIETQR", qr_code: expect.stringContaining(ORDER_CODE) },
    });
    expect(sessionStorage.getItem(`mirra.order_token.${ORDER_CODE}`)).toBe("guest-token");
    expect(screen.getByText(t.redirectingPayment)).toBeInTheDocument();
  });

  it("mints a new key once the body changes", async () => {
    const { core } = guestCheckout({ "POST /orders": () => problem(503, "INTERNAL_ERROR") });
    await fillAddress({ email: "thuha.ng@gmail.com" });
    await waitFor(() => expect(summary().getByText("463.000đ")).toBeInTheDocument());

    fireEvent.click(placeButton());
    await waitFor(() => expect(orderCalls(core)).toHaveLength(1));
    fireEvent.change(form().getByLabelText(a.street), { target: { value: "Số 13" } });
    fireEvent.click(placeButton());

    await waitFor(() => expect(orderCalls(core)).toHaveLength(2));
    expect(keyOf(orderCalls(core)[0])).toBe("key-1");
    expect(keyOf(orderCalls(core)[1])).toBe("key-2");
  });

  it("re-quotes and says so on PRICE_CHANGED", async () => {
    const { core } = guestCheckout({ "POST /orders": () => problem(409, "PRICE_CHANGED") });
    await fillAddress({ email: "thuha.ng@gmail.com" });
    await waitFor(() => expect(summary().getByText("463.000đ")).toBeInTheDocument());
    const before = quoteCalls(core).length;

    fireEvent.click(placeButton());

    expect(await screen.findByText(t.priceChanged)).toBeInTheDocument();
    await waitFor(() => expect(quoteCalls(core).length).toBeGreaterThan(before));
    expect(navigation.push).not.toHaveBeenCalled();
  });

  it("shows a total that changed since the quote before it sends it", async () => {
    let price = 445_000;
    const { core } = guestCheckout({
      "POST /checkout/quote": (call) => {
        const { ward_code } = call.body as { ward_code?: string };
        return json(200, quoteOf([{ ...blouseLine(), unit_price: price }], ward_code ?? null));
      },
      "POST /orders": () => json(201, placedOrder({ order_token: "guest-token" })),
    });
    await fillAddress({ email: "thuha.ng@gmail.com" });
    await waitFor(() => expect(summary().getByText("463.000đ")).toBeInTheDocument());
    // The price goes up while the buyer reads: the quote is past its 30 s when they click.
    price = 500_000;
    const later = Date.now() + 31_000;
    const clock = vi.spyOn(Date, "now").mockImplementation(() => later);
    try {
      fireEvent.click(placeButton());

      expect(await screen.findByText(t.priceChanged)).toBeInTheDocument();
      expect(await summary().findByText("518.000đ")).toBeInTheDocument();
      expect(orderCalls(core)).toHaveLength(0);

      fireEvent.click(placeButton());

      await waitFor(() => expect(orderCalls(core)).toHaveLength(1));
      expect(orderCalls(core)[0].body).toMatchObject({ expected_total: 518_000 });
    } finally {
      clock.mockRestore();
    }
  });

  it("shows the fee of a ward just chosen before it sends the total", async () => {
    const { core } = guestCheckout({
      "POST /orders": () => json(201, placedOrder({ order_token: "guest-token" })),
    });
    await fillAddress({ email: "thuha.ng@gmail.com" });

    fireEvent.click(placeButton()); // the total still reads "—"

    expect(await screen.findByText(t.priceChanged)).toBeInTheDocument();
    expect(await summary().findByText("463.000đ")).toBeInTheDocument();
    expect(orderCalls(core)).toHaveLength(0);
  });

  it("marks the line OUT_OF_STOCK names and offers to update the bag", async () => {
    let placed = false;
    const { storage } = guestCheckout({
      "POST /orders": () => {
        placed = true;
        return problem(409, "OUT_OF_STOCK", {
          errors: [{ field: "lines.0", message: "insufficient stock" }],
        });
      },
      // Before the attempt the stock looked fine; the quote after it says what is left.
      "POST /checkout/quote": (call: Call) =>
        quoteRoute(placed ? [{ variant_id: BLOUSE_M, code: "OUT_OF_STOCK", available: 0 }] : [])(
          call,
        ),
    });
    await fillAddress({ email: "thuha.ng@gmail.com" });
    await waitFor(() => expect(summary().getByText("463.000đ")).toBeInTheDocument());

    fireEvent.click(placeButton());

    expect(await screen.findByText(vi_.errors.OUT_OF_STOCK)).toBeInTheDocument();
    const line = within(screen.getByRole("article", { name: "Suong Blouse" }));
    expect(await line.findByText(t.problem.soldOut)).toBeInTheDocument();

    fireEvent.click(line.getByRole("button", { name: "Cập nhật giỏ: Suong Blouse" }));

    await waitFor(() => expect(storage.value.lines).toEqual([]));
    expect(await screen.findByText(t.noLines)).toBeInTheDocument();
  });

  it("names the ward core-api refused", async () => {
    const { core } = guestCheckout({ "POST /orders": () => problem(422, "INVALID_WARD") });
    await fillAddress({ email: "thuha.ng@gmail.com" });
    await waitFor(() => expect(summary().getByText("463.000đ")).toBeInTheDocument());

    fireEvent.click(placeButton());

    expect(await form().findByText(a.validation.wardInvalid)).toBeInTheDocument();
    expect(form().getByLabelText(a.ward)).toHaveAttribute("aria-invalid", "true");
    expect(orderCalls(core)).toHaveLength(1);
  });

  it("offers cash on delivery first, and VietQR with the shop's deadline", async () => {
    guestCheckout();
    await screen.findByRole("form", { name: t.title });

    expect(form().getByRole("radio", { name: /COD/ })).toBeChecked();
    expect(form().getByRole("radio", { name: /VietQR/ })).toBeEnabled();
    expect(form().getByText("Quét QR ngân hàng, thanh toán trong 15 phút.")).toBeInTheDocument();
    expect(form().getByRole("link", { name: "Đăng nhập" })).toHaveAttribute(
      "href",
      "/login?next=%2Fcheckout",
    );
  });
});

const address = (n: number, change: Partial<Address> = {}): Address => ({
  id: `a-${n}`,
  receiver_name: `Người nhận ${n}`,
  phone: "0912345678",
  province_code: "01",
  province_name: "Thành phố Hà Nội",
  ward_code: n === 1 ? "00001" : "00002",
  ward_name: n === 1 ? "Phường Hoàng Liệt" : "Phường Định Công",
  street: `Số ${n}`,
  is_default: n === 1,
  ...change,
});

describe("a Customer's checkout", () => {
  const cart: Cart = { items: [blouseLine()], subtotal: 445_000 };

  function customerCheckout(book: Address[], routes: Parameters<typeof fakeCore>[0] = {}) {
    let issued = 0;
    const core = fakeCore({
      ...signedInRoutes(),
      ...UNIT_ROUTES,
      "GET /cart": () => json(200, cart),
      "GET /me/addresses": () => json(200, { items: book }),
      "POST /checkout/quote": quoteRoute(),
      "POST /orders": () => json(201, placedOrder()),
      ...routes,
    });
    renderApp(<CheckoutScreen newKey={() => `key-${++issued}`} />, core);
    return core;
  }

  it("picks the default address first and sends its fields, never its id", async () => {
    const core = customerCheckout([address(1), address(2)]);
    await screen.findByRole("form", { name: t.title });

    const first = await form().findByRole("radio", { name: /Người nhận 1/ });
    expect(first).toBeChecked();
    expect(form().queryByLabelText(t.email)).not.toBeInTheDocument();
    await waitFor(() =>
      expect(quoteCalls(core).at(-1)?.body).toMatchObject({ ward_code: "00001" }),
    );

    fireEvent.click(form().getByRole("radio", { name: /Người nhận 2/ }));
    await waitFor(() =>
      expect(quoteCalls(core).at(-1)?.body).toMatchObject({ ward_code: "00002" }),
    );
    await waitFor(() => expect(summary().getByText("463.000đ")).toBeInTheDocument());

    fireEvent.click(placeButton());

    await waitFor(() => expect(orderCalls(core)).toHaveLength(1));
    expect(orderCalls(core)[0].body).toEqual({
      lines: [{ variant_id: BLOUSE_M, quantity: 1 }],
      address: {
        receiver_name: "Người nhận 2",
        receiver_phone: "0912345678",
        ward_code: "00002",
        street: "Số 2",
      },
      payment_method: "COD",
      expected_total: 463_000,
    });
    expect(orderCalls(core)[0].token).toBe("token-1");
    await waitFor(() => expect(navigation.push).toHaveBeenCalledWith(`/checkout/success/${ORDER_CODE}`));
    // core-api emptied the ordered lines from the account's cart: it is read again.
    await waitFor(() => expect(core.count("GET /cart")).toBe(2));
    expect(core.count("POST /me/addresses")).toBe(0);
  });

  it("fills another address and saves it to the book when asked", async () => {
    const core = customerCheckout([address(1)], {
      "POST /me/addresses": (call: Call) => json(201, { ...address(3), ...(call.body as object) }),
    });
    await screen.findByRole("form", { name: t.title });
    await form().findByRole("radio", { name: /Người nhận 1/ });

    fireEvent.click(form().getByRole("radio", { name: t.newAddress }));
    await fillAddress({ ward: "00002" });
    fireEvent.click(form().getByRole("checkbox", { name: t.saveAddress }));
    await waitFor(() => expect(summary().getByText("463.000đ")).toBeInTheDocument());
    fireEvent.click(placeButton());

    await waitFor(() => expect(core.count("POST /me/addresses")).toBe(1));
    expect(core.calls.find((call) => call.route === "POST /me/addresses")?.body).toEqual({
      receiver_name: "Nguyễn Thu Hà",
      phone: "0912345678",
      province_code: "01",
      ward_code: "00002",
      street: "Số 12, ngõ 90",
    });
    expect(orderCalls(core)[0].body).toMatchObject({
      address: { receiver_name: "Nguyễn Thu Hà", ward_code: "00002" },
    });
  });

  it("shows a quiet loading state for the address block until the book arrives", async () => {
    let release: () => void = () => {};
    const core = customerCheckout([], {
      "GET /me/addresses": () =>
        new Promise<Response>((resolve) => {
          release = () => resolve(json(200, { items: [address(1)] }));
        }),
    });
    await screen.findByRole("form", { name: t.title });

    // Nothing to type into yet: the fields would vanish when the book replaces them.
    expect(await form().findByText(t.loadingAddresses)).toBeInTheDocument();
    expect(form().queryByLabelText(a.receiver)).not.toBeInTheDocument();
    expect(form().queryByRole("radio", { name: /Người nhận/ })).not.toBeInTheDocument();
    expect(core.count("GET /me/addresses")).toBe(1);

    release();

    expect(await form().findByRole("radio", { name: /Người nhận 1/ })).toBeChecked();
    expect(form().queryByText(t.loadingAddresses)).not.toBeInTheDocument();
    expect(form().queryByLabelText(a.receiver)).not.toBeInTheDocument();
  });

  it("falls back to the form when the book cannot be read", async () => {
    customerCheckout([], { "GET /me/addresses": () => problem(503, "INTERNAL_ERROR") });
    await screen.findByRole("form", { name: t.title });

    // One retry after a second (the query's `retry: 1`), then the error and the form.
    expect(await form().findByText(vi_.errors.INTERNAL_ERROR, {}, { timeout: 4_000 })).toBeInTheDocument();
    expect(form().getByLabelText(a.receiver)).toBeInTheDocument();
    expect(form().queryByText(t.loadingAddresses)).not.toBeInTheDocument();
  });

  it("starts with the form when the book is empty", async () => {
    customerCheckout([]);
    await screen.findByRole("form", { name: t.title });

    expect(await form().findByLabelText(a.receiver)).toBeInTheDocument();
    expect(form().queryByRole("radio", { name: t.newAddress })).not.toBeInTheDocument();
    expect(form().getByRole("checkbox", { name: t.saveAddress })).toBeChecked();
  });
});

describe("the screen around the form", () => {
  it("says when nothing was chosen", async () => {
    sessionStorage.clear();
    guestCheckout();

    expect(await screen.findByText(t.noLines)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: t.goToCart })).toHaveAttribute("href", "/cart");
  });

  it("tells Staff the checkout is for customers", async () => {
    const core = fakeCore(signedInRoutes({ ...CUSTOMER, role: "STAFF" }));
    renderApp(<CheckoutScreen />, core);

    expect(await screen.findByText(t.customersOnly)).toBeInTheDocument();
    expect(core.count("POST /checkout/quote")).toBe(0);
  });

  describe("the summary bar on a phone", () => {
    function windowOf(width: number) {
      const rem = (query: string) => Number(/min-width: ([\d.]+)rem/.exec(query)?.[1] ?? 0) * 16;
      Object.defineProperty(window, "matchMedia", {
        configurable: true,
        value: (query: string) => ({
          matches: width >= rem(query),
          addEventListener: () => {},
          removeEventListener: () => {},
        }),
      });
    }

    afterEach(() => {
      Reflect.deleteProperty(window, "matchMedia");
      vi.restoreAllMocks();
    });

    it("tells the page its height, so the chat button stands clear of the total", async () => {
      windowOf(390);
      vi.spyOn(HTMLElement.prototype, "offsetHeight", "get").mockReturnValue(96);
      const { unmount } = guestCheckout();
      await screen.findByRole("region", { name: t.summary });

      await waitFor(() =>
        expect(document.documentElement.style.getPropertyValue("--bottom-bar")).toBe("96px"),
      );
      expect(screen.getByRole("region", { name: t.summary })).toHaveClass("max-md:fixed");

      unmount();
      expect(document.documentElement.style.getPropertyValue("--bottom-bar")).toBe("");
    });
  });
});
