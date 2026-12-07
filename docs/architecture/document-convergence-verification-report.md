# Document Convergence — Verification Gate Report

Date: 2026-12-07
HEAD: f61b51f
Branch: feat/commandpalette-ai
Working tree: clean
CI: d58d626 SUCCESS, f61b51f pending

---

## 1. Repository and CI state

| Commit | CI | What |
|--------|----|------|
| f134d23 | SUCCESS | Auth store reference + notification deprecation |
| 56926f2 | CANCELLED | structured_data column + plan v2 (superseded) |
| 26641d2 | CANCELLED | Backfill v1 (superseded) |
| d58d626 | SUCCESS | Backfill v2 safety + path normalization |
| f61b51f | PENDING | Reader inventory + final safety refinements |

All commits are ancestors of HEAD. Working tree clean.

## 2. Migration verification

| Test | Result |
|------|--------|
| Alembic single head (6f9d44e8c1e6) | PASSED |
| down_revision (6a69b7d9c606) correct | PASSED |
| Linear ancestry from base | PASSED |
| Upgrade SQL (ADD COLUMN structured_data TEXT) | PASSED |
| Existing records preserved during upgrade | PASSED |
| Downgrade (DROP COLUMN structured_data) | PASSED (SQLite 3.35+) |
| Re-upgrade after downgrade | PASSED |
| Model metadata matches schema | PASSED (observed_at, structured_data confirmed) |

## 3. Backfill database safety

| Test | Result |
|------|--------|
| _verify_database_safe() called after app init, inspects resolved engine URL | PASSED |
| Production PG URL (postgresql://user:pass@prod.db...) refused | PASSED (exit 1) |
| Missing SHUNYA_SEED_ALLOWED refused | PASSED (exit 1) |
| FLASK_ENV=production refused | PASSED (exit 1) |
| SQLite in-memory allowed | PASSED |
| SQLite under /tmp/ allowed | PASSED |
| Unknown SQLite path refused | PASSED |
| Production host names blocked | PASSED |
| Production database names blocked | PASSED |
| Credentials redacted in logs | VERIFIED (code audit) |

## 4. Backfill fixture test results

6 legacy documents across 3 tenants (tenants 100, 200, 300):
- 2 with structured_data JSON (contract intelligence, meeting notes)
- 2 with missing data (no extracted_text, no content_hash)
- 1 with missing source file on disk
- 1 with long file path
- 1 pre-existing canonical record (id=10)

| Metric | Result |
|--------|--------|
| Legacy source count | 6 |
| Canonical pre-existing count | 1 |
| Successfully migrated | 6 |
| Skipped (pre-existing) | 1 (id=10) |
| Failed | 0 |
| ID collisions | 0 (none existed — legacy docs table has no inbound FKs) |
| Tenant ownership preserved | PASSED (all 3 tenants correct) |
| structured_data preserved | 2/2 records, JSON intact |
| File references transformed | 6/6 — file_path → storage_reference |
| Missing source files reported | 1 (id=3, file_size=0) |
| file_size recovered | 5/6 from filesystem |
| content_hash | 5 records with hash, 1 NULL → preserved as NULL |
| MIME type mapping | 6/6 mapped via _FILE_TYPE_TO_MIME |
| Lifecycle | All set to "migrated" (neutral, not "received") |
| Ingestion mechanism | All set to "migration" |
| Actor | All set from uploaded_by |
| Timestamps preserved | PASSED |

## 5. Idempotency and recovery

| Test | Result |
|------|--------|
| First run migrates expected records | 6 migrated, 1 skipped = 7 total |
| Second run produces no duplicates | 7 total (0 new) |
| Existing canonical records not overwritten | PASSED (id=10 unchanged) |
| Source data untouched | PASSED (documents table unchanged) |

## 6. Safety negative tests

All five safety layers tested with disposable SQLite databases:
1. SHUNYA_SEED_ALLOWED missing → REFUSED
2. FLASK_ENV=production → REFUSED
3. Production PG URL → REFUSED (by app safety guard)
4. Unknown SQLite path → REFUSED
5. Non-SQLite dialect → REFUSED

## 7. Reader/writer inventory

### Legacy `app.models.Document` consumers (NOT YET MIGRATED)

**Read-only:**
| File | Line | Purpose |
|------|------|---------|
| app/document/enrichment_pipeline.py | 15, 88, 118, 221 | Enrich docs → Person/Knowledge |
| app/document/extraction_pipeline.py | 20, 255, 260, 270, 354 | Extract entities → KnowledgeFacts |
| app/document/routes_api.py | 189, 269, 359 | Document API read routes |
| app/documents_api.py | 93, 137, 184, 459, 562 | Legacy document API routes |

**Write/mutate (Document CRUD):**
| File | Line | Operation |
|------|------|-----------|
| app/document/routes_api.py | 297 | Create Document |
| app/document/routes_api.py | 85-93, 209, 329, 420, 426 | Mutate extracted_text, structured_data, classification |
| app/documents_api.py | 269 | Create Document (upload) |
| app/routes.py | 1826 | Create Document (legacy store route) |
| app/document_runtime/runtime.py | 227 | Create Document |

**Critical note:** `app/document/intelligence.py` writes to `doc.classification` and `doc.structured_data` — these are mutations of the legacy Document model. The canonical DocumentRecord now has a `structured_data` column, but intelligence.py still writes to the legacy model.

## 8. Remaining risks

1. **Read-path cutover NOT DONE** — all 10 reader locations still use legacy model
2. **Write-path cutover NOT DONE** — all 6 writer locations still create legacy Document
3. **Frontend compatibility NOT VERIFIED** — document-browser.tsx calls `/api/v1/workspace/documents`
4. **Intelligence pipeline writes to legacy** — intelligence.py sets doc.classification and doc.structured_data on legacy model
5. **No read-path has been switched** — the backfill proves write safety only

## 9. Required founder decisions before next step

1. Approve backfill safety evidence and proceed to read-path cutover? [ ]
2. Commission intelligence pipeline migration (writes structured_data to canonical)? [ ]
3. Authorize legacy Document model deprecation timeline? [ ]

## 10. Gate status

```
DOCUMENT_BACKFILL_SAFE = TRUE
READ_PATH_CUTOVER_AUTHORIZED = FALSE
WRITE_PATH_CUTOVER_AUTHORIZED = FALSE
LEGACY_MODEL_REMOVAL_AUTHORIZED = FALSE
PRODUCTION_DEPLOYMENT_AUTHORIZED = FALSE
```