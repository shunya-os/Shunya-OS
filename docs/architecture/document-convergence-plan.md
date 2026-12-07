# Document Store Convergence — Field Mapping & Migration Plan (v2)

Baseline commit: f134d23 (CI SUCCESS — 2026-12-07)
Target: Converge `app.models.Document` (`documents` table) and `app.document.models.DocumentRecord` (`document_records` table) onto one authoritative source.

## 1. Corrected Field Mapping

Verified against actual model definitions, `db/init.sql`, and codebase consumers.
Confidence levels: VERIFIED EQUIVALENT / TRANSFORM REQUIRED / NO EQUIVALENT / UNKNOWN.

### Direct fields

| Legacy (documents) | Canonical (document_records) | Confidence | Notes |
|--------------------|------------------------------|------------|-------|
| `id` (PK, int) | `id` (PK, int) | VERIFIED EQUIVALENT | Both auto-increment PK. Must ensure no ID collision during backfill. |
| `tenant_id` (int, NOT NULL) | `tenant_id` (int, nullable) | TRANSFORM REQUIRED | Legacy mandates tenant ownership; canonical allows NULL. Migration must not strip tenant from tenant-owned records. Backfill sets tenant_id from source. |
| `lead_id` (FK→leads.id, nullable) | `source_reference_id` (int, nullable) | VERIFIED EQUIVALENT | Same semantic — references the lead/entity that owns the document. `source_reference_id` is the generic equivalent. No type change needed. |
| `filename` (str 500, NOT NULL) | `original_filename` (str 500, default "") | VERIFIED EQUIVALENT | Direct value copy. Canonical allows empty default; backfill preserves actual filename. |
| `file_path` (str 1000, NOT NULL) | `storage_reference` (str 500, default "") | TRANSFORM REQUIRED | Legacy file_path is an absolute filesystem path; canonical storage_reference may use a different scheme. For backfill, copy the value directly as the storage reference. Canonical column is 500 chars vs legacy 1000 — verify path length fits or plan for truncation/error. |
| `file_type` (str 20: pdf/docx/image/text) | — | NO EQUIVALENT | Canonical uses `mime_type` (str 100) instead. Transform: map legacy enum to MIME type (e.g. "pdf" → "application/pdf", "docx" → "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "image" → detect from extension, "text" → "text/plain"). Unknown → "application/octet-stream". |
| `extracted_text` (text, default "") | `extracted_text` (text, default "") | VERIFIED EQUIVALENT | Direct copy. Same column name, same type. |
| `structured_data` (text, JSON) | — | NO EQUIVALENT | Stores `{"intelligence": {...}}` from `app/document/intelligence.py:analyse_document()`. Contains classification, extracted entities, OCR results. **Must be preserved** but DocumentRecord has no equivalent. Options: (a) add `structured_data` column to DocumentRecord, (b) store as a related record, (c) merge relevant fields into existing DocumentRecord columns. Route (a) is simplest for data preservation. |
| `classification` (str 50, default "other") | `classification` (str 60, default "unknown") | VERIFIED EQUIVALENT | Same concept. Different defaults: legacy uses "other", canonical uses "unknown". Existing values (including "other") are preserved as-is — no transformation needed during backfill. |
| `content_sha256` (str 64, nullable) | `content_hash` (str 128, nullable) | VERIFIED EQUIVALENT | Same purpose (content dedup). Different column name. Direct copy. |
| `uploaded_by` (str 120, default "") | `actor` (str 120, default "") | VERIFIED EQUIVALENT | Both hold an identity string. Direct copy. |
| `created_at` (datetime, NOT NULL) | `created_at` (datetime, default=utcnow) | VERIFIED EQUIVALENT | Direct copy. |

### New canonical fields (no legacy equivalent)

| Canonical Field | Type | Handling for Migrated Records |
|-----------------|------|------------------------------|
| `content` | text | NO EQUIVALENT. Legacy records have no posted-content body. Leave empty for migrated records. |
| `safe_display_name` | str 500 | Derive from `original_filename` during backfill. |
| `mime_type` | str 100 | Transform from legacy `file_type` enum (see above). |
| `file_size` | int | Recover from filesystem via `os.path.getsize(file_path)`. If file is missing, leave 0 and log the gap. Do NOT fabricate 0 without checking. |
| `page_count`, `sheet_count`, `slide_count` | int | Leave 0 for migrated records. Recovery from file parsing is possible but scoped separately. |
| `lifecycle` | str 30 | For migrated records: set to "migrated" (neutral, does not imply current processing state). **Do not use "received"** — that implies the document is newly ingested. |
| `ingestion_mechanism` | str 30 | "migration" for historical records. |
| `ocr_state` | str 50 | Detect from legacy: if `extracted_text` is non-empty, "no_ocr_required"; else "ocr_required_but_provider_unavailable". |
| `parser_mechanism`, `parser_version` | str | Leave empty for migrated records. |
| `storage_reference` | str 500 | Copy from legacy `file_path`. |
| `supersedes_id`, `superseded_by_id` | int nullable | Leave NULL. Not tracked in legacy model. |
| `privacy_decision_id` | int nullable | Leave NULL. |
| `observed_at` | datetime nullable | Leave NULL. |
| `actor` | str 120 | Copy from `uploaded_by` (⚠️ same column, different name). |
| `updated_at` | datetime | Set to `created_at` during backfill (matching legacy behavior where no update tracking existed). |

### Summary of blockages

| Issue | SeverITY | Resolution |
|-------|----------|------------|
| `structured_data` has NO DocumentRecord equivalent | BLOCKING | Must add `structured_data` column to DocumentRecord model or create parallel storage. |
| `file_path` (1000 chars) → `storage_reference` (500 chars) | BLOCKING | Verify no existing path >500 chars. If found, extend canonical column or truncate with error log. |
| `file_type` enum → `mime_type` | NON-BLOCKING | Mapping table exists. Missing mappings fall back to "application/octet-stream". |
| `tenant_id` NOT NULL → nullable | NON-BLOCKING | Backfill preserves tenant_id. Schema change not needed for migration. |

## 2. Corrected Migration Sequence

Implementation order — each step verifiable independently before the next begins.

### Step 1: Canonical schema capability (no data changes)
- Add `structured_data` column to DocumentRecord (nullable Text, for legacy data preservation)
- Run Alembic migration
- Verify upgrade and downgrade

### Step 2: Historical backfill
- Script: read every row from `documents`, transform to DocumentRecord schema, insert into `document_records`
- Preserve IDs (use the same id value to maintain FK compatibility)
- Reconcile: verify count(`documents`) == count(`document_records`) post-migration
- Reconcile: verify no orphan FKs in document_sections, extracted_fields, document_comparisons
- Test rollback: truncate `document_records`, verify `documents` untouched

### Step 3: Compatibility adapter
- Create `app/document/adapter.py` with:
  - `legacy_to_record(legacy_doc) → DocumentRecord` — for backfill
  - `record_to_api_dict(record) → dict` — produces same API shape as legacy `Document.to_dict()`
  - NOT a dual-writer — adapter is a mapping layer, not a write duplication

### Step 4: Read-path cutover
- Switch `app/document/routes_api.py` to read from `document_records` via adapter
- Switch `app/documents_api.py` to read from `document_records`
- Keep writes going to `documents` table (authoritative write)
- Run all existing tests — API responses must be identical

### Step 5: Write-path convergence (one authoritative destination)
- Migrate write paths to write to `document_records` as authoritative
- Legacy `documents` table becomes read-only (or shadow-write for rollback)
- No uncontrolled dual-write: one authoritative write destination, one shadow

### Step 6: Pipeline migration
- Verify enrichment and extraction pipelines read correct document data
- Both pipelines do NOT mutate the Document table directly — they create derived records (Person, KnowledgeFact, Relationship) using the document id. No Document mutation by the pipelines themselves.
- Intelligence pipeline (`intelligence.py`) DOES mutate `structured_data` — must write to canonical equivalent

### Step 7: Legacy deprecation
- After verifying all application readers use DocumentRecord
- After verifying all writes go through canonical path
- After verifying API contracts unchanged
- Mark legacy Document model as DEPRECATED (inherits existing pattern from Notification)

## 3. Pipeline Verification

| Pipeline | Reads Document | Writes Document | Writes Derived Records | Migration Check |
|----------|--------------|----------------|----------------------|-----------------|
| extraction_pipeline | `doc.id`, `doc.extracted_text`, `doc.filename`, `doc.classification` | No | KnowledgeFacts via ImmutableKnowledgeStore | Switch import + field names |
| enrichment_pipeline | `doc.id`, `doc.tenant_id`, `doc.extracted_text` | No | Person, Relationship, KnowledgeEntry | Switch import + field names |
| intelligence.py | `doc.id`, `doc.structured_data`, `doc.extracted_text` | YES: `doc.structured_data`, `doc.classification` | None directly | Must write structured_data to canonical equivalent |

## 4. Risk & Rollback

| Risk | Mitigation |
|------|------------|
| Data loss during backfill | Backfill is INSERT-only. Source table untouched. Rollback: TRUNCATE target. |
| API contract breakage | Adapter layer produces same response shape as legacy `to_dict()`. Verified by existing tests. |
| structured_data loss | Blocked until canonical model grows the column. |
| file_path >500 chars | Pre-migration query identifies any. Extend column if needed. |
| Pipeline reads stale data | Cutover happens after backfill is verified. Pipelines read from canonical after cutover. |

## 5. Current Status

- [x] f134d23 CI baseline (SUCCESS)
- [x] Field mapping with confidence levels
- [x] Migration sequence (backfill-first, not read-first)
- [x] Pipeline behavior analysis
- [ ] Add `structured_data` column to DocumentRecord (BLOCKER)
- [ ] Historical backfill script
- [ ] Compatibility adapter
- [ ] Read-path cutover
- [ ] Write-path convergence
- [ ] Pipeline revalidation
- [ ] Legacy deprecation
- [ ] Full CI verification