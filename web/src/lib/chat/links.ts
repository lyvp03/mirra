// Slugs and addresses that arrive from the model or from tool data are checked before the page
// links to them or loads them.

// As ai-service accepts a product slug (`schemas/chat.py`).
const SLUG = /^[a-z0-9]+(?:-[a-z0-9]+)*$/;
const SLUG_LENGTH = 200;

const isSlug = (value: string) => value.length <= SLUG_LENGTH && SLUG.test(value);

/** The product page of a slug; `null` for anything that is not one. */
export function productHref(slug: string): string | null {
  return isSlug(slug) ? `/products/${slug}` : null;
}

/** The product a path of the shop is the page of. */
export function productOfPath(path: string): string | null {
  const slug = /^\/products\/([^/]+)$/.exec(path)?.[1];
  return slug && isSlug(slug) ? slug : null;
}

/** A photo address the page may load: a web address, or a path of this site. */
export function photoUrl(url: string): string | null {
  if (/^\/(?![/\\])/.test(url)) return url;
  try {
    const { protocol } = new URL(url);
    return protocol === "http:" || protocol === "https:" ? url : null;
  } catch {
    return null;
  }
}
