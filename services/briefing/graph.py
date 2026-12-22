"""Fact-checker, HTML/PDF publisher, and Daily Briefing Graph."""

from datetime import UTC, datetime
import html
import json
from pathlib import Path
import re
from typing import Any
from zoneinfo import ZoneInfo

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
from sqlalchemy.orm import Session

from services.briefing.aggregator import gather_24h_sql_metrics
from services.common.models import Briefing
from services.workflow.nodes.retrieve_policy import HybridPolicyRetriever

IST = ZoneInfo("Asia/Kolkata")


def extract_authorized_numbers(metrics: dict[str, Any]) -> set[str]:
    """Collect every integer/float that is legitimately backed by SQL metrics."""
    allowed: set[str] = {"24", "1", "2", "3", "4"}  # 24h window & P1..P4 labels
    scalar_keys = (
        "total_tickets",
        "total_incidents",
        "p1_tickets",
        "p1_incidents",
        "sla_breaches",
        "sensor_readings",
        "sensor_anomalies",
    )
    for k in scalar_keys:
        if k in metrics:
            allowed.add(str(metrics[k]))

    for d_key in ("by_category", "by_ward", "by_language"):
        for v in metrics.get(d_key, {}).values():
            allowed.add(str(v))

    for _, cnt in metrics.get("top_wards", []):
        allowed.add(str(cnt))

    for a in metrics.get("anomaly_samples", []):
        allowed.add(str(a.get("value", "")))
        val_str = str(a.get("value", ""))
        if "." in val_str:
            allowed.add(val_str.split(".")[0])
            allowed.add(val_str.split(".")[1])
        for num in re.findall(r"\b\d+(?:\.\d+)?\b", str(a.get("reason", ""))):
            allowed.add(num)

    return allowed


def fact_check_briefing(
    markdown_text: str,
    metrics: dict[str, Any],
    allowed_tokens: set[str] | None = None,
) -> tuple[bool, list[str]]:
    """Verify every standalone number in the briefing against SQL-backed metrics."""
    allowed = extract_authorized_numbers(metrics)
    if allowed_tokens:
        allowed |= allowed_tokens

    # Strip ward IDs (W01..W12), policy IDs (POL-...), dates (2026-12-14), and P1-P4
    scrubbed = re.sub(r"\bW\d{2}\b", "", markdown_text)
    scrubbed = re.sub(r"\bPOL-[A-Z]+-(?:[A-Z]+-)?\d+\b", "", scrubbed)
    scrubbed = re.sub(r"\bHIST-\d{4}-\d+\b", "", scrubbed)
    scrubbed = re.sub(r"\b\d{4}-\d{2}-\d{2}\b", "", scrubbed)
    scrubbed = re.sub(r"\bP[1-4]\b", "", scrubbed)
    scrubbed = re.sub(r"\bSection\s+\d+(?:\.\d+)?\b", "", scrubbed, flags=re.IGNORECASE)

    found_numbers = re.findall(r"\b\d+(?:\.\d+)?\b", scrubbed)
    unverified = [n for n in found_numbers if n not in allowed]
    return (len(unverified) == 0), unverified


def draft_briefing_markdown(
    briefing_date: str,
    metrics: dict[str, Any],
    policies: list[dict[str, Any]],
    past_incidents: list[dict[str, Any]],
) -> str:
    """Draft a grounded English daily operations briefing from SQL metrics."""
    lines = [
        f"# CityOps Daily Operations Briefing ({briefing_date})",
        "",
        "## 1. 24-Hour Incident & Ticket Summary",
        f"- **Total Tickets (24h)**: {metrics['total_tickets']}",
        f"- **Total Incidents (24h)**: {metrics['total_incidents']}",
        f"- **P1 Tickets**: {metrics['p1_tickets']} | **P1 Incidents**: {metrics['p1_incidents']}",
        f"- **SLA Breaches**: {metrics['sla_breaches']}",
        "",
        "## 2. Breakdown by Theme & Top Wards",
    ]
    for cat, cnt in sorted(metrics.get("by_category", {}).items()):
        lines.append(f"- `{cat}`: {cnt}")

    if metrics.get("top_wards"):
        lines.append("")
        lines.append("**Top Wards by Volume**:")
        for ward_id, cnt in metrics["top_wards"]:
            lines.append(f"- {ward_id}: {cnt} tickets")

    lines.extend(
        [
            "",
            "## 3. Sensor Anomalies",
            f"- **Readings Analyzed**: {metrics['sensor_readings']} | **Anomalies Detected**: {metrics['sensor_anomalies']}",
        ]
    )
    for a in metrics.get("anomaly_samples", []):
        lines.append(
            f"- `{a['sensor_id']}` ({a['ward_id']}): {a['value']} {a['unit']} ({a['reason']})"
        )

    lines.extend(["", "## 4. Referenced Policies & Historical Precedents"])
    for p in policies[:3]:
        lines.append(f"- **{p['policy_id']}** ({p['department']}): {p['title']}")
    for h in past_incidents[:2]:
        lines.append(f"- **{h['incident_ref']}** ({h['ward_id']}): {h['title']} — {h['resolution_summary']}")

    return "\n".join(lines) + "\n"


def publish_briefing_files(
    briefing_date: str, markdown_text: str, output_dir: Path
) -> tuple[Path, Path]:
    """Render briefing to HTML and PDF files."""
    output_dir.mkdir(parents=True, exist_ok=True)
    html_path = output_dir / f"briefing_{briefing_date}.html"
    pdf_path = output_dir / f"briefing_{briefing_date}.pdf"

    escaped = html.escape(markdown_text)
    html_body = (
        "<!DOCTYPE html><html><head><meta charset='utf-8'>"
        f"<title>CityOps Briefing {briefing_date}</title>"
        "<style>body{font-family:sans-serif;max-width:800px;margin:2rem auto;line-height:1.5;}"
        "pre{white-space:pre-wrap;font-family:inherit;}</style></head>"
        f"<body><pre>{escaped}</pre></body></html>"
    )
    html_path.write_text(html_body, encoding="utf-8")

    c = canvas.Canvas(str(pdf_path), pagesize=A4)
    y = 800
    for line in markdown_text.splitlines():
        if y < 50:
            c.showPage()
            y = 800
        c.drawString(40, y, line[:95])
        y -= 15
    c.save()
    return html_path, pdf_path


def run_briefing_graph(
    session: Session,
    retriever: HybridPolicyRetriever,
    output_dir: Path = Path("data/briefings"),
    briefing_date: str | None = None,
    past_incidents_path: Path = Path("data/policies/past_incidents.json"),
    draft_override: str | None = None,
) -> dict[str, Any]:
    """Execute the daily briefing graph with SQL fact-checking and HTML/PDF export."""
    b_date = briefing_date or datetime.now(UTC).astimezone(IST).strftime("%Y-%m-%d")
    metrics = gather_24h_sql_metrics(session)

    top_cats = " ".join(metrics.get("by_category", {}).keys()) or "water roads emergency"
    policies = retriever.retrieve(query_original=top_cats, top_k=3)
    past_incidents = (
        json.loads(past_incidents_path.read_text(encoding="utf-8"))
        if past_incidents_path.exists()
        else []
    )

    allowed_extra = set()
    for p in policies:
        allowed_extra.update(re.findall(r"\b\d+(?:\.\d+)?\b", p.get("title", "")))
    for h in past_incidents:
        allowed_extra.update(
            re.findall(r"\b\d+(?:\.\d+)?\b", h.get("resolution_summary", ""))
        )

    draft = draft_override or draft_briefing_markdown(
        b_date, metrics, policies, past_incidents
    )
    passed, unverified = fact_check_briefing(draft, metrics, allowed_tokens=allowed_extra)
    regenerated = False

    if not passed:
        # Regenerate strictly from SQL metrics snapshot
        regenerated = True
        draft = draft_briefing_markdown(b_date, metrics, policies, past_incidents)
        passed, unverified = fact_check_briefing(
            draft, metrics, allowed_tokens=allowed_extra
        )

    html_path, pdf_path = publish_briefing_files(b_date, draft, output_dir)

    existing = session.query(Briefing).filter(Briefing.briefing_date == b_date).first()
    if existing:
        existing.summary_markdown = draft
        existing.html_path = str(html_path)
        existing.pdf_path = str(pdf_path)
        existing.fact_check_passed = passed
        existing.metrics_snapshot = metrics
    else:
        session.add(
            Briefing(
                briefing_date=b_date,
                summary_markdown=draft,
                html_path=str(html_path),
                pdf_path=str(pdf_path),
                fact_check_passed=passed,
                metrics_snapshot=metrics,
            )
        )
    session.commit()

    return {
        "briefing_date": b_date,
        "fact_check_passed": passed,
        "unverified_numbers": unverified,
        "regenerated": regenerated,
        "html_path": str(html_path),
        "pdf_path": str(pdf_path),
        "metrics_snapshot": metrics,
        "summary_markdown": draft,
    }
