# Plan: try-on foundations, UC12.1, UC12.2, UC14.2 (roadmap M7, rev 1, 2026-11-29)

Run under the owner's go-ahead for the whole roadmap. Design: B6 `4-2`, `2` (`ObjectStorage`); B5 `4-1`, `5-3`,
`2-6`; B4 `photo-consents`, `user-photos`, `8-1`, `8-2`; B1 `UC12`, `UC14`, `6-2`; B3 `4-3`, `5-4`.

## 1. Files
`domain/images.py` (`ImageValidator`, `PersonDetector`, `PersonBox`), `adapters/object_storage.py`
(`ObjectStorage`, `MinioStorage`), `adapters/person_detector.py` (`MediaPipePersonDetector`), migration 0006,
`models/tryon.py`, `repositories/tryon.py`, `schemas/` (D4: the chat DTOs move here), `services/tryon.py`,
`api/tryon.py`, `scripts/fetch_models.py`, fakes for storage and detector in `eval`.

## 2. Points the design leaves open
1. **Full body** = shoulders, hips and ankles of the single detected person visible inside the frame
   (MediaPipe pose landmarks, visibility > 0.5).
2. EXIF orientation is applied before the metadata is dropped, and the person check runs on that result.
3. Images over 40 megapixels are refused before decoding (memory).
4. `ObjectStorage.get` is added to B6's interface: job runners need the stored bytes.
5. Signed URLs live 15 minutes ("short" in B5 1-2).
6. **Sensitive photos** (UC12.2): not checked yet. D3 waits for the provider benchmark (ADR 0011).

## 3. Tests
TF-01 validator (type, size, pixels, person count, full body); TF-02 metadata removed, orientation kept;
TF-03 consent per terms version; TF-04 photo limit of 3, also under concurrency; TF-05 delete removes the file;
TF-06 permissions (guest, staff, unverified e-mail, other user, try-on disabled); TF-07 migration;
TF-08 MinIO adapter against the Compose MinIO. B9 F2, F5.
