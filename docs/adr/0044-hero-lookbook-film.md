# ADR 0044: the home hero is a lookbook film, not a slider of catalog photos

- Status: **accepted** (owner, 2026-12-22: "phần này sẽ hiện video như quay trong studio lookbook
  của các người mẫu với góc quay chuyên nghiệp, kích thước video sẽ fill toàn bộ khung này"; the clips
  approved one by one, then "lấy video đạt và hiển thị lên web").
- Context: B8 `main-screen-specs.md` (S01: "hero slider"); plan C2 (S01: one slide of catalog photos).

## Context

The hero showed one slide: the words beside two catalog photos of the newest dresses. The owner wants
the shop to open like a fashion house's site: a short studio film of models wearing Mirra pieces,
filling the whole hero box.

## Decision

1. S01's hero is one silent film, `web/public/hero/lookbook.mp4` (H.264, 1280x720, 14 s, about 5 MB)
   with a poster, served by the web itself. Three scenes on one dusty-pink studio backdrop, joined by
   0.5 s dissolves: Fleur Top (camera slides sideways), Raven Mini Dress (camera pushes in), Genevieve
   Vest (camera rises from her feet to her face).
2. The hero is a band of the backdrop's colour (`--color-blush`): the words on the left two fifths, the
   film on the right three fifths at its own 16:9, its left edge faded into the band. On phones the
   film comes first and the words under it. The film is decoration (`aria-hidden`): the heading, text
   and link carry the meaning.
   - Owner, 2026-12-22, on a first version where the film filled a 2:1 box under the words: "video quá
     to và bị vỡ, chất lượng kém". A 480p source stretched across the whole page shows its blocks; at
     its own shape in three fifths of the page it is shown near its real size.
   - The token is not named `hero`: Tailwind 4 reads `text-hero` as a colour when `--color-hero` sits
     next to `--text-hero`, which turned the title pink on pink. `globals.test.ts` forbids the clash.
3. It autoplays muted, loops and plays inline. A button pauses and plays it (WCAG 2.2.2, moving content
   longer than 5 s); its name says what a click does. It plays with reduced motion too, like the
   product card's photos (the owner's choice for that card); the button is how to stop it.
4. The home data no longer picks hero photos. The hero's words are only the title "Lookbook 2026" and
   the link to the catalog: the owner dropped the slogan and its line ("bỏ slogan đi", 2026-12-22).
   The title is set in a display serif, Cormorant Garamond italic (`--font-display`, 3.25 rem on
   phones, 5 rem from `md`), in the logo's wine rather than black ("chữ đen đổi thành màu khác"); the
   link is a wine outline in small spaced capitals. Both follow how fashion houses set a lookbook
   cover: one tonal colour taken from the picture, a large serif, a light call to action, the words on
   the same left line as the logo and the sections below.
5. The standalone Docker image copies `public/`, which Next.js leaves out of `.next/standalone`.

How the film was made (outside the repo, `mirra-export/video-hero`): a close-up still per scene made
from the product's model photo with gpt-image (the face and the garment kept), padded so the camera
has room to pull back; FASHN image-to-video (free plan, 480p, 5 s) pulling the camera back from that still;
each clip reversed with ffmpeg so it ends on the close-up, where the face is the real one. The 480p
clips are cleaned up on the way to 720p: `deblock` and `hqdn3d` remove the compression blocks of the
flat backdrop, a Lanczos upscale with light `cas` sharpening, then fine moving grain so the backdrop
reads as film rather than as smooth plastic (x264 `-tune grain`, crf 19).

## Consequences

- The hero no longer changes with the catalog; a new film means a new file and a commit.
- The film is still made from 480p and stays soft up close. A 1080p film (Firefly with first and last
  frames) can replace the file without code changes.
- The film adds about 5 MB to the first visit of the home page (`preload="auto"`); the poster shows
  until it loads.
