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

1. S01's hero is one silent film, `web/public/hero/lookbook.mp4` (H.264, 1944x720, 10 s, about 6.4 MB)
   with a poster, served by the web itself: a triptych of three models side by side on one dusty-pink
   studio backdrop, Fleur Top, Raven Mini Dress and Genevieve Vest, each camera moving slowly.
   - Owner, 2026-12-22: "ghép cho video 3 mẫu ở cạnh nhau chứ k hiển thị lần lượt", replacing a film
     that showed the three scenes one after another beside a column of words, which left an empty
     backdrop in the middle of the hero.
   - Each panel plays its clip forward then back, so the loop has no jump, and the panels start a third
     of the loop apart so they do not move in step. The vest model keeps only her first 2.5 s, played
     forward and back twice: later in her clip the camera rises past her head ("bị cắt mất đầu").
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
has room to pull back; FASHN image-to-video (free plan, 480p, 5 s) pulling the camera back from that still;
each clip reversed with ffmpeg so it ends on the close-up, where the face is the real one. Each panel is
cropped to 432x480 around its model and brought to 648x720 (`build_triptych.sh`): every frame is
upscaled x4 by Real-ESRGAN (`realesrgan-x4plus`, run locally on the GPU) for real detail in eyes,
lace and hair, then scaled down and mixed 65/35 with a plain clean-up of the original (`deblock`,
`hqdn3d`, Lanczos, light `cas`) so skin and hair stay natural; fine moving grain on top (x264
`-tune grain`, crf 19). The owner asked for it after the plain clean-up: "video vẫn vỡ quá, làm nét
nữa". Measured on the middle model's face, frame-to-frame change rose 6% (sharper edges moving), not
the jump a flickering upscale would give.

## Consequences

- The hero no longer changes with the catalog; a new film means a new file and a commit.
- The film is still made from 480p clips: the upscale adds detail but cannot match a film made at 1080p. A 1080p film (Firefly with first and last
  frames) can replace the file without code changes.
- The film adds about 6.4 MB to the first visit of the home page (`preload="auto"`); the poster shows
  until it loads.
