# ADR 0037: The product gallery shows one photo at a time

- Status: accepted (owner's request of 2026-12-19: the product page showed two photos at once; one at a time wanted).
- Context: S04 (`main-screen-specs.md`) lists a "Gallery ảnh dọc" (a vertical gallery). The code showed
  the photos in two columns from 768 px.

## Decision

1. **Desktop (from 768 px).** One large photo, previous/next arrows on it, and a row of thumbnails under it.
   Clicking a thumbnail or an arrow changes the photo. The arrows are disabled at the first and last photo.
2. **Mobile.** Unchanged: photos side by side to swipe through, with dots.
3. **Colour change.** The gallery is remounted per colour, so it starts again at the first photo.

## Consequences

- S04 differs from the design in the gallery layout only; `docs/design/` is not changed.
- A thumbnail is a button with the same label as the mobile dot (`product.showPhoto`).

## Addendum: the size chart is a centred dialog

- Owner's request of 2026-12-19: the size chart (S04b, drawn as a drawer) opens as a popup in the middle of
  the screen. `SizeGuide` now uses the centred `Modal` (wide, with a cross in the corner and the "Đóng bảng
  size" button under the content) instead of `Drawer`. The "Hỏi Mirra về size" button still closes it, then
  opens the chat. `docs/design/` is not changed.
