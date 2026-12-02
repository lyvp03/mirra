# Provinces and wards of Vietnam (two levels, after the 2025 reform)

`admin_units.csv` is loaded by `python -m core_api.workers seed` (option `--admin-units`) into
`core.provinces` and `core.wards`. Approved by the owner in `docs/adr/0022-administrative-units-data.md`
(2026-12-02). Built 2026-12-02 from the two sources below.

## File (UTF-8, comma-separated, header row)

`level,code,province_code,name,lat,lng,coord_source`: 34 `province` rows and 3,321 `ward` rows
(3,355 in total), the shape of plan C4 section 4.

Codes are the official GSO codes: 2-digit provinces and 5-digit wards, with leading zeros kept.
Names are full official names such as "Thành phố Hà Nội" and "Phường Hoàng Mai". Upstream spells
tone marks the old way ("Hoà", "Thuỷ"). Every row has a coordinate; none needs the
province-centre fallback. Province rows carry a centre that no table stores (B4); it only fills in
a ward without a coordinate.

## Sources

1. Codes and names: ThangLeQuoc/vietnamese-provinces-database, dataset v5.2.0, latest decree
   388/NQ-UBTVQH16, generated 2026-09-20. File: `json/vn_only_simplified_json_generated_data_vn_units_minified.json`.
   The project builds it from the GSO list (danhmuchanhchinh.nso.gov.vn) and decree 19/2025/QĐ-TTg,
   plus the 2026 changes: Đồng Nai became a city on 30/04/2026, Quảng Ninh on 01/09/2026 and
   Bắc Ninh on 20/09/2026, and some xã were reclassified as phường. Ward codes did not change.
   Licence: MIT, Copyright (c) 2021 Thang Le Quoc. https://github.com/thanglequoc/vietnamese-provinces-database
2. Coordinates: tranngocminhhieu/vietnamadminunits, `data/processed/2025_34-province-3221-ward_with_location.csv`.
   It joins the `kinhdo`/`vido` points of sapnhap.bando.com.vn (scraped 2025-07-17) to the official codes.
   Licence of the repository: MIT, Copyright (c) 2025 Tran Ngoc Minh Hieu.
   All 3,321 points are found verbatim in the raw sapnhap.bando.com.vn scrape.
   The upstream origin of the points is "Bản đồ tra cứu các đơn vị hành chính Việt Nam" by
   Bộ Nông nghiệp và Môi trường and Nhà xuất bản Tài nguyên - Môi trường và Bản đồ Việt Nam
   (ISBN 978-632-622-303-3), labelled "Xuất bản phẩm không kinh doanh, phục vụ cộng đồng".
   The site states no open-data licence; ADR 0022 accepts it for the thesis. A commercial use has
   to revisit this or switch to OpenStreetMap centroids (ODbL, "© OpenStreetMap contributors").

## Attribution

Administrative unit codes and names: Vietnamese Provinces Database by Thang Le Quoc (MIT
License), based on the General Statistics Office list and Decision 19/2025/QĐ-TTg.
Centre coordinates: vietnamadminunits by Tran Ngoc Minh Hieu (MIT License), taken from
"Bản đồ tra cứu các đơn vị hành chính Việt Nam" (sapnhap.bando.com.vn), Bộ Nông nghiệp và
Môi trường / NXB Tài nguyên - Môi trường và Bản đồ Việt Nam.

## Known caveats

- Province points are the geographic centres from sapnhap, not the provincial capitals. The Hà Nội
  point is 17.3 km from Phường Hoàng Mai.
- sapnhap gives longitudes to 3 decimals and latitudes to about 4, so points are accurate to about
  100 m. Shorter values are only trailing zeros that were dropped.

Tests use `core_api/tests/data/admin_units_test.csv`, with codes no real unit uses (98, 99).
