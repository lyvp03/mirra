"use client";

import { toString as drawQr } from "qrcode";
import { useEffect, useState, type ReactNode } from "react";

import { cn } from "@/lib/utils";

/**
 * A QR code drawn in the browser from its payload (ADR 0026 D6): an SVG, as a data address of an
 * `<img>`, so nothing of the payload reaches the page as markup.
 */
export function QrImage({
  value,
  alt,
  className,
  placeholder,
  fallback,
}: {
  value: string;
  alt: string;
  className?: string;
  /** While the code is drawn. */
  placeholder?: ReactNode;
  /** When the payload cannot be drawn (too long, odd characters). */
  fallback?: ReactNode;
}) {
  // The drawing of one payload; another payload is drawn anew.
  const [drawn, setDrawn] = useState<{ value: string; src: string | "failed" } | null>(null);
  useEffect(() => {
    let current = true;
    drawQr(value, { type: "svg", margin: 1, errorCorrectionLevel: "M" })
      .then((svg) => {
        if (!current) return;
        setDrawn({ value, src: `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}` });
      })
      .catch(() => {
        if (current) setDrawn({ value, src: "failed" });
      });
    return () => {
      current = false;
    };
  }, [value]);
  const src = drawn?.value === value ? drawn.src : null;
  if (src === "failed") return <>{fallback}</>;
  if (src === null) return <>{placeholder}</>;
  // A data address needs no optimisation, and next/image would refuse it.
  // eslint-disable-next-line @next/next/no-img-element
  return <img src={src} alt={alt} className={cn("bg-white", className)} />;
}
