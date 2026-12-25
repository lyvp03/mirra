# ADR 0047: the thesis demo server carries the dev shop's data

- Status: **accepted** (owner, 2026-12-25: "t muốn trên ec2 có đủ data như local này"; chose "shop sạch + demo": the
  catalog with every photo and the demo orders and reviews, without the test accounts, test orders, chats and
  uploaded photos of the dev shop).
- Context: B4 8-3 (seed data), B3 5-3 (deployment); ADR 0038 (`seed-demo`); `deploy/README.md`.

## Context

`deploy.sh first` loads only what `workers seed` reads from `mirra-data.zip`. The dev shop holds more, made
outside the seed after the archive was cut:

| On the dev shop only | Rows | Made by |
| --- | --- | --- |
| Garment-only try-on pictures (`FLAT_LAY`, `*-packshot.webp`) | 267 | the packshot batch (`mirra-export/tryon-packshots`) |
| Second-angle model photos (`MODEL`, `*-angle.webp`) | 259 | the angle batch (`mirra-export/anh-goc-khac`) |
| FAQs reworded from "em" to "tôi" | 3 | edited by hand on the FAQ screen |
| Support contacts (`support.phone`, `.zalo`, `.email`, `.hours`) | 4 | set by hand (ADR 0046) |
| Delivered demo orders and reviews | 4,677 / 2,599 | `workers seed-demo` (ADR 0038) |

Both photo batches wrote straight into the local bucket and database, so a new server would lack them: try-on would
fall back to the catalogue photos (the reason the packshots were made) and product pages would show one photo per
colour. ADR 0038 forbids `seed-demo` where `ENV` is `prod`, and the EC2 server runs with `ENV=prod`.

The thesis server is a demo: it takes no real orders, and the defence shows ratings, units sold and the Admin reports.

## Decision

1. **A demo bundle.** `scripts/demo_bundle.py export DIR` writes what the dev shop holds beyond the archive:
   `objects/` (the photos as keyed in the bucket `products`), `catalog.sql` (their `product_images` rows, matched by
   product slug, and the FAQ edits) and `settings.tsv` (the support contacts). It takes only rows of products that
   are in the archive, so test products stay behind. Every statement adds or changes only what differs.
2. **Loaded by `deploy.sh`.** `deploy.sh first` loads the bundle when `/srv/mirra/seed/demo` exists, after the seed
   and the first Admin and before the search index is built; `deploy.sh demo [DIR]` loads it on a running server
   and rebuilds the index. Photos go up with core's own MinIO user, rows through `psql`, settings through
   `workers set-setting` (history row and `settings.updated`, as an Admin's edit).
3. **`seed-demo --demo-shop`.** The guard of ADR 0038 stays: `seed-demo` still refuses `ENV=prod`, and the new flag
   is the deliberate opt-in. `deploy.sh` passes it only as part of loading the bundle.
4. **Left out.** Test accounts, test orders and their stock movements, chats, uploaded customer photos, and the
   dev-only settings (`webcam.budget_seconds` 400 and `webcam.daily_sessions` 20 raise the GPU bill; the server
   keeps the B1 defaults, and `deploy.sh first` sets `tryon.terms_version` itself).

## Consequences

- The server's reports and revenue include the demo orders (ADR 0038, Consequences). The server must not later
  become a shop that takes real orders without a wipe and a seed without the bundle.
- The bundle (about 17 MB) lives outside git, in `mirra-export/ec2-demo`; it is exported again after new photos are
  made on the dev shop. `catalog.sql` reaches products by slug, so it does not depend on row ids.
- The support contacts are example values; the Admin replaces them on the settings screen before the defence.
