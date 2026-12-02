const dong = new Intl.NumberFormat("vi-VN");

/** Money is an integer in VND, written the Vietnamese way in both languages: 649.000đ. */
export function formatVnd(amount: number): string {
  return `${dong.format(amount)}đ`;
}

/** The short form of the promo bar: 499K. Odd amounts stay in full. */
export function formatShortVnd(amount: number): string {
  return amount > 0 && amount % 1000 === 0 ? `${dong.format(amount / 1000)}K` : formatVnd(amount);
}

/** The "-31%" of a badge; 0 when there is nothing to show. */
export function discountPercent(price: number, salePrice: number | null): number {
  if (salePrice === null || price <= 0 || salePrice >= price) return 0;
  return Math.round(((price - salePrice) / price) * 100);
}

/** Products have a Vietnamese name beside the original one. */
export function productName(
  product: { name: string; name_vi: string | null },
  locale: string,
): string {
  return locale === "vi" ? product.name_vi || product.name : product.name;
}

/** Whether two colour names are the same; like the API, it ignores the case. */
export function sameColor(a: string, b: string): boolean {
  const plain = (name: string) => name.normalize("NFC").toLocaleLowerCase("vi");
  return plain(a) === plain(b);
}

const LETTER_SIZES = ["XXS", "XS", "S", "M", "L", "XL", "XXL", "XXXL"];

function sizeRank(size: string): [number, number, string] {
  const name = size.trim().toUpperCase();
  const letter = LETTER_SIZES.indexOf(name);
  if (letter >= 0) return [0, letter, name];
  if (/^\d+$/.test(name)) return [1, Number(name), name];
  return [2, 0, name];
}

/** Letter sizes small to large, then numbers, then the rest (core's `size_order`). */
export function compareSizes(a: string, b: string): number {
  const [x, y] = [sizeRank(a), sizeRank(b)];
  return x[0] - y[0] || x[1] - y[1] || x[2].localeCompare(y[2]);
}
