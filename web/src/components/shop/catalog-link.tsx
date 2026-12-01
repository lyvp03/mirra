import Link from "next/link";
import type { ComponentProps } from "react";

/**
 * A link to a catalog page, not fetched ahead. Next would render every linked page as it
 * scrolls into view, asking core-api once per card and using up the visitor's rate limit.
 */
export function CatalogLink(props: ComponentProps<typeof Link>) {
  return <Link prefetch={false} {...props} />;
}
