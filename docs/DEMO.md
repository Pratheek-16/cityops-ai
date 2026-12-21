# CityOps AI — Demo Script

1. **Live Operations Map (`/`)**:
   - Toggle the 5 map layers (`incidents`, `heatmap`, `wards`, `sensors`, `sensitive`).
   - Click Ward `W01` on the choropleth to filter incidents to Dwaraka Nagar.
2. **Submit a Multilingual P1 Complaint (`POST /complaints`)**:
   - Send `"MVP Colony market daggara gas leak smell vasthundi, urgent help pampandi!"` (`mixed` language).
   - Observe PII masking, language detection (`mixed`), cross-lingual policy retrieval (`POL-GAS-01`), P1 prioritization, and HITL interrupt.
3. **Human-in-the-Loop Review (`/reviews`)**:
   - Toggle side-by-side original vs. English translation.
   - Sign in as `operator@cityops.local` on `/admin` and click **Approve** to resume the checkpointed workflow and dispatch to `fire_emergency`.
4. **Cross-Language Deduplication**:
   - Submit the Telugu and English variants of the King George Hospital water main burst; verify they merge into one incident (`report_count = 2`) and skip re-routing.
5. **Daily Briefing (`/briefings`)**:
   - Click **Generate Today's Briefing**, verify `Fact-Check: PASSED`, and download the HTML and PDF reports.
6. **Evaluation & Traces (`/evaluation`)**:
   - Inspect per-language metrics and open Langfuse traces.
7. **Complaint Data Import (`/import`)**:
   - Sign in as Admin, preview a CSV/Excel/text-PDF complaint table, confirm the column mappings, and replace the complaint/incident dataset.
   - Include a `channel` column (`web`, `online_review`, `phone`, `whatsapp`, `offline_register`, or `other`) to retain where each report came from.
