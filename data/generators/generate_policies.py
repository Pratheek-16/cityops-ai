"""Generate sample municipal policy documents (en, te, hi) and past-incident reports."""

import json
from pathlib import Path
from typing import Any


POLICIES: list[dict[str, Any]] = [
    {
        "policy_id": "POL-WAT-01",
        "title": "Municipal Water & Drainage Operations Charter",
        "department": "water_sanitation",
        "section": "Section 3.2 - Waterlogging & Burst Mains",
        "effective_date": "2025-01-01",
        "version": "2.1",
        "language": "en",
        "content": (
            "The Water & Sanitation Department is responsible for potable water supply, "
            "pipeline leaks, burst mains, sewage overflow, and stormwater drainage blockages. "
            "SLA: P1 (burst main or contamination near hospital/school) 2 hours; "
            "P2 (major waterlogging blocking arterial road) 6 hours; P3 24 hours."
        ),
    },
    {
        "policy_id": "POL-GAS-01",
        "title": "Emergency Gas Leak & Fire Hazard SOP",
        "department": "fire_emergency",
        "section": "Section 1.1 - Immediate Gas Leak Response",
        "effective_date": "2025-02-01",
        "version": "3.0",
        "language": "en",
        "content": (
            "Any report of gas odor, LPG/PNG pipeline rupture, or smoke/fire hazard "
            "must be routed immediately to Fire & Emergency Services as P1 (SLA: 15 minutes). "
            "Human operator confirmation is mandatory before dispatching evacuation alerts."
        ),
    },
    {
        "policy_id": "POL-RDS-01",
        "title": "Roads, Bridges & Traffic Signals Maintenance Policy",
        "department": "roads_transport",
        "section": "Section 4.1 - Potholes, Cave-ins & Signal Outages",
        "effective_date": "2024-11-15",
        "version": "1.4",
        "language": "en",
        "content": (
            "Roads & Transport Department handles potholes, road cave-ins, fallen trees "
            "blocking carriageways, and malfunctioning traffic signals. "
            "Signal outage at major junctions is P2 (SLA: 4 hours). Minor potholes are P3/P4."
        ),
    },
    {
        "policy_id": "POL-PWR-01",
        "title": "Streetlight & Municipal Electrical Safety Charter",
        "department": "electrical_power",
        "section": "Section 2.3 - Downed Wires & Dark Corridors",
        "effective_date": "2025-01-10",
        "version": "1.2",
        "language": "en",
        "content": (
            "Electrical & Power Department handles downed live wires (P1, SLA: 30 minutes), "
            "sparking transformers (P1), and non-functional streetlights (P3/P4, SLA: 48 hours)."
        ),
    },
    {
        "policy_id": "POL-SWM-01",
        "title": "Solid Waste & Public Sanitation SOP",
        "department": "solid_waste",
        "section": "Section 5.0 - Garbage Collection & Biomedical Waste",
        "effective_date": "2024-10-01",
        "version": "1.1",
        "language": "en",
        "content": (
            "Solid Waste Management handles uncollected garbage, overflowing bins, "
            "illegal dumping, and dead animal removal. Biomedical waste near hospitals "
            "is escalated to P2 (SLA: 4 hours)."
        ),
    },
    {
        "policy_id": "POL-WAT-TE-01",
        "title": "మునిసిపల్ నీటి సరఫరా మరియు డ్రైనేజీ విధానం",
        "department": "water_sanitation",
        "section": "విభాగం 3.2 - నీటి లీకేజీ మరియు డ్రైనేజీ",
        "effective_date": "2025-01-01",
        "version": "2.1",
        "language": "te",
        "content": (
            "తాగునీటి పైపులైన్ లీకేజీ, డ్రైనేజీ పొంగిపొర్లడం మరియు రోడ్లపై నీరు నిలిచిపోవడం "
            "వంటి ఫిర్యాదులను నీటి మరియు పారిశుద్ధ్య శాఖ (Water & Sanitation) నిర్వహిస్తుంది. "
            "ఆసుపత్రులు లేదా పాఠశాలల వద్ద నీటి పైపు పగిలితే P1 (2 గంటల SLA) గా పరిగణించాలి."
        ),
    },
    {
        "policy_id": "POL-RDS-HI-01",
        "title": "सड़क एवं यातायात सिग्नल रखरखाव नीति",
        "department": "roads_transport",
        "section": "धारा 4.1 - गड्ढे और ट्रैफिक सिग्नल खराबी",
        "effective_date": "2024-11-15",
        "version": "1.4",
        "language": "hi",
        "content": (
            "सड़क पर गड्ढे, सड़क धंसना और खराब ट्रैफिक सिग्नल की शिकायतें "
            "सड़क एवं परिवहन विभाग (Roads & Transport) द्वारा निपटाई जाती हैं। "
            "मुख्य चौराहे पर सिग्नल खराब होना P2 (4 घंटे SLA) है।"
        ),
    },
]

PAST_INCIDENTS: list[dict[str, Any]] = [
    {
        "incident_ref": "HIST-2025-081",
        "title": "Monsoon waterlogging near King George Hospital",
        "department": "water_sanitation",
        "ward_id": "W01",
        "resolution_summary": "Deployed 2 suction pumps and cleared storm drain within 95 minutes.",
        "language": "en",
    },
    {
        "incident_ref": "HIST-2025-114",
        "title": "Main junction traffic signal failure at Jagadamba Junction",
        "department": "roads_transport",
        "ward_id": "W07",
        "resolution_summary": "Replaced controller relay; traffic police stationed during 2h repair.",
        "language": "en",
    },
]


def generate_policies(output_dir: Path) -> dict[str, Any]:
    """Write policy charters and past incidents to disk."""
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "policies.json").write_text(
        json.dumps(POLICIES, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (output_dir / "past_incidents.json").write_text(
        json.dumps(PAST_INCIDENTS, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return {"policies": POLICIES, "past_incidents": PAST_INCIDENTS}


if __name__ == "__main__":
    generate_policies(Path("data/policies"))
    print(f"Generated {len(POLICIES)} policies and {len(PAST_INCIDENTS)} past incidents.")
