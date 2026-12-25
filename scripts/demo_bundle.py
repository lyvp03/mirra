#!/usr/bin/env python3
"""The demo bundle: what the local dev shop holds beyond `workers seed`, packed for the thesis demo
server (ADR 0047).

`workers seed` loads the catalog of `mirra-data.zip`. The dev shop has more on top of it, all of it
made outside the seed: the garment-only try-on pictures (FLAT_LAY) and the second-angle photos,
the FAQs reworded by hand, and the support contact settings. `export` writes them to a folder;
`deploy.sh demo` (or `deploy.sh first`, when the folder is on the server) loads them.

    DIR/objects/<key>     the photos, as they sit in the bucket `products`
    DIR/catalog.sql       their `product_images` rows, matched by product slug, and the FAQ edits;
                          every statement adds or changes only what differs, so it can run again
    DIR/settings.tsv      KEY<TAB>VALUE for `workers set-setting`, VALUE as JSON

Left out on purpose: products, photos and orders that are not in the archive (test data), stock,
and the settings other than the support contacts (the dev shop raises the webcam limits for testing;
the server keeps the defaults, which cap the GPU bill).

Export, from a checkout with `docker compose up -d` (reads the dev database and MinIO):
    uv run --project core_api python scripts/demo_bundle.py export ../mirra-export/ec2-demo
Upload, inside the core image on the server (deploy.sh pipes this file to the container):
    python - upload /demo
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

PRODUCTS_BUCKET = "products"
SETTINGS = ("support.phone", "support.zalo", "support.email", "support.hours")
DEFAULT_DSN = "postgresql://mirra_core:mirra_core_dev@127.0.0.1:5432/mirra"
DEFAULT_ARCHIVE = Path(__file__).resolve().parent.parent / "ai_service/data/seed/mirra-data.zip"


def literal(value: object) -> str:
    """A SQL literal; standard_conforming_strings is on, so only quotes are doubled."""
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    return "'" + str(value).replace("'", "''") + "'"


def image_sql(rows: list[dict]) -> str:
    values = ",\n".join(
        f"({literal(r['slug'])}, {literal(r['color'])}, {literal(r['kind'])}, "
        f"{literal(r['object_key'])}, {r['position']})"
        for r in rows
    )
    return (
        "INSERT INTO core.product_images (product_id, color, kind, object_key, position)\n"
        "SELECT p.id, v.color, v.kind, v.object_key, v.position\n"
        f"FROM (VALUES\n{values}\n) AS v(slug, color, kind, object_key, position)\n"
        "JOIN core.products p ON p.slug = v.slug\n"
        "WHERE NOT EXISTS (SELECT 1 FROM core.product_images i\n"
        "                  WHERE i.product_id = p.id AND i.object_key = v.object_key);\n"
    )


def faq_sql(rows: list[dict]) -> str:
    return "".join(
        f"UPDATE core.faqs SET question = {literal(r['question'])}, "
        f"answer = {literal(r['answer'])}, active = {literal(r['active'])}, updated_at = now()\n"
        f"WHERE id = '{r['id']}' AND (question, answer, active) IS DISTINCT FROM "
        f"({literal(r['question'])}, {literal(r['answer'])}, {literal(r['active'])});\n"
        for r in rows
    )


async def export(out: Path, archive_path: Path, dsn: str) -> None:
    import asyncpg
    from minio import Minio

    from core_api.adapters.seed_archive import SeedArchive
    from core_api.domain.seed import seed_id

    catalog = SeedArchive(archive_path).read()
    slugs = {p.slug for p in catalog.products}
    seeded_keys = {i.object_key for p in catalog.products for i in p.images}
    seeded_faqs = {seed_id("faq", f.key): f for f in catalog.faqs}

    conn = await asyncpg.connect(dsn)
    try:
        images = [
            dict(r)
            for r in await conn.fetch(
                "SELECT p.slug, i.color, i.kind, i.object_key, i.position"
                " FROM core.product_images i JOIN core.products p ON p.id = i.product_id"
                " ORDER BY p.slug, i.color, i.kind, i.position, i.object_key"
            )
            if r["slug"] in slugs and r["object_key"] not in seeded_keys
        ]
        faqs = [
            dict(r)
            for r in await conn.fetch(
                "SELECT id, question, answer, active FROM core.faqs ORDER BY id"
            )
            if r["id"] in seeded_faqs
            and (r["question"], r["answer"], r["active"])
            != (seeded_faqs[r["id"]].question, seeded_faqs[r["id"]].answer, True)
        ]
        settings = await conn.fetch(
            "SELECT key, value FROM core.settings WHERE key = ANY($1::text[]) ORDER BY key",
            list(SETTINGS),
        )
    finally:
        await conn.close()

    client = Minio(
        os.environ.get("MINIO_ENDPOINT", "127.0.0.1:9000"),
        os.environ.get("MINIO_ACCESS_KEY", "mirra_minio"),
        os.environ.get("MINIO_SECRET_KEY", "mirra_minio_dev"),
        secure=False,
    )
    objects = out / "objects"
    for key in sorted({r["object_key"] for r in images}):
        target = objects / key
        target.parent.mkdir(parents=True, exist_ok=True)
        client.fget_object(PRODUCTS_BUCKET, key, str(target))

    (out / "catalog.sql").write_text(
        "-- Demo bundle (scripts/demo_bundle.py, ADR 0047): extra photos and FAQ edits.\n"
        + (image_sql(images) if images else "")
        + faq_sql(faqs),
        encoding="utf-8",
        newline="\n",
    )
    lines = []
    for row in settings:
        value = json.loads(row["value"]) if isinstance(row["value"], str) else row["value"]
        if value not in ("", None):
            lines.append(f"{row['key']}\t{json.dumps(value, ensure_ascii=False)}\n")
    (out / "settings.tsv").write_text("".join(lines), encoding="utf-8", newline="\n")

    size = sum(f.stat().st_size for f in objects.rglob("*") if f.is_file())
    print(
        f"{out}: {len(images)} photo rows, {len({r['object_key'] for r in images})} objects "
        f"({size / 1e6:.1f} MB), {len(faqs)} FAQ edits, {len(lines)} settings"
    )


async def upload(source: Path) -> None:
    """Runs in the core image: core's own MinIO user writes the bucket `products`."""
    from core_api.composition import create_storage
    from core_api.core.config import Settings

    storage = create_storage(Settings())
    objects = source / "objects"
    files = sorted(f for f in objects.rglob("*") if f.is_file())
    if not files:
        # catalog.sql would then point product pages at photos that are not there.
        raise SystemExit(f"no photos in {objects}: is the bundle mounted?")
    for file in files:
        key = file.relative_to(objects).as_posix()
        await storage.put(PRODUCTS_BUCKET, key, file.read_bytes(), "image/webp")
    print(f"uploaded {len(files)} photos to {PRODUCTS_BUCKET}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    out = sub.add_parser("export", help="write the bundle from the dev shop")
    out.add_argument("dir", type=Path)
    out.add_argument("--archive", type=Path, default=DEFAULT_ARCHIVE)
    out.add_argument("--dsn", default=os.environ.get("DEMO_SOURCE_DSN", DEFAULT_DSN))
    put = sub.add_parser("upload", help="upload DIR/objects to the bucket (core image)")
    put.add_argument("dir", type=Path)
    args = parser.parse_args(argv)
    if args.command == "export":
        if args.dir.exists() and any(args.dir.iterdir()):
            print(f"{args.dir} is not empty", file=sys.stderr)
            return 2
        args.dir.mkdir(parents=True, exist_ok=True)
        asyncio.run(export(args.dir, args.archive, args.dsn))
    else:
        asyncio.run(upload(args.dir))
    return 0


if __name__ == "__main__":
    sys.exit(main())
