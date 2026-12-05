# Restore drill, 2026-12-05 (dev stack, plan C11 section 6)

Backup made with `core-worker backup --pg-dump "docker compose exec -T -e PGPASSWORD postgres pg_dump"` into the local
bucket `mirra-backup-local` (265 product objects mirrored), then restored with
`core_api/.venv/Scripts/python.exe -I scripts/restore_drill.py --pg-prefix "docker compose exec -T -e PGPASSWORD postgres"`.

```
Backup store 127.0.0.1:9000/mirra-backup-local: 1 dump sets
Restoring db/2026-12-05/mirra.dump into mirra_restore
  downloaded 1,434,346 bytes
  pg_restore finished without errors
  [ok] core.products: 193 rows (live now 193, 0 written since)
  [ok] core.users: 13 rows (live now 13, 0 written since)
  [ok] core.orders: 17 rows (live now 19, 2 written since)
  [ok] ai.search_documents: 43 rows (live now 43, 0 written since)
  [ok] core.alembic_version: ['0009'] (source ['0009'])
  [ok] ai.alembic_version: ['0008'] (source ['0008'])
Restoring products/2026-12-05/ into the bucket products-restore
  [ok] products-restore: 265 objects (backup set products/2026-12-05/: 265)
  [ok] products live now: 265 objects (0 added since)
RESTORE DRILL 2026-12-05: PASS
```

The drill accepts a restored count equal to or below the live one (orders were placed between the dump and the check);
Alembic versions must match exactly. The `tryon` bucket is never backed up (BR16). To repeat on the server before the
defence: B3 5-6, owner-todo rows 14 and 16.
