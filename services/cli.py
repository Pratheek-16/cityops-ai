"""CityOps AI operational CLI for user provisioning and maintenance."""

import argparse
import getpass
import sys
from datetime import UTC, datetime
from typing import Any

from services.api.auth import MIN_PASSWORD_LENGTH, ROLES, hash_password
from services.common.config import get_settings
from services.common.database import get_session_factory
from services.common.models import Ticket, User


def reindex_complaints(
    *,
    database_url: str | None = None,
    vector_store: Any | None = None,
    embedder: Any | None = None,
    since: str | None = None,
    batch_size: int = 64,
) -> int:
    """Backfill/rebuild complaint vectors in Qdrant with reported_at_epoch (R3 1.4)."""
    from services.common.embeddings import MultilingualEmbedder
    from services.common.vector_store import QdrantVectorStore
    from services.workflow.nodes.dedupe import COLLECTION_COMPLAINTS

    db_url = database_url or get_settings().database_url
    emb = embedder or MultilingualEmbedder()
    vs = vector_store or QdrantVectorStore(vector_size=emb.dim)

    since_dt: datetime | None = None
    if since:
        since_dt = datetime.fromisoformat(since)
        if since_dt.tzinfo is not None:
            since_dt = since_dt.astimezone(UTC).replace(tzinfo=None)

    count = 0
    with get_session_factory(db_url)() as db:
        q = db.query(Ticket).order_by(Ticket.reported_at.asc())
        if since_dt is not None:
            q = q.filter(Ticket.reported_at >= since_dt)

        offset = 0
        while True:
            batch = q.offset(offset).limit(batch_size).all()
            if not batch:
                break
            for t in batch:
                if not t.incident_id:
                    continue
                rep = t.reported_at
                rep_utc = (
                    rep.astimezone(UTC) if rep.tzinfo is not None else rep.replace(tzinfo=UTC)
                )
                text = t.masked_text or t.original_text
                en_text = t.english_translation or ""
                vec = emb.embed(text, secondary_en=en_text)
                vs.upsert(
                    COLLECTION_COMPLAINTS,
                    point_id=t.ticket_id,
                    vector=vec,
                    payload={
                        "ticket_id": t.ticket_id,
                        "incident_id": t.incident_id,
                        "category": t.category or "unknown",
                        "language": t.detected_language or "unknown",
                        "latitude": t.latitude,
                        "longitude": t.longitude,
                        "reported_at": rep.isoformat(),
                        "reported_at_epoch": float(rep_utc.timestamp()),
                    },
                )
                count += 1
            offset += batch_size
    return count


def create_user(
    *,
    email: str,
    role: str,
    password: str,
    department: str | None = None,
    database_url: str | None = None,
) -> User:
    """Create a staff user with an Argon2id password hash, refusing duplicates."""
    normalized_email = email.strip().lower()
    if not normalized_email or "@" not in normalized_email:
        raise ValueError(f"Invalid email address: {email!r}")
    if role not in ROLES:
        raise ValueError(f"Invalid role {role!r}; must be one of {ROLES}.")
    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError(f"Password must be at least {MIN_PASSWORD_LENGTH} characters long.")
    if role == "Department Officer" and not department:
        raise ValueError("Department Officer requires --department.")

    db_url = database_url or get_settings().database_url
    session_factory = get_session_factory(db_url)
    with session_factory() as db:
        existing = db.get(User, normalized_email)
        if existing is not None:
            raise ValueError(f"User already exists: {normalized_email}")
        user = User(
            email=normalized_email,
            role=role,
            department=department,
            password_hash=hash_password(password),
            is_active=True,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        return user


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="services.cli", description="CityOps AI admin CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    cu = sub.add_parser("create-user", help="Create a staff user in the database")
    cu.add_argument("--email", required=True, help="Staff email address")
    cu.add_argument("--role", required=True, choices=list(ROLES), help="RBAC role")
    cu.add_argument("--department", default=None, help="Department (for Department Officer)")
    cu.add_argument(
        "--password-stdin",
        action="store_true",
        help="Read password from stdin instead of prompting interactively",
    )

    rc = sub.add_parser(
        "reindex-complaints",
        help="Backfill complaint vectors with numeric reported_at_epoch",
    )
    rc.add_argument("--since", default=None, help="ISO date/timestamp filter (optional)")
    rc.add_argument("--batch", type=int, default=64, help="Batch size (default 64)")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    if args.command == "reindex-complaints":
        count = reindex_complaints(since=args.since, batch_size=args.batch)
        print(f"Reindexed {count} complaint vectors.")
        return 0
    if args.command == "create-user":
        if args.password_stdin:
            password = sys.stdin.readline().rstrip("\r\n")
        else:
            password = getpass.getpass("Password (min 12 chars): ")
            confirm = getpass.getpass("Confirm password: ")
            if password != confirm:
                print("Error: passwords do not match.", file=sys.stderr)
                return 1
        try:
            user = create_user(
                email=args.email,
                role=args.role,
                password=password,
                department=args.department,
            )
        except ValueError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1
        print(f"Created user: {user.email} (role={user.role})")
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
