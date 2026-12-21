# CityOps AI — Assumptions & Design Decisions

1. **Demo City & Geography**:
   - We model a synthetic Visakhapatnam area with 12 ward polygons in `data/geo/wards.geojson` (centered around 17.704° N, 83.300° E) and 15 sensitive places (schools, hospitals, fire stations) in `data/geo/sensitive_places.json`. The grid includes nearby Vizag areas such as Gajuwaka and Madhurawada.
   - `data/geo/README.md` documents how to swap in any real municipal GeoJSON file.

2. **Supported Languages**:
   - Configured via `SUPPORTED_LANGUAGES` env var (default: `en,te,hi,mixed`), where `mixed` represents code-mixed / transliterated Telugu-English or Hindi-English in Latin script (e.g., `"road meeda neellu aagipoyayi"`).
   - Every complaint record carries `language` and `is_synthetic` metadata.

3. **LLM & Embedding Providers**:
   - Default LLM provider is Anthropic Claude (`LLM_PROVIDER=anthropic`), with adapter support for `openai` and `ollama` (local).
   - Default multilingual embedding model is `BAAI/bge-m3` (configurable via `EMBEDDING_MODEL`).

4. **Database & Spatial Indexing**:
   - Production stack uses PostgreSQL 16 + PostGIS 3.4 with `GEOGRAPHY(Point, 4326)` / `GEOMETRY(Polygon, 4326)` and GiST indexes.
   - Unit tests run against an in-memory SQLite database (with spatial columns gracefully abstracted or mocked for non-PostGIS test runs) when a live PostGIS instance is not running locally, while Alembic migrations target PostGIS directly.

5. **Streaming & Checkpointing**:
   - Redpanda is used as a lightweight Kafka-compatible broker in Docker Compose.
   - Topics: `complaints.raw`, `sensors.traffic`, `sensors.water`, `news.raw`, `tickets.events`, and `complaints.dlq` (dead-letter topic).
   - LangGraph uses PostgreSQL checkpointing (`langgraph-checkpoint-postgres`) for durable human-in-the-loop interrupts.

6. **Docker Availability in Dev Environment**:
   - Docker CLI is not present in the current Windows shell environment, so `infra/docker-compose.yml` and `Makefile` are authored and validated syntactically, while Phase 1 Python modules, schemas, generators, and seeders are verified directly with `pytest` and Python CLI runs.
