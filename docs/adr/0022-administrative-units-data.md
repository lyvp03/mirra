# ADR 0022: where the provinces, wards and their coordinates come from

- Status: accepted (owner, 2026-12-02)
- Affects: B4 `provinces-wards` (seed source), roadmap decision D3

## Context

B4 asks for the official administrative units with centre coordinates, which C5 uses to compute the delivery
distance from the warehouse in Hoàng Mai. Since 1 July 2025 (Decision 19/2025/QĐ-TTg) Vietnam has 34 provinces and
3,321 commune-level units in two levels; some were renamed or reclassified in 2026. The official list at the
General Statistics Office could not be reached; no official file carries coordinates.

## Decision

- Codes and names: *Vietnamese Provinces Database* by Thang Le Quoc (MIT), built from the GSO list and Decision
  19/2025, in its current version, so the shop shows today's names (ward codes are unchanged since July 2025).
- Centre coordinates: *vietnamadminunits* by Tran Ngoc Minh Hieu (MIT), whose points come from the map product
  "Bản đồ tra cứu các đơn vị hành chính Việt Nam" (sapnhap.bando.com.vn) of the Ministry of Agriculture and
  Environment and its publishing house. That product states no licence, only "non-commercial, for the community";
  for a thesis the owner accepts it, with the source named next to the data. A commercial use would have to revisit
  this or switch to OpenStreetMap centroids (ODbL; within Hà Nội they lie a median 0.34 km from these points).
- One CSV in `core_api` (`level, code, province_code, name, lat, lng, coord_source`, 3,355 rows) with a README
  carrying both licences and this attribution. Checked before use: counts against the official figure, unique codes,
  every ward in an existing province, every point inside Vietnam, the ward codes identical between both sources.

## Consequences

The seed loads the file idempotently (C4). Province points are geographic centres, not capitals; they matter only
as a fallback, which no ward needs today.
