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

1. S01's hero is one silent film, `web/public/hero/lookbook.mp4` (H.264, 2160x800, 10.6 s, about 8.5 MB)
   with a poster, served by the web itself: a triptych of three models side by side on one dusty-pink
   studio backdrop, Fleur Top, Raven Mini Dress and Genevieve Vest, each camera moving slowly.
   - Owner, 2026-12-22: "ghép cho video 3 mẫu ở cạnh nhau chứ k hiển thị lần lượt", replacing a film
     that showed the three scenes one after another beside a column of words, which left an empty
     backdrop in the middle of the hero.
   - Each panel plays a 5.3 s stretch of its clip forward then back, so the loop has no jump, and the
     panels start a third of the loop apart so they do not move in step. The stretches are chosen so
     no head is cut ("bị cắt mất đầu", said of an earlier vest clip) and no studio edge shows.
2. The film covers the box (`object-cover`): 27:10 from `md`, its own shape; 16:9 from `sm`; 4:5 on
   phones, which shows the middle model. The words sit at the bottom centre, over the middle model's
   black dress and a soft dark shade, in ivory (`--color-ivory`, "chữ màu trắng kem"). The film is
   decoration (`aria-hidden`): the heading and the link carry the meaning.
   - Owner, 2026-12-22, on the first version, a 480p film stretched over a 2:1 box: "video quá to và bị
     vỡ, chất lượng kém". In the triptych each panel is shown near its real size.
   - The backdrop's colour is named `blush`, not `hero`: Tailwind 4 reads `text-hero` as a colour when
     `--color-hero` sits next to `--text-hero`, which turned the title pink on pink.
     `globals.test.ts` forbids the clash.
3. It autoplays muted, loops and plays inline, with no control over it.
   - Owner, 2026-12-22: "bỏ nút phát video đi". This replaces the pause/play button this point first
     had (WCAG 2.2.2, moving content longer than 5 s); the film is silent and decorative, and the owner
     prefers the clean frame. It plays with reduced motion too, like the product card's photos, so
     nothing stops it.
4. The home data no longer picks hero photos. The hero's words are the collection's name,
   "Elegant" (the owner's name for it, 2026-12-22), a small label above it ("Bộ sưu tập 2026") and the
   link to the catalog; the owner dropped the slogan ("bỏ slogan đi"). The name is set in a calligraphy
   script, Great Vibes (`--font-script`, 4.5 rem on phones, 7 rem from `md`), the label and the link in
   spaced capitals of Cormorant Garamond (`--font-serif`), after the owner's example of a wedding
   calligraphy paired with spaced serif capitals. Both fonts carry Vietnamese.
5. The standalone Docker image copies `public/`, which Next.js leaves out of `.next/standalone`.

How the film was made (outside the repo, `mirra-export/video-hero`): a close-up still per scene made
from the product's model photo with gpt-image (the face and the garment kept), padded so the camera
has room to move. Each clip is a 1080p film from Adobe Firefly (Veo 3.1 Fast, first and last frames):
the last frame is the close-up, so the clip ends on the real face, and the prompt holds the photo's
colour grade to the end. Raven's first frame is a close crop of her full-length still, upscaled with
Real-ESRGAN, because from the full-length still the face was too small to anchor and Veo drew a
different one. Veo still lifted saturation and warmth mid-clip in Fleur's film, so that clip was
graded back towards the photo.

The triptych (`build_triptych_1080.sh`, ffmpeg) crops each clip to 972x1080 around its model and
scales it to 720x800 (Lanczos); the three sit side by side. The three backdrops were lit differently
and each brightens left to right, so per channel a gain that ramps across the panel brings both of its
edges to one shared backdrop colour, which hides the seams (backdrop step at the left seam: 24 levels
before the ramp, 6 after), then one shared look. x264 crf 21, `-tune film`.
- The shared backdrop is a light lilac pink (RGB 210,186,206 before the look; saturation 0.92,
  gamma 1.0). Owner, 2026-12-23, on a first cool mauve grade (185,170,179; saturation 0.80,
  gamma 0.87): "màu video tối quá", "cần tone về hơi tím hồng 1 chút". Mean brightness rose from
  138 to about 166, the level of the clips themselves. The gains tint the whole frame, so the grade
  stops at a light tint: a stronger lilac turned the cream lace and the white vest pink.

An earlier version (2026-12-22) was made from FASHN's free 480p clips with every frame upscaled x4 by
Real-ESRGAN after the owner's "video vẫn vỡ quá, làm nét nữa"; the 1080p clips replace it.

## Consequences

- The hero no longer changes with the catalog; a new film means a new file and a commit.
- Each Firefly 1080p try is scarce (a few a day per account, and a try the guidelines block still counts),
  so a new scene costs days, not minutes.
- The film adds about 8.5 MB to the first visit of the home page (`preload="auto"`); the poster shows
  until it loads.
