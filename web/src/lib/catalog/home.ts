// What the home page shows (plan C2 section 4, screen S01).
import { apiQuery, NO_FILTERS } from "./filters";
import { categoryMenu, type MenuEntry } from "./menu";
import type { ProductCardData } from "./schemas";
import { getCategories, getProducts, getSettingsOrUnknown } from "./server";

const ROW_SIZE = 4;

// By the slugs of the seeded categories; `tops` stands for "Áo". A missing or empty one is
// left out.
const ROWS_ABOVE = ["dam-vay-lien", "tops"];
const BANNERS = ["ao-khoac", "tui-xach"];
const ROWS_BELOW = ["chan-vay", "quan"];

export type HomeRow = {
  key: string;
  /** `null`: the tops, whose name is a message. */
  name: string | null;
  slugs: string[];
  products: ProductCardData[];
};

type RowChoice = Omit<HomeRow, "products">;

function pick(menu: MenuEntry[], keys: string[]): RowChoice[] {
  const choices = menu.map((entry): RowChoice => {
    if (entry.kind === "tops") return { key: "tops", name: null, slugs: entry.slugs };
    const { slug, name } = entry.category;
    return { key: slug, name, slugs: [slug] };
  });
  return keys.flatMap((key) => choices.filter((choice) => choice.key === key));
}

export async function getHome() {
  const [categories, settings] = await Promise.all([getCategories(), getSettingsOrUnknown()]);
  const menu = categoryMenu(categories);
  const newest = (slugs: string[], size: number) =>
    getProducts(apiQuery({ ...NO_FILTERS, categories: slugs }, 1, size));
  const rows = async (keys: string[], size: number): Promise<HomeRow[]> => {
    const filled = await Promise.all(
      pick(menu, keys).map(async (row) => ({
        ...row,
        products: (await newest(row.slugs, size)).items,
      })),
    );
    return filled.filter((row) => row.products.length > 0);
  };
  const [latest, above, banners, below] = await Promise.all([
    newest([], ROW_SIZE),
    rows(ROWS_ABOVE, ROW_SIZE),
    rows(BANNERS, 1),
    rows(ROWS_BELOW, ROW_SIZE),
  ]);
  // The hero shows dresses; any new product when there are none.
  const hero = (above[0]?.products ?? latest.items)
    .flatMap((product) => product.images.slice(0, 1))
    .slice(0, 2);
  return { settings, latest: latest.items, above, banners, below, hero };
}
