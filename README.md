# CityOps AI

CityOps AI is a multilingual municipal-complaint triage and operations dashboard. It accepts
complaints from configured channels, normalizes and deduplicates them, retrieves relevant municipal
policy, recommends a department and priority, and pauses high-priority cases for operator review.

## Run the application

Requirements: Docker Desktop with Compose, and enough disk/RAM for PostgreSQL/PostGIS, Redpanda,
Qdrant, Redis, Langfuse, and the BGE-M3 embedding model.

1. Copy `.env.example` to `.env` (`Copy-Item .env.example .env` in PowerShell).
2. Replace the password, worker token, JWT secret, Langfuse database password, salt, and
   `NEXTAUTH_SECRET` placeholders with unique random values. Add an LLM provider key if you need
   live classification and translation. Create a Langfuse project in the local UI and then add its
   public/secret keys to `.env` to enable trace delivery.
3. Start the stack from the repository root:

   ```powershell
   docker compose -f infra/docker-compose.yml up --build
   ```

   Compose runs the Alembic migration and reference-data seed jobs before starting the API. The
   seed job loads the Visakhapatnam reference geography, policies, and sensor readings. It does not
   load complaint records; upload a dataset or submit complaints to populate the ticket dashboard.
4. Verify readiness (must return HTTP 200 with reference data loaded):

   ```powershell
   curl http://localhost:8000/ready
   ```

   Expected response:
   ```json
   {"status":"ready","database":"ok","reference_data":"wards=12,policies=12","redis":"ok","qdrant":"ok","kafka":"ok"}
   ```

5. Open the dashboard at <http://localhost:8080>. API docs are at
   <http://localhost:8000/docs>, and the local Langfuse UI is at <http://localhost:3001>.
6. Stop the services with `docker compose -f infra/docker-compose.yml down`. This keeps named data
   volumes. Do not add `-v` unless you intend to delete the stored database and vector data.

The worker requires a working LLM provider to translate non-English complaints. If translation is
unavailable, the worker retries and sends the record to the complaints dead-letter topic rather than
inventing a translation. LLM keys are optional for startup; without them, English complaints may
use the explicit keyword-rule classifier fallback.

## Complaint processing

`POST /complaints` validates a complaint and queues it to Redpanda, returning `202 Accepted`. The
worker calls the authenticated internal API, which masks personal information, detects language,
translates when required, geocodes the complaint, and checks for retry idempotency and cross-channel
duplicates. The LangGraph workflow classifies, enriches with nearby data, searches Qdrant policy
evidence, recommends a responsible department, scores priority, validates its result, and either
dispatches an event or checkpoints for human review.

Approving a review resumes the saved workflow and publishes a `tickets.events` event that includes
the department. The project does not yet connect to separate city-department work-order systems;
the event is the integration boundary, not proof that an external department received the work.
Phone, WhatsApp, and review-site channels are represented by the complaint `source` field, but live
provider integrations are not configured.

Repeated delivery of the same queued record is idempotent. High-confidence cross-channel matches
are ignored and noted in the existing ticket's audit log when translated text similarity is at least
90%, locations are within 500 metres, and report times are within 48 hours.

## Complaint file imports

Administrators can preview and replace complaint data from CSV, XLSX/XLSM, or selectable-text PDF
tables. Scanned/image PDFs are not supported. Required fields are complaint text, latitude, and
longitude; channel, external ID, timestamp, and language can be mapped when present. Imports replace
tickets and incidents only; reference geography, policies, and sensor data are retained. Uploads
are limited to 15 MB and 5,000 rows.

## Development checks

```powershell
python -m pip install -e ".[dev]"
python -m pytest -q
python -m ruff check .
```

Tests inject in-memory brokers, vector stores, caches, locks, and checkpoint savers. They do not
replace a real Compose/Postgres/Qdrant/Kafka integration test.

## What is real vs simulated / pending

| Component | Status |
|---|---|
| LangGraph workflow (`StateGraph`, `interrupt()` / `Command(resume=...)`) | Real code; unit-tested with `InMemorySaver`; Postgres checkpointer requires live Postgres |
| Redpanda/Kafka, worker, DLQ, Redis pub/sub & Qdrant | Real adapters implemented; unit tests inject in-memory fakes from `tests/fakes.py` |
| API auth, RBAC, Department Officer scoping, CORS allowlist, rate limit, spam block | Implemented & regression-tested (`tests/test_phase3_security_regression.py`) |
| Multilingual hazard priority scoring (`config/hazards.yaml`) | Real configurable lexicon; `5/5` agreement / `0.0 pp` P1 gap on [`fairness_probe.py`](evaluation/fairness_probe.py) |
| Calibrated classifier & 500+ held-out evaluation | **Blocked** on independent human-labeled dataset (see [`docs/PRIORITY_RUBRIC.md`](docs/PRIORITY_RUBRIC.md) and [`HONEST_EVALUATION_NOTES.md`](evaluation/results/HONEST_EVALUATION_NOTES.md)) |
| Full Docker Compose stack (`api`, `worker`, `frontend`, `prometheus`, `grafana`) | Config validates (`docker compose config`); API image build & live integration test pending |

## Current limitations

- The included complaint corpus is synthetic and must not be presented as real city data.
- The project has no independently human-labelled dataset, so it does not claim a calibrated
  production classifier or verified per-language accuracy. Priority remains rule-based; the
  experimental priority model is not used for production decisions.
- Legacy metrics in `evaluation/baseline/` are circular/synthetic and not valid production claims.
- Department assignment is advisory and event-based until separate department systems are
  integrated.
- Dataset replacement is an administrative import (now requiring `confirm=true`), not a live channel connector.
- See [the audit tracker](docs/AUDIT.md) and [the assumptions](docs/ASSUMPTIONS.md) for verified
  behavior and remaining work.
