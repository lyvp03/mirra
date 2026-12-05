"use client";

// Reading a picked photo in the browser before it is sent (D9): its size in pixels and a preview.
// Core checks the bytes again; this only spares a refused upload.

export type PixelSize = { width: number; height: number };

/** The photo's size once decoded, or `null` when the browser cannot read it as an image. */
export async function readImageSize(file: Blob): Promise<PixelSize | null> {
  if (typeof createImageBitmap === "function") {
    try {
      const bitmap = await createImageBitmap(file);
      const size = { width: bitmap.width, height: bitmap.height };
      bitmap.close();
      return size;
    } catch {
      return null; // not an image the browser can decode
    }
  }
  const url = URL.createObjectURL(file);
  try {
    return await new Promise<PixelSize | null>((resolve) => {
      const image = new Image();
      image.onload = () => resolve({ width: image.naturalWidth, height: image.naturalHeight });
      image.onerror = () => resolve(null);
      image.src = url;
    });
  } finally {
    URL.revokeObjectURL(url);
  }
}

/** A `blob:` address for an `<img>`; the caller revokes it once the preview is gone. */
export function previewUrl(file: Blob): string {
  return URL.createObjectURL(file);
}

export function revokePreview(url: string): void {
  URL.revokeObjectURL(url);
}
