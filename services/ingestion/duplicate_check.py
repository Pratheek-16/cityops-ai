"""Persistent high-confidence duplicate detection across complaint channels."""

import math
import re
from datetime import datetime, timedelta
from difflib import SequenceMatcher

from sqlalchemy.orm import Session

from services.common.models import Ticket
from services.workflow.nodes.geo_enrich import haversine_meters

DUPLICATE_WINDOW = timedelta(hours=48)
DUPLICATE_RADIUS_METERS = 500.0
TEXT_SIMILARITY_THRESHOLD = 0.90


def _normalized_text(text: str) -> str:
    return " ".join(re.findall(r"\w+", text.lower()))


def find_duplicate_ticket(
    session: Session,
    *,
    external_id: str | None,
    ingestion_id: str | None = None,
    source: str,
    text: str,
    latitude: float,
    longitude: float,
    reported_at: datetime,
) -> tuple[Ticket, float, float] | None:
    """Find a same-ID or very similar nearby report from a different channel."""
    if ingestion_id:
        same_ingestion = (
            session.query(Ticket)
            .filter(Ticket.ingestion_id == ingestion_id)
            .first()
        )
        if same_ingestion is not None:
            return (
                same_ingestion,
                1.0,
                haversine_meters(latitude, longitude, same_ingestion.latitude, same_ingestion.longitude),
            )

    if external_id:
        same_id = (
            session.query(Ticket)
            .filter(Ticket.external_id == external_id, Ticket.source == source)
            .first()
        )
        if same_id is not None:
            return (
                same_id,
                1.0,
                haversine_meters(latitude, longitude, same_id.latitude, same_id.longitude),
            )

    normalized = _normalized_text(text)
    if not normalized:
        return None

    start = reported_at - DUPLICATE_WINDOW
    end = reported_at + DUPLICATE_WINDOW
    latitude_delta = DUPLICATE_RADIUS_METERS / 111_000
    longitude_delta = min(
        180.0,
        DUPLICATE_RADIUS_METERS
        / (111_000 * max(abs(math.cos(math.radians(latitude))), 0.01)),
    )
    candidates = (
        session.query(Ticket)
        .filter(
            Ticket.source != source,
            Ticket.reported_at >= start,
            Ticket.reported_at <= end,
            Ticket.latitude.between(latitude - latitude_delta, latitude + latitude_delta),
            Ticket.longitude.between(longitude - longitude_delta, longitude + longitude_delta),
        )
        .all()
    )
    best: tuple[Ticket, float, float] | None = None
    for candidate in candidates:
        distance = haversine_meters(latitude, longitude, candidate.latitude, candidate.longitude)
        if distance > DUPLICATE_RADIUS_METERS:
            continue
        candidate_text = _normalized_text(candidate.english_translation or candidate.original_text)
        if not candidate_text:
            continue
        similarity = SequenceMatcher(None, normalized, candidate_text).ratio()
        if similarity < TEXT_SIMILARITY_THRESHOLD:
            continue
        if best is None or similarity > best[1]:
            best = (candidate, similarity, distance)
            if similarity == 1.0:
                break
    return best


def log_duplicate_receipt(
    session: Session,
    *,
    original: Ticket,
    external_id: str | None,
    source: str,
    reported_at: datetime,
    similarity: float,
    distance_m: float,
) -> None:
    """Record the ignored cross-channel receipt against its original ticket."""
    audit = list(original.audit_log or [])
    audit.append(
        {
            "node": "cross_channel_dedupe",
            "action": "duplicate_ignored",
            "source": source,
            "external_id": external_id,
            "reported_at": reported_at.isoformat(),
            "similarity": round(similarity, 4),
            "distance_m": round(distance_m, 1),
        }
    )
    original.audit_log = audit
    session.flush()
