# CityOps AI — Smart-City Operations Assistant

Multilingual citizen complaint triage, cross-language deduplication, policy-grounded RAG routing, human-in-the-loop (HITL) approval, SQL-fact-checked daily briefings, and a live geospatial dashboard.

## Architecture

```mermaid
flowchart LR
    Sources["Citizen / 311 / Sensors"] --> Kafka["Redpanda (complaints.raw, sensors.*, dlq)"]
    Kafka --> Norm["Normalizer (PII Mask, Lang Detect, Translate, Ward Geocode)"]
    Norm --> DB["PostgreSQL + PostGIS & Qdrant & Redis"]
    Norm --> Graph["LangGraph 9-Node Workflow (Classify -> Geo -> Dedupe -> RAG -> Route -> Prioritize -> Validate -> HITL -> Dispatch)"]
    Graph --> Events["tickets.events & Webhooks"]
    Graph --> API["FastAPI + WebSocket + JWT RBAC"]
    API --> UI["React + Leaflet + Recharts Dashboard"]
    DB --> Briefing["Daily Briefing Graph (SQL Fact-Check -> HTML/PDF)"]
```

## Quick Start (8 Steps)

1. Copy `.env.example` to `.env` and set `ANTHROPIC_API_KEY` (or `OPENAI_API_KEY` / `LLM_PROVIDER=ollama`).
2. Start infrastructure (Redpanda, Postgres+PostGIS, Qdrant, Redis, Langfuse): `make up`
3. Run database migrations: `make migrate`
4. Seed wards, sensitive places, policies, complaints, and sensors: `make seed`
5. Start the FastAPI backend: `uvicorn services.api.main:app --reload --port 8000`
6. Start the React dashboard: `cd frontend && npm install && npm run dev`
7. Open `http://localhost:5173` (API docs at `http://localhost:8000/docs`).
8. Run the test suite anytime: `make test`

## Importing Complaint Data

Sign in as an Admin and open **Import Data** to preview and replace the complaint/incident dataset
from CSV, XLSX/XLSM, or a selectable-text PDF table (scanned PDFs are not supported). Required
columns are complaint text, latitude, and longitude; other columns such as `channel`, `external_id`,
`reported_at`, and `language` are auto-detected when present and can be mapped before import.
Imports replace tickets and incidents only; wards, policies, sensitive places, and sensor data are
preserved. The upload is limited to 15 MB and 5,000 rows.

The complaint API also accepts a `source` channel: `web`, `online_review`, `phone`, `whatsapp`,
`offline_register`, or `other`. High-confidence repeats across channels are suppressed when the
translated text similarity is at least 90%, the reported locations are within 500 m, and timestamps
are within 48 hours. The repeat is recorded in the original ticket's audit log without creating a
second ticket or increasing its incident report count. Live WhatsApp/phone/review-provider
connectors are not configured; those systems can post to `POST /complaints` with the appropriate
`source` value.

## Documentation & Evaluation
- Design assumptions: [ASSUMPTIONS.md](docs/ASSUMPTIONS.md)
- Live demo walkthrough: [DEMO.md](docs/DEMO.md)
- Full evaluation report: [FULL_EVALUATION_REPORT.md](evaluation/results/FULL_EVALUATION_REPORT.md)
