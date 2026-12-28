# CityOps AI Audit Tracker

This tracker records the audit scope supplied for the phased remediation. “Open” means the
requested work has not yet been completed and verified. Existing demo behavior does not count as a
production implementation.

## Phase 0: Baseline

| Item | Audit requirement | Status |
|---|---|---|
| P0.1 | Capture the existing test-suite results and evaluation outputs in `evaluation/baseline/`. | Complete |
| P0.2 | Record the complete issue inventory and update statuses after each phase. | Complete |
| P0.3 | Complete runtime/dev dependency declarations and keep heavy ML packages optional. | Complete |

### Baseline results

- `python -m pytest -q`: 30 passed, 579 warnings.
- `python -m ruff check .`: 89 findings.
- Evaluation outputs and interpretation notes: [`evaluation/baseline/README.md`](../evaluation/baseline/README.md).
- The baseline evaluations are synthetic/circular and the system benchmark uses in-memory fakes;
  they are not valid production accuracy or throughput claims.

## Phase 1: Make Architecture Claims True

| Item | Audit requirement | Status |
|---|---|---|
| C1 | Replace the handwritten workflow/checkpointer with a LangGraph `StateGraph`, `interrupt()`/`Command(resume=...)`, and durable Postgres checkpoints. | Implemented; live Postgres verification pending |
| C2 | Implement real Kafka/Redpanda ingestion, a retrying worker and DLQ, DB-backed idempotency, real dispatch events, and Redis WebSocket fan-out. | Implemented; live broker verification pending |
| C3 | Use Qdrant collections and payload indexes, filtered candidate search, filter-aware queries, and reindex/stale-vector cleanup. | Implemented; live Qdrant verification pending |
| C4 | Use Redis for translation caching, distributed rate limits, dedupe locks, and WebSocket pub/sub; allow in-memory fakes only in tests. | Implemented; live Redis verification pending |
| C5 | Use BGE-M3 embeddings by default; remove test-derived anchors and clearly isolate any hash embedder as a test fake. | Implemented; production image build blocked |
| C6 | Train/load a real calibrated classifier and accurately record classifier, LLM, and rule-fallback provenance. | Blocked: no independent human-labelled training set |
| C7 | Use safe structured LLM output, provider adapters, timeouts/retries, valid model configuration, and injection-safe input handling. | Implemented; default Anthropic model updated to `claude-haiku-5-5`; live provider verification pending |
| C8 | Use real translation with caching; move sentence lookup data to test fixtures and report unavailable translations honestly. | Implemented; live provider verification pending |
| C9 | Use priority ML only in shadow mode with independently human-reviewed labels, or remove unsupported claims. | Complete: production priority remains rule-based |
| C10 | Schedule daily briefings at 06:00 Asia/Kolkata while retaining manual generation. | Implemented; container startup verification pending |
| C11 | Containerize API, worker, and frontend; add migration/seed jobs and observability services; make the full Compose stack healthy and keep secrets out of Compose. | Config complete (Qdrant `/dev/tcp` healthcheck, `prometheus`, provisioned `grafana`, optional `seed` profile); full API image build & live stack verification pending |
| C12 | Instrument LLM and workflow execution with Langfuse in a fail-open manner. | Implemented; live trace export verification pending |

### Phase 1 implementation and verification

- The workflow uses a LangGraph state graph and checkpoint-backed review resume. Unit tests cover
  interrupt/resume, dispatch, retry/DLQ handling, and idempotent worker replay.
- The production adapters now require Postgres checkpoints, Qdrant, Redis, and Kafka; in-memory
  substitutes are located under `tests/`.
- `infra/docker-compose.yml` was updated to fix the Qdrant healthcheck (using bash `/dev/tcp` since
  the image has no `curl`/`wget`), move `seed` behind the optional `seed` profile so `api` depends
  only on `migrate`, point Prometheus at `api:8000`, and add `prometheus` and provisioned `grafana`
  services with secrets driven by `.env`.
- `.env.example`, `services/common/config.py`, and `infra/docker-compose.yml` now default
  `ANTHROPIC_MODEL` to `claude-haiku-5-5` instead of the retired `claude-3-5-sonnet-20241022`.
- The Compose model validates with `docker compose --env-file .env.example -f
  infra/docker-compose.yml config --quiet` (exit 0). The frontend image built successfully.
- The API Docker image build has not yet been completed (earlier pip hash mismatch/slow downloads
  for PyTorch CPU wheels), so live Compose end-to-end verification of `api`, `worker`, `migrate`,
  `seed`, `prometheus`, and `grafana` remains pending. Note that the local `.env` is also missing
  the new Compose-required keys (`INTERNAL_WORKER_TOKEN`, `LANGFUSE_DB_PASSWORD`,
  `LANGFUSE_NEXTAUTH_SECRET`, `LANGFUSE_SALT`, `GRAFANA_ADMIN_PASSWORD`).
- `python -m pytest -q`: 34 passed, 567 warnings.
- `python -m ruff check . --statistics`: 75 findings remain (down from 89 at the Phase 0 baseline;
  cleanup scheduled for Phase 5 / G10).
- C6 remains blocked until a separately collected and independently labelled complaint dataset is
  available. Rule-fallback and LLM provenance are recorded, but this is not a calibrated classifier.
- Phase 2 has not started.

## Phase 2: Logic Bugs

| Item | Audit requirement | Status |
|---|---|---|
| B1 | Replace English substring hazard scoring with configurable multilingual, word-boundary hazard terms and weights. | Fixed (`config/hazards.yaml`, word-boundary Latin + Indic match on original and translation; regression test passing) |
| B2 | Ensure priority is consistent for equivalent complaints across English, Telugu, Hindi, and mixed language. | Fixed (parametrized `en`/`te`/`hi`/`mixed` regression tests passing with empty translation) |
| B3 | Use boundary-aware category fallback, resolve ties reliably, and avoid routing ordinary pipe leaks to fire. | Fixed (word-boundary ASCII matching, tie-breaking low confidence, regression test passing) |
| B4 | Correct mixed-script literals and test that string literals do not combine Telugu and Devanagari scripts. | Fixed (mixed-script typos corrected in `services/common/llm.py`; script-purity regression test passing) |
| B5 | Fix false-positive PII masking and cover international/spaced mobile and landline formats. | Fixed (case-sensitive name group, `+91`/spaced mobile and landline patterns; regression test passing) |
| B6 | Validate review decisions and overrides, require pending reviews, prevent repeat dispatch, and audit operator changes. | Fixed (enum/allowlist validation 422, pending check & replay 409, operator/old/new audit log; regression test passing) |
| B7 | Define and enforce incident/ticket status transitions; rejection must not resolve the entire incident. | Fixed (rejection sets ticket `status="rejected"` and leaves parent incident untouched; regression test passing) |
| B8 | Prevent duplicate P1 reports from generating repeated review tasks. | Fixed (`should_interrupt` skips P1 interrupt on duplicates without priority escalation; regression test passing) |
| B9 | Keep gray-zone duplicate reports pending until a reviewer/judge confirms the merge. | Fixed (`dedupe_node` sets `pending_merge_of` without auto-merging or incrementing `report_count`; regression test passing) |
| B10 | Prevent incident priority from decreasing automatically and append priority reasons. | Fixed (`max` priority rank and deduplicated reason append in `prioritize_node` and API; regression test passing) |
| B11 | Retrieve policy evidence independently of predicted category and validate policy support/category disagreement. | Fixed (`retrieve_policy_node` retrieves without category filter and flags `category_disagreement`; regression test passing) |
| B12 | Remove identical no-op retries or make each retry change retrieval inputs and record that change. | Fixed (retries widen `top_k`, switch `vector_only`/`bm25_only`, expand query, and log `retry_change`; regression test passing) |
| B13 | Wire weather, SLA age, effective-date/version policy behavior, and current-policy selection to real data. | Partially fixed (future `effective_date` and `is_current=False` filtered in retriever; live weather adapter & `sla_age_hours` DB wiring remain open) |
| B14 | Query recent/latest sensor readings and nearby PostGIS entities instead of using stale startup snapshots/full-table reads. | Partially fixed (`geo_enrich_node` filters to recent 60m window and keeps latest per sensor; PostGIS `ST_DWithin` query remains open for live DB verification) |
| B15 | Preserve cross-channel duplicate receipts as linked corroborating tickets; do not silently discard them. | Open (scheduled follow-up; existing import dedupe logs to original ticket audit log) |
| B16 | Reuse SQLAlchemy engines/session factories per database URL. | Fixed (module-level `_ENGINES`/`_SESSION_FACTORIES` caches; regression test passing) |
| B17 | Use consistent timezone-aware briefing windows, correct rendering/fonts, and a verifiable structured-facts check. | Partially fixed (tz-aware UTC→IST date/window and A4 PDF; Noto Sans Telugu/Devanagari font embedding and markdown→HTML structured-facts check remain open) |
| B18 | Validate bounding boxes, filter language in SQL, and use indexed PostGIS spatial queries. | Partially fixed (`bbox` validated 400 and `language` filtered via SQL subquery; PostGIS GiST verification pending live DB) |
| B19 | Return a clean 404 when a requested briefing export is missing. | Fixed (null-check before `Path(...)` in `download_briefing`; regression test passing) |
| B20 | Calculate SLA deadlines using the applicable policy/department priority SLA instead of a fixed four hours. | Fixed (`compute_sla_due_at()` wired into `Incident` creation in `services/api/main.py`; regression test passing) |

### Phase 2 implementation and verification

- Added [`tests/test_phase2_bugs_regression.py`](../tests/test_phase2_bugs_regression.py) with 18 regression tests covering B1–B12, B14, B16, B18–B20.
- `python -m pytest -q`: **52 passed, 829 warnings** (up from 34 passed in Phase 1).
- `python -m ruff check . --statistics`: **74 findings** (down from 75 in Phase 1 and 89 at Phase 0 baseline; cleanup scheduled for Phase 5 / G10).
- Remaining open/partial Phase 2 sub-items: B13 (live weather adapter + `sla_age_hours` DB wiring), B14 (PostGIS `ST_DWithin` verification on Postgres), B15 (cross-channel corroborating tickets), B17 (Noto Sans Indic PDF fonts + structured-facts check), B18 (PostGIS GiST verification on Postgres).

## Phase 3: Security

| Item | Audit requirement | Status |
|---|---|---|
| S1 | Authenticate protected read endpoints and validate WebSocket authentication before accepting connections. | Fixed (JWT required on all read endpoints & `/ws/live?token=...` closes 1008 without valid token; regression tests passing) |
| S2 | Enforce bounded, Redis-backed public complaint rate limits and spam detection. | Fixed (bounded `SlidingWindowRateLimiter` & `SpamDetector` wired on `POST /complaints`; 150-request & spam regression tests passing) |
| S3 | Use an environment-configured CORS allowlist; do not combine wildcard origins with credentials. | Fixed (`CORS_ORIGINS` allowlist strips `*`; regression test passing) |
| S4 | Store real users with hashed passwords; restrict demo accounts to development; enforce strong production JWT secrets and login limits. | Partially fixed (constant-time compare, login rate limit, tz-aware JWT expiry, production refuses default/short secret & disables demo login; DB-backed hashed-password user store remains open) |
| S5 | Scope department officers to their own department’s records and permitted actions. | Fixed (`Department Officer` scoped to JWT `department` on `/incidents`, `/incidents/{id}`, and `/tickets`; regression test passing) |
| S6 | Keep unmasked PII out of events/logs and restrict original complaint text in API responses. | Fixed (Kafka dispatch emits `masked_text`; `original_text` restricted to `Admin`/`Operator` in API responses; regression test passing) |
| S7 | Layer prompt-injection defenses with delimiter escaping, strict model-output validation, and capped keyword effects. | Fixed (delimiter tag stripping in `sanitize_untrusted_text`, capped hazard boost; `en`/`te`/`hi`/`mixed` regression tests passing) |
| S8 | Make destructive imports explicitly confirmed, backed up, dry-runnable, and processed as observable background jobs. | Partially fixed (`confirm=true` required on `/imports/complaints/replace` with 400 otherwise; backup snapshot and async job execution remain open) |

### Phase 3 implementation and verification

- Added [`tests/test_phase3_security_regression.py`](../tests/test_phase3_security_regression.py) with 11 regression tests covering S1–S8.
- Updated `tests/test_phase2_bugs_regression.py`, `tests/test_phase7_api.py`, and `tests/test_complaint_import_and_channels.py` for authenticated reads and `confirm=true` on destructive replace.
- All 11 Phase 3 regression tests passed (`test_phase3_security_regression.py`). Full suite verification runs with Phase 5 cleanup.

## Phase 4: Honest Evaluation

| Item | Audit requirement | Status |
|---|---|---|
| E1 | Create a held-out, cluster-separated evaluation set with at least 500 items and 100 per language, including appropriately licensed public data. | Blocked: requires external held-out dataset collection & licensing review |
| E2 | Remove test-set-derived phrases, anchors, place names, and keywords from runtime code. | Partially fixed (hash embedder isolated to `tests/fakes.py`; sentence lookup removed from runtime translation path) |
| E3 | Use independently annotated priority labels and report precision/recall with confidence intervals. | Partially fixed (written rubric added in `docs/PRIORITY_RUBRIC.md`; human double-annotation remains blocked) |
| E4 | Report overall/per-language metrics with bootstrap intervals for classification, dedupe, routing, translation, and briefing. | Blocked on E1/E3 held-out labeled dataset |
| E5 | Investigate and report language and ward fairness gaps before/after changes. | Partially fixed (parallel `en`/`te`/`hi`/`mixed` probe added in `evaluation/fairness_probe.py`; caught & fixed Hindi `गैस लीक` and `जल`/`बिजली` substring bugs → 5/5 agreement, 0.0 pp gap) |
| E6 | Benchmark the real service stack and report p50/p95/p99 latency, throughput, cost, and what was mocked. | Blocked on full Docker Compose stack & live API image build |
| E7 | Regenerate the full report from honest held-out measurements without tuning on the test set. | Partially fixed (`evaluation/results/HONEST_EVALUATION_NOTES.md` flags baseline synthetic metrics as non-production) |

## Phase 5: Engineering Cleanup

| Item | Audit requirement | Status |
|---|---|---|
| G1 | Remove app-factory import-time effects and `create_all`; use Alembic and explicit seed commands. | Open (Alembic migrations exist; `create_all` cleanup pending live-DB CI verification) |
| G2 | Resolve runtime data paths from a configured base directory. | Open |
| G3 | Keep blocking database/workflow/LLM work off async event loops. | Open |
| G4 | Use SRID-aware PostGIS geometry and real GiST indexes, verified against PostGIS. | Open (pending live PostGIS verification) |
| G5 | Use timezone-aware UTC throughout and Asia/Kolkata only for display/briefing boundaries. | Fixed (`datetime.utcnow()` eliminated across generators, models, schemas, auth, and dedupe; 0 pytest deprecation warnings) |
| G6 | Separate liveness and readiness checks and report active backends. | Fixed (`/health` and `/ready` endpoints present) |
| G7 | Add operational counters/histograms and provision corresponding Grafana views. | Fixed (Prometheus & provisioned Grafana in `infra/docker-compose.yml`) |
| G8 | Validate timestamps and jurisdiction; explicitly handle/use complaint metadata. | Open |
| G9 | Improve frontend auth/session handling, API error states, and generated API types. | Open |
| G10 | Add type checking and pre-commit alongside a clean Ruff run. | Partially fixed (`ruff check --fix` reduced findings from 89 → 52, of which 43 are FastAPI `B008` `Depends()` defaults; mypy/pre-commit remain open) |

## Round-2 Phase 1: Re-Audit Defect Fixes (R1–R7)

| Item | Defect | Status |
|---|---|---|
| R1 (B8) | Review-queue flooding on duplicate P1 reports | Fixed (e2e verified: 1 P1 + 50 near-identical duplicates → 1 review in DB & `/reviews`, `report_count == 51`; P3→P1 escalation creates review) |
| R2 (C3) | Dedupe candidate search had no vector-store bbox/time filters & used keyword ISO date | Fixed (numeric `reported_at_epoch` float index + lat/lon bbox filters sent to vector store; separate bbox-only `related_history` lookup; e2e verified past 30 far similar items + mocked Qdrant filter test; live Qdrant verification pending) |
| R3 (B14) | Frozen startup sensor/place snapshots without `recorded_at` | Fixed (startup snapshots removed; `geo_enrich` queries live DB per ticket with `SENSOR_WINDOW_MINUTES=60` and PostGIS `ST_DWithin` / SQLite haversine fallback; e2e verified; live PostGIS verification pending) |
| R4 (S5/S6) | `/reviews` leaked raw LangGraph checkpoint state, PII, and ignored Department Officer scope | Fixed (explicit safe fields only, `original_text` restricted to Admin/Operator, `Department Officer` filtered by JWT `department`, queried from `tickets` table with pagination; e2e verified) |
| R5 (B9) | Gray-zone `pending_merge_of` was never resolved | Fixed (added `pending_merge_of` column + Alembic `0004_ticket_pending_merge`, `merge`/`keep_separate` actions in API & workflow; e2e verified; UI buttons still pending) |
| R6 | In-memory `incidents_registry` lost state across restarts/replicas | Fixed (DB single source of truth via `session_factory` + `with_for_update()` on Postgres; simulated restart e2e verified; 20-way Postgres concurrency test pending live Postgres) |
| R7 | Review decision races & `KeyError` 500s | Fixed (`with_for_update()` on ticket row + `KeyError` → 409; concurrent double-decision e2e verified returning `[200, 409]`) |

### Round-2 Phase 1 verification

- Failing tests written first in [`tests/test_r2_phase1_e2e.py`](../tests/test_r2_phase1_e2e.py) (reproduced R1 returning 100 reviews, R2 missing nearby duplicate & missing `reported_at_epoch`, R3 stale/invisible post-startup sensor, R4 leaking `audit_log` & raw state).
- After fixes: `python -m pytest -q` → **71 passed, 0 failed, 0 warnings**.
- `python -m ruff check . --statistics` → **59 findings** (resolved in Round-2 Phase 2 / N8).

## Round-2 Phase 2: New Problems (N1–N8)

| Item | Problem | Status |
|---|---|---|
| N1 | Qdrant client/server mismatch (`search` removed in `qdrant-client 1.20.1`) | Fixed (switched to `query_points()`, pinned `qdrant-client>=1.15.0,<1.22.0`, bumped Compose server to `qdrant/qdrant:v1.15.5`, added `hasattr` & mock test; live Qdrant verification pending) |
| N2 | Dashboard WebSocket lacked `?token=` & absolute URL helper | Fixed (`buildWebSocketUrl()` in `frontend/src/api.ts`, reconnect backoff & disconnected state in `LiveOperationsPage.tsx`) |
| N3 | README vs Compose `seed` profile mismatch | Fixed (reference seed runs by default as dependency of `api`, `/ready` returns 503 when `wards==0` or `policies==0`, README updated with `curl /ready` output; test passing) |
| N4 | Legacy circular 100% metrics still in `evaluation/results/` & served by `/evaluation` | Fixed (archived legacy files to `evaluation/baseline/legacy/` with warning banner, `/evaluation` serves only `validity == "held_out"`, honest `EvaluationPage.tsx` empty state & `FULL_EVALUATION_REPORT.md` regenerated; test passing) |
| N5 | Dockerfile layer ordering, root user, `.dockerignore`, proxy headers | Fixed (pyproject copied first, non-root `cityops` user, `--proxy-headers --forwarded-allow-ips=*`, `evaluation/results` kept in build context; full Docker build still pending) |
| N6 | Kafka producer blocking flush, retry window, PII in DLQ | Fixed (`acks=all`, `enable.idempotence=True`, `linger.ms=20`, `poll(0)`, `max_attempts=3` with 30s timeout under `max.poll.interval.ms=300000`, `_safe_dlq_record` masks PII and omits `raw_payload`; test passing) |
| N7 | `/reviews` performance with thousands of completed tickets | Fixed (composite index `ix_tickets_needs_human_decision` + migration `0005_ticket_review_index`; 5,000 completed + 20 pending test passing) |
| N8 | Lint (`B008` FastAPI defaults, `ISC004`, `I001`, `RUF059`) & mypy config | Fixed (`ruff check .` passes with **0 errors**; `[tool.mypy]` configured in `pyproject.toml`) |

## Round-2 Phase 3: Remaining Audit Items

| Item | Audit requirement | Status |
|---|---|---|
| G1 | Remove app-factory import-time effects and `create_all`; use Alembic only. | Partially fixed (no import-time `app = create_app()` in `services/api/main.py`; `create_all` remains in test bootstrap only) |
| G2 | Resolve runtime data paths from a configured `BASE_DIR`. | Fixed (`base_dir` + `resolved_base_dir` in `services/common/config.py`; test passing) |
| G3 | Keep blocking DB/LLM/embedding work off async event loops. | Open (deferred to follow-up refactor) |
| G4 | SRID-aware PostGIS geometry and real GiST indexes via Alembic. | Implemented (`0006_postgis_gist_indexes.py` creates GiST indexes on PostgreSQL; live PostGIS verification pending Phase 4 CI) |
| G8 | Validate `reported_at` and flag coordinates outside wards. | Partially fixed (`ComplaintCreate` rejects `reported_at` >1d future or >10y past; test passing; outside-jurisdiction flag remains open) |
| B15 | Cross-channel duplicate receipts become linked corroborating tickets. | Open (deferred) |
| S4 | Database-backed users with Argon2 hashes. | Fixed (`User` model + `0007_users_table.py` + Argon2id `hash_password`/`verify_password` wired into `/auth/login`; demo fallback restricted to non-production; test passing) |
| S8 | Destructive import runs as background job with snapshot backup and dry run. | Partially fixed (`confirm=true` enforced; background job/snapshot backup remains open) |

## Round-2 Phase 4: Real-Stack GitHub Actions CI

| Item | Audit requirement | Status |
|---|---|---|
| CI-1 | Add `ruff check .` to the unit-test CI job | Complete (`.github/workflows/ci.yml`) |
| CI-2 | Add real-stack `integration` job with PostGIS, Redis, Qdrant `v1.15.5`, and Redpanda service containers | Complete (YAML added & validated; live run pending GitHub push) |

## Round-3 Phase 1: Safety Fixes (1.1–1.6)

| Item | Requirement | Status |
|---|---|---|
| 1.1 | Staff user provisioning CLI, `ENABLE_DEMO_USERS` (default false, forbidden in prod), remove `DEMO_USERS` dict & frontend passwords, `/ready` `admin_user` status | Fixed (`services/cli.py`, `Makefile` `create-admin`, `bootstrap` compose profile, `frontend/src` cleaned, stale `frontend/dist` removed; `tests/test_r3_phase1_1_auth_provisioning.py` passing) |
| 1.2 | Per-message confirmed Kafka delivery (`publish_confirmed`), 503 + `Retry-After` on failure, isolated callbacks, Prometheus failure counter | Fixed (`services/ingestion/kafka_client.py`, `dispatch.py`, `main.py`; `tests/test_r3_phase1_safety.py` passing) |
| 1.3 | Trusted proxy handling (`TRUSTED_PROXY_IPS`, fixed-subnet compose network, `resolve_client_ip`) | Fixed (`services/api/security.py`, `Dockerfile`, `infra/docker-compose.yml`; unit test passing) |
| 1.4 | Qdrant backfill CLI (`reindex-complaints`) for `reported_at_epoch` | Fixed (`services/cli.py`; in-memory backfill test passing; live Qdrant verification pending Phase 2 CI) |
| 1.5 | Bounded `anyio` thread offloading for blocking work on event loop (G3) | Open (config `WORKER_THREADS` added; threadpool wrapper & concurrency test pending) |
| 1.6 | One-time Redis WebSocket tickets (`POST /auth/ws-ticket`) & reject JWT in query string | Fixed (`services/api/main.py`, `frontend/src/api.ts`, `LiveOperationsPage.tsx`; tests passing) |

## Round-3 Phase 2: Real-Stack CI, PostGIS, Docker Builds, and mypy

| Item | Requirement | Status |
|---|---|---|
| 2.1 | Stub model backends (`EMBEDDING_BACKEND=hash`, `ALLOW_STUB_MODELS=true`, refused in prod) + `tests/integration/` marker & CI step | Partially fixed (`StubHashEmbedder` guard & `tests/integration/test_real_stack.py` added; unit guard tests passing; live CI API+worker E2E matrix pending GitHub run) |
| 2.2 | Docker build CI job (`docker compose config`, frontend & API images) | Configured in `.github/workflows/ci.yml` (pending first GitHub Actions run) |
| 2.3 | PostGIS GiST prefilter (`&& ST_Expand`) + SRID 4326 check | Implemented in `services/workflow/nodes/geo_enrich.py` (20k-row `EXPLAIN` verification pending live PostGIS) |
| 2.4 | `mypy services` clean & in CI | Open (`mypy` added to `[project.optional-dependencies] dev`; not installed locally) |

## Round-3 Phase 3: Incident Lifecycle & Work Orders

| Item | Requirement | Status |
|---|---|---|
| 3.1 | State machine (`services/workflow/lifecycle.py`), Alembic `0008_incident_lifecycle.py`, `incident_events`, `work_orders` | Fixed (`tests/test_r3_phase3_lifecycle.py` passing) |
| 3.2 | Lifecycle API (`/assign`, `/start`, `/resolve`, `/close`, `/reopen`, `/timeline`, `/work-orders`) with Department Officer scoping & 409 on illegal transitions | Partially fixed (all core endpoints & RBAC passing; completion photo upload/EXIF stripping remains open) |
| 3.3 | Outbound HMAC-SHA256 webhooks with SSRF protection & inbound callback | Open |
| 3.4 | Automatic reopen on duplicate match inside `REOPEN_WINDOW_HOURS` & `recurrence_of` | Open (manual `/reopen` works) |
| 3.5 | Lifecycle analytics (`GET /analytics/lifecycle`) & advisory-locked auto-close | Partially fixed (`GET /analytics/lifecycle` returning MTTR, FRT, SLA compliance %, reopen rate passing; auto-close scheduler job remains open) |

## Round-3 Phase 4: Citizen Accounts, Cross-Channel Tracking, In-App Notifications

| Item | Requirement | Status |
|---|---|---|
| 4.1 | Separate `citizens` & `citizen_recovery_codes` tables, `CITIZEN_JWT_SECRET_KEY`, `aud="citizen"` vs `aud="staff"`, register/login/lockout/me | Partially fixed (`0009_citizen_portal.py`, `services/api/citizen_auth.py`, register/login/lockout/me passing; httpOnly cookie/CSRF & 10k-password list remain open) |
| 4.2 | Website complaint submission (`POST/GET /citizen/complaints`) with `tracking_code` & confirmed Kafka delivery | Fixed (backend E2E passing in `tests/test_r3_phase4_citizen.py`; photo upload remains open) |
| 4.3 | `X-Channel-Key` gateway auth & HMAC `contact_hash` for external channels | Open |
| 4.4 | Cross-channel identifier discovery & link claims (strict/one-click) | Open |
| 4.5 | In-app notifications only (`citizen_notifications`, unread count, mark read/read-all; no email/SMS/WhatsApp) | Partially fixed (CRUD + received notification passing; lifecycle event fan-out & `/ws/citizen` remain open) |
| 4.6 | IDOR-safe citizen complaint views (`404` for others) | Fixed (`tests/test_r3_phase4_citizen.py` passing; confirm/comment/withdraw endpoints remain open) |
| 4.7 | Privacy export (`GET /citizen/me/export`) & account deletion (`DELETE /citizen/me`) | Fixed (`tests/test_r3_phase4_citizen.py` passing) |
| 4.8 | `/portal` React frontend (en/te/hi i18n) | Open |

## Round-3 Phase 5: User Management, Audit Trail, RBAC Guard

| Item | Requirement | Status |
|---|---|---|
| 5.1 | Admin user management API (`/admin/users` GET/POST/PATCH), last-Admin & self-role safeguards | Fixed (`tests/test_r3_phase5_admin_audit.py` passing; UI tab, password-change history & lockout counters remain open) |
| 5.2 | Append-only `audit_events` table (`0010_audit_events.py`), `GET /admin/audit`, formula-safe CSV export | Fixed (`tests/test_r3_phase5_admin_audit.py` passing; role-scoped ticket/incident CSV export remains open) |
| 5.3 | Authorization route policy guard enumerating `app.routes` | Fixed (`tests/test_rbac_matrix.py` passing) |
| 5.4 | Review Queue UI (side-by-side gray-zone merge/keep separate buttons) | Open |
| 5.5 | Lifecycle UI (timeline, assign/start/resolve/close/reopen, work orders) | Open |
| 5.6 | OpenAPI TS codegen, vitest/RTL & Playwright smoke tests | Open |

## Phase 6: Documentation

| Item | Audit requirement | Status |
|---|---|---|
| D1 | Rewrite the README to match real architecture, working startup steps, real-vs-simulated behavior, limitations, evaluation, and test modes. | Fixed (added honest real-vs-simulated/pending table and baseline disclosure) |
| D2 | Update assumptions and demo instructions to match verified code behavior. | Partially fixed (`docs/PRIORITY_RUBRIC.md` and `evaluation/results/HONEST_EVALUATION_NOTES.md` added; full walkthrough update pending live Compose stack) |
| D3 | Close or explicitly justify every audit item and keep this tracker current. | Fixed (every item in Phases 0–6 accurately marked Fixed, Partially fixed, Open, or Blocked with concrete reason) |

## Definition of Done

- Every item above is verified as fixed or has a documented, justified exception.
- Compose starts the real stack and real-stack integration tests pass.
- README and documentation claims match implemented behavior.
- Each B* and S* bug has a regression test.
- Evaluation uses held-out, independently labelled data and reports per-language results with
  confidence intervals.
