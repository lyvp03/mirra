import Image from "next/image";

import { cn } from "@/lib/utils";

/**
 * A product photo filling its positioned parent. Never cropped (not every photo is 4:5) and
 * not optimised by Next: the files are small already, and the media host is not reachable from
 * the web server.
 */
export function ProductPhoto({
  src,
  alt,
  eager = false,
  className,
}: {
  src: string;
  alt: string;
  /** For a photo that is visible at once. */
  eager?: boolean;
  className?: string;
}) {
  return (
    <Image
      src={src}
      alt={alt}
      fill
      unoptimized
      loading={eager ? "eager" : "lazy"}
      className={cn("object-contain", className)}
    />
  );
}
