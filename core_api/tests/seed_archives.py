"""Small seed archives shaped like mirra-data.zip, built for tests."""

from __future__ import annotations

import io
import json
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

REAL_SEED = Path(__file__).resolve().parents[2] / "ai_service" / "data" / "seed" / "mirra-data.zip"

Data = dict[str, Any]


def webp(label: str) -> bytes:
    """Bytes that pass for a WebP file; different labels give different photos."""
    body = b"WEBP" + label.encode()
    return b"RIFF" + len(body).to_bytes(4, "little") + body


def _variants(prefix: str, colors: tuple[str, ...], sizes: tuple[str, ...]) -> list[Data]:
    return [
        {
            "sku": f"{prefix}-{c}-{size}",
            "color": color,
            "color_hex": "#efe7da",
            "size": size,
            "stock": 5,
        }
        for c, color in enumerate(colors)
        for size in sizes
    ]


def _image(file: str, color: str, *, primary: bool = False) -> Data:
    return {"file": file, "color": color, "is_primary": primary, "source": "medium_1.webp"}


def sample() -> Data:
    """Two categories, one size chart, a top and a skirt that share one photo."""
    return {
        "categories": [
            {"slug": "chan-vay", "name": "Chân váy", "slot": "BOTTOM", "sort_order": 2},
            {"slug": "ao-thun-croptop", "name": "Áo thun", "slot": "TOP", "sort_order": 1},
        ],
        "size_charts": [
            {
                "key": "nu_ao_dam",
                "name": "Áo & đầm nữ",
                "measures": ["bust"],
                "rows": [{"size": "S", "bust": "82-85", "weight_kg": "40-47"}],
            }
        ],
        "products": [
            {
                "slug": "daisy-top",
                "name": "Daisy Top",
                "name_vi": "Áo Hoa",
                "category_slug": "ao-thun-croptop",
                "size_chart_key": "nu_ao_dam",
                "description": "Áo hoa nhí.",
                "material": "Cotton",
                "price_vnd": 300_000,
                "compare_at_price_vnd": 400_000,
                "variants": _variants("TOP", ("Kem", "Đen"), ("S", "M")),
                "images": [
                    _image("images/daisy-top/kem-2.webp", "Kem"),
                    _image("images/daisy-top/kem-1.webp", "Kem", primary=True),
                    _image("images/daisy-top/den-1.webp", "Đen", primary=True),
                ],
            },
            {
                "slug": "daisy-skirt",
                "name": "Daisy Skirt",
                "name_vi": None,
                "category_slug": "chan-vay",
                "size_chart_key": None,
                "description": "Chân váy hoa nhí.",
                "material": None,
                "price_vnd": 350_000,
                "compare_at_price_vnd": None,
                "variants": _variants("SKIRT", ("Kem",), ("S",)),
                "images": [_image("images/daisy-skirt/kem-1.webp", "Kem", primary=True)],
            },
        ],
        "faq": {
            "policy_docs": [
                {
                    "slug": "giao-hang",
                    "title": "Chính sách giao hàng",
                    "content": "Phí giao hàng mặc định 30.000đ; miễn phí giao hàng cho đơn từ "
                    "500.000đ. Giao 2-4 ngày.",
                }
            ],
            "faqs": [
                {
                    "id": "faq-ship",
                    "question": "Phí ship bao nhiêu?",
                    "answer": "Phí 30.000đ; miễn phí cho đơn từ 500.000đ.",
                }
            ],
        },
        "files": {
            "images/daisy-top/kem-1.webp": webp("set"),
            "images/daisy-top/kem-2.webp": webp("back"),
            "images/daisy-top/den-1.webp": webp("black"),
            "images/daisy-skirt/kem-1.webp": webp("set"),  # the same photo as the top's
        },
    }


def write_archive(path: Path, change: Callable[[Data], None] | None = None) -> Path:
    data = sample()
    if change:
        change(data)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name in ("categories", "size_charts"):
            archive.writestr(f"mirra-data/{name}.json", json.dumps({name: data[name]}))
        archive.writestr("mirra-data/catalog.json", json.dumps({"products": data["products"]}))
        archive.writestr("mirra-data/faq.json", json.dumps(data["faq"]))
        for file, content in data["files"].items():
            archive.writestr(f"mirra-data/{file}", content)
    path.write_bytes(buffer.getvalue())
    return path
