"use client";

// The cart of whoever uses the shop (UC06, plan C4 rules 6 and 7): the server's for a signed-in
// Customer, the browser's for a guest, none for Staff and Admin. The screens read it with
// `useCart` and change it with `useCartActions`, which hide the difference.
import { useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  useSyncExternalStore,
  type ReactNode,
} from "react";

import { ApiError } from "@/lib/api/errors";
import type { ApiClient } from "@/lib/api/client";
import { useAuth, useSession } from "@/lib/auth/context";
import { productDetailSchema, type ProductDetail } from "@/lib/catalog/schemas";

import { createCartApi, type CartApi } from "./api";
import {
  browserGuestStorage,
  CART_FULL,
  EMPTY_GUEST_CART,
  LINE_LIMIT,
  setGuestLine,
  type GuestCart,
  type GuestStorage,
} from "./guest";
import { mergeGuestCart, type MergeOptions } from "./merge";
import { EMPTY_CART, LINE_MAX, LINES_MAX, type Cart, type CartLine } from "./schemas";
import { guestCartView } from "./view";

/** Every cart query; what a confirmed `add_to_cart` of the assistant makes stale. */
export const CART_KEY = ["cart"] as const;
const userKey = (user: string) => [...CART_KEY, "user", user] as const;
const guestKey = (cart: GuestCart) =>
  [...CART_KEY, "guest", cart.lines.map((line) => `${line.variant_id}:${line.quantity}`)] as const;

/** A product page as the browser reads it, shared by the cart screens. */
export function productQuery(client: ApiClient, slug: string) {
  return {
    queryKey: ["product", slug] as const,
    queryFn: () =>
      client.request(`/products/${encodeURIComponent(slug)}`, { schema: productDetailSchema }),
    staleTime: 30_000,
  };
}

/** `null` for a product the shop no longer shows. */
async function productOrNothing(
  queryClient: QueryClient,
  client: ApiClient,
  slug: string,
): Promise<ProductDetail | null> {
  try {
    return await queryClient.fetchQuery(productQuery(client, slug));
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) return null;
    throw error;
  }
}

/** `none`: the session is not known yet, or the account has no cart (Staff, Admin). */
export type CartMode = "none" | "guest" | "customer";

/** What was just added, for the mini-cart (S05). */
export type Added = { name: string; color: string; size: string };

type CartContextValue = {
  mode: CartMode;
  user: string | null;
  api: CartApi;
  guest: GuestCart;
  /** The browser's lines as they are now; `guest` may be a render behind. */
  readGuest(): GuestCart;
  writeGuest(cart: GuestCart): void;
  /** The guest's lines are on their way into the account's cart. */
  merging: boolean;
  /** How many lines the last merge left out. */
  skipped: number;
  /** Tries a merge that failed once more (the cart screen opens). */
  retryMerge(): void;
  dismissSkipped(): void;
  mini: { open: boolean; added: Added | null };
  setMini(mini: { open: boolean; added: Added | null }): void;
};

const CartContext = createContext<CartContextValue | null>(null);

/** The browser's lines as React reads them: one snapshot until they change. */
function createGuestStore(storage: GuestStorage) {
  let snapshot: GuestCart | null = null;
  const listeners = new Set<() => void>();
  const tell = () => listeners.forEach((listener) => listener());
  const refresh = () => {
    snapshot = storage.read();
    tell();
  };
  return {
    subscribe(listener: () => void) {
      listeners.add(listener);
      const stop = storage.watch(refresh); // another tab
      return () => {
        listeners.delete(listener);
        stop();
      };
    },
    get: (): GuestCart => (snapshot ??= storage.read()),
    write(cart: GuestCart) {
      storage.write(cart);
      snapshot = cart;
      tell();
    },
    refresh,
  };
}

export function CartProvider({
  storage = browserGuestStorage,
  mergeOptions,
  children,
}: {
  storage?: GuestStorage;
  mergeOptions?: MergeOptions;
  children: ReactNode;
}) {
  const { coreApi } = useAuth();
  const { status, user } = useSession();
  const queryClient = useQueryClient();
  const api = useMemo(() => createCartApi(coreApi), [coreApi]);
  const mode: CartMode =
    status === "guest" ? "guest" : user?.role === "CUSTOMER" ? "customer" : "none";
  const userId = mode === "customer" ? (user?.id ?? null) : null;

  const guestStore = useMemo(() => createGuestStore(storage), [storage]);
  // The server has no browser storage: the guest's cart is read after hydration.
  const guest = useSyncExternalStore(guestStore.subscribe, guestStore.get, () => EMPTY_GUEST_CART);
  /** The account whose merge has been tried in this tab. */
  const [settled, setSettled] = useState<string | null>(null);
  const merging = userId !== null && guest.lines.length > 0 && settled !== userId;
  const [skipped, setSkipped] = useState(0);
  const [mini, setMini] = useState<{ open: boolean; added: Added | null }>({
    open: false,
    added: null,
  });

  const writeGuest = guestStore.write;

  // A Customer who arrives with a browser cart takes it along (UC06.3), from one tab only.
  const options = useRef(mergeOptions);
  useEffect(() => {
    if (!merging || !userId) return;
    let current = true;
    mergeGuestCart(api, storage, options.current)
      .then((answer) => {
        if (answer) {
          const cart: Cart = { items: answer.items, subtotal: answer.subtotal };
          // A read sent before the merge must not land on top of its answer.
          void queryClient
            .cancelQueries({ queryKey: userKey(userId) })
            .then(() => queryClient.setQueryData(userKey(userId), cart));
          if (current) setSkipped(answer.skipped.length);
        } else {
          // Another tab merged first.
          void queryClient.invalidateQueries({ queryKey: userKey(userId) });
        }
      })
      .catch((error: unknown) => {
        // The lines stay in the browser for the next sign-in.
        if (!(error instanceof ApiError)) console.error("Cart merge failed", error);
      })
      .finally(() => {
        guestStore.refresh();
        if (current) setSettled(userId);
      });
    return () => {
      current = false;
    };
  }, [api, guestStore, merging, queryClient, storage, userId]);

  const retryMerge = useCallback(
    () => setSettled((before) => (before === userId ? null : before)),
    [userId],
  );

  // Signed out: the account's cart stays on the server, and leaves this tab.
  const previous = useRef<string | null>(null);
  useEffect(() => {
    const before = previous.current;
    previous.current = userId;
    if (before && before !== userId) {
      queryClient.removeQueries({ queryKey: userKey(before) });
      setSettled(null);
      setSkipped(0);
      setMini({ open: false, added: null });
    }
  }, [queryClient, userId]);

  const value = useMemo<CartContextValue>(
    () => ({
      mode,
      user: userId,
      api,
      guest,
      readGuest: guestStore.get,
      writeGuest,
      merging,
      skipped,
      dismissSkipped: () => setSkipped(0),
      retryMerge,
      mini,
      setMini,
    }),
    [api, guest, guestStore, merging, mini, mode, retryMerge, skipped, userId, writeGuest],
  );
  return <CartContext value={value}>{children}</CartContext>;
}

function useCartContext(): CartContextValue {
  const value = useContext(CartContext);
  if (!value) throw new Error("useCart needs a CartProvider");
  return value;
}

/** Whether there is a cart to add to, without reading it: for the many cards of a list. */
export function useCartMode(): CartMode {
  return useCartContext().mode;
}

export type CartState = {
  mode: CartMode;
  /** Undefined until it has been read. */
  cart: Cart | undefined;
  isPending: boolean;
  error: unknown;
  refetch(): void;
  skipped: number;
  dismissSkipped(): void;
};

export function useCart(): CartState {
  const { mode, user, api, guest, readGuest, writeGuest, merging, skipped, dismissSkipped } =
    useCartContext();
  const { coreApi } = useAuth();
  const queryClient = useQueryClient();
  const customer = mode === "customer" && user !== null;
  const query = useQuery<Cart>({
    queryKey: customer ? userKey(user) : guestKey(guest),
    queryFn: async () => {
      if (customer) return api.get();
      if (!guest.lines.length) return EMPTY_CART;
      const slugs = [...new Set(guest.lines.map((line) => line.product_slug))];
      const products = new Map(
        await Promise.all(
          slugs.map(async (slug) => [slug, await productOrNothing(queryClient, coreApi, slug)] as const),
        ),
      );
      const { cart, dropped } = guestCartView(guest.lines, products);
      if (dropped.length) {
        // A line whose product or variant is gone is dropped (plan C4 rule 6).
        const gone = new Set(dropped.map((line) => line.variant_id));
        const now = readGuest();
        writeGuest({ lines: now.lines.filter((line) => !gone.has(line.variant_id)), merge_key: null });
      }
      return cart;
    },
    enabled: customer ? !merging : mode === "guest",
    // Changing a line of the guest's cart keeps the lines on the screen until the new prices.
    placeholderData: (before) => before,
  });
  return {
    mode,
    cart: mode === "none" ? undefined : query.data,
    isPending: mode !== "none" && query.isPending,
    error: query.error,
    refetch: () => void query.refetch(),
    skipped,
    dismissSkipped,
  };
}

export type AddInput = {
  variant_id: string;
  product_slug: string;
  quantity: number;
};

export type CartActions = {
  /** Adds to a line (UC06.1); refuses beyond `LINE_MAX` or the stock. */
  add(input: AddInput): Promise<void>;
  /** Sets the quantity of a line; raising it beyond the stock is refused (plan C4 rule 4). */
  set(line: Pick<CartLine, "variant_id" | "product_slug" | "quantity">, quantity: number): Promise<void>;
  remove(variants: string[]): Promise<void>;
  /** The same line in another colour or size (plan C4 rule 9). */
  changeVariant(line: CartLine, variant: string): Promise<void>;
  /** Opens the mini-cart (S05), saying what was just added, if anything. */
  showAdded(added: Added | null): void;
  closeMini(): void;
};

export function useCartActions(): CartActions {
  const { mode, user, api, readGuest, writeGuest, setMini } = useCartContext();
  const { coreApi } = useAuth();
  const queryClient = useQueryClient();

  return useMemo<CartActions>(() => {
    const customer = mode === "customer" && user !== null;
    const store = (cart: Cart) => {
      if (user) queryClient.setQueryData(userKey(user), cart);
    };
    const serverCart = async () =>
      queryClient.getQueryData<Cart>(userKey(user ?? "")) ??
      queryClient.fetchQuery({ queryKey: userKey(user ?? ""), queryFn: () => api.get() });
    const guestNow = readGuest;
    /** Before the session is known, and for Staff and Admin, there is no cart to change. */
    const noCart = () => {
      if (mode === "none") throw new ApiError("FORBIDDEN", 403);
    };

    /** A guest's quantity checked against the catalog, as core-api checks a Customer's. */
    async function checkStock(slug: string, variant: string, quantity: number, before: number) {
      const product = await productOrNothing(queryClient, coreApi, slug);
      const found = product?.variants.find((item) => item.id === variant);
      if (!found) throw new ApiError("NOT_FOUND", 404);
      if (quantity <= before) return; // lowering is always allowed
      const stock = !found.in_stock ? 0 : (found.low_stock ?? Number.POSITIVE_INFINITY);
      if (quantity > stock) throw new ApiError("OUT_OF_STOCK", 409);
    }

    async function setTo(
      line: { variant_id: string; product_slug: string },
      quantity: number,
      before: number,
    ) {
      noCart();
      if (quantity > LINE_MAX) {
        throw new ApiError(LINE_LIMIT, 0, [], { count: before, max: LINE_MAX });
      }
      if (customer) {
        store(await api.set(line.variant_id, quantity));
        return;
      }
      const cart = guestNow();
      const known = cart.lines.some((item) => item.variant_id === line.variant_id);
      if (!known && cart.lines.length >= LINES_MAX) throw new ApiError(CART_FULL, 0);
      await checkStock(line.product_slug, line.variant_id, quantity, before);
      writeGuest(setGuestLine(guestNow(), line, quantity));
    }

    async function quantityOf(variant: string): Promise<number> {
      if (customer) {
        return (await serverCart()).items.find((item) => item.variant_id === variant)?.quantity ?? 0;
      }
      return guestNow().lines.find((item) => item.variant_id === variant)?.quantity ?? 0;
    }

    return {
      async add(input) {
        const before = await quantityOf(input.variant_id);
        await setTo(input, before + input.quantity, before);
      },
      async set(line, quantity) {
        await setTo(line, quantity, line.quantity);
      },
      async remove(variants) {
        noCart();
        if (customer) {
          for (const variant of variants) store(await api.remove(variant));
          return;
        }
        const gone = new Set(variants);
        const cart = guestNow();
        writeGuest({ lines: cart.lines.filter((line) => !gone.has(line.variant_id)), merge_key: null });
      },
      async changeVariant(line, variant) {
        if (variant === line.variant_id) return;
        const before = await quantityOf(variant);
        const target = Math.min(before + line.quantity, LINE_MAX);
        await setTo({ variant_id: variant, product_slug: line.product_slug }, target, before);
        if (customer) store(await api.remove(line.variant_id));
        else {
          const cart = guestNow();
          writeGuest({
            lines: cart.lines.filter((item) => item.variant_id !== line.variant_id),
            merge_key: null,
          });
        }
      },
      showAdded(added) {
        setMini({ open: true, added });
      },
      closeMini() {
        setMini({ open: false, added: null });
      },
    };
  }, [api, coreApi, mode, queryClient, readGuest, setMini, user, writeGuest]);
}

/** Tries once more to take the browser's lines into the account, if that failed before. */
export function useRetryMerge(): () => void {
  return useCartContext().retryMerge;
}

/** The mini-cart's state (S05). */
export function useMiniCart() {
  return useCartContext().mini;
}
