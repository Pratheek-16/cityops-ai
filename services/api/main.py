"""FastAPI application for CityOps AI with WebSocket live feed, RBAC, and OpenAPI docs."""

import asyncio
import hashlib
import hmac
import json
import logging
import re
import uuid
from contextlib import suppress
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from apscheduler.schedulers.background import BackgroundScheduler
from fastapi import (
    Depends,
    FastAPI,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from prometheus_client import CONTENT_TYPE_LATEST, Counter, generate_latest
from pydantic import BaseModel
from sqlalchemy import func, text
from sqlalchemy.orm import Session

from services.api.auth import (
    MIN_PASSWORD_LENGTH,
    ROLES,
    LoginRequest,
    TokenResponse,
    create_access_token,
    get_current_user,
    hash_password,
    require_roles,
    validate_demo_users_for_env,
    validate_jwt_secret_for_env,
    verify_password,
)
from services.api.citizen_auth import (
    create_citizen_token,
    generate_recovery_codes,
    generate_tracking_code,
    get_current_citizen_claims,
)
from services.api.security import (
    SlidingWindowRateLimiter,
    SpamDetector,
    resolve_client_ip,
)
from services.briefing.graph import run_briefing_graph
from services.common.config import get_settings
from services.common.database import get_session_factory
from services.common.embeddings import MultilingualEmbedder
from services.common.events import EventPublisher
from services.common.models import (
    AuditEvent,
    Briefing,
    Citizen,
    CitizenComplaint,
    CitizenNotification,
    CitizenRecoveryCode,
    Incident,
    IncidentEvent,
    PolicyDocument,
    SensitivePlace,
    SensorEvent,
    Ticket,
    User,
    Ward,
    WorkOrder,
)
from services.common.redis_services import RedisLock, RedisRateLimiter
from services.common.schemas import ComplaintCreate
from services.common.vector_store import QdrantVectorStore, VectorStore
from services.ingestion.duplicate_check import (
    find_duplicate_ticket,
    log_duplicate_receipt,
)
from services.ingestion.file_import import (
    MAX_IMPORT_ROWS,
    MAX_UPLOAD_BYTES,
    infer_mapping,
    parse_upload,
)
from services.ingestion.kafka_client import (
    ComplaintIngestor,
    DeliveryError,
    KafkaEventPublisher,
)
from services.normalizer.pipeline import NormalizerPipeline
from services.workflow.checkpointing import create_postgres_checkpointer
from services.workflow.graph import CityOpsWorkflowGraph
from services.workflow.lifecycle import IllegalTransitionError, validate_transition
from services.workflow.nodes.retrieve_policy import HybridPolicyRetriever

logger = logging.getLogger(__name__)
COMPLAINTS_COUNTER = Counter("cityops_complaints_total", "Total complaints ingested")
REVIEWS_COUNTER = Counter("cityops_reviews_total", "Total human review decisions")


class ConnectionManager:
    """Fan out WebSocket events across API replicas through Redis Pub/Sub."""

    def __init__(self, redis_client: Any | None = None) -> None:
        self.active: list[WebSocket] = []
        self.redis = redis_client
        self._pubsub: Any | None = None
        self._listener: asyncio.Task[None] | None = None
        self.channel = "cityops:live-events"

    async def start(self) -> None:
        if self.redis is None:
            return
        await self.redis.ping()
        self._pubsub = self.redis.pubsub()
        await self._pubsub.subscribe(self.channel)
        self._listener = asyncio.create_task(self._listen())

    async def close(self) -> None:
        if self._listener:
            self._listener.cancel()
            with suppress(asyncio.CancelledError):
                await self._listener
        if self._pubsub:
            await self._pubsub.aclose()

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        self.active.append(ws)

    def disconnect(self, ws: WebSocket) -> None:
        if ws in self.active:
            self.active.remove(ws)

    async def broadcast(self, message: dict[str, Any]) -> None:
        if self.redis is not None:
            await self.redis.publish(self.channel, json.dumps(message, ensure_ascii=False))
            return
        await self._broadcast_local(message)

    async def _listen(self) -> None:
        if self._pubsub is None:
            raise RuntimeError("Redis Pub/Sub listener was not initialized.")
        async for message in self._pubsub.listen():
            if message.get("type") == "message":
                await self._broadcast_local(json.loads(message["data"]))

    async def _broadcast_local(self, message: dict[str, Any]) -> None:
        for ws in list(self.active):
            try:
                await ws.send_json(message)
            except (WebSocketDisconnect, RuntimeError, OSError):
                logger.warning("Removing disconnected WebSocket client.")
                self.disconnect(ws)


ALLOWED_DEPARTMENTS = {
    "water_sanitation",
    "roads_transport",
    "fire_emergency",
    "electrical_power",
    "solid_waste",
    "escalated",
}
ALLOWED_PRIORITIES = {"P1", "P2", "P3", "P4"}
ALLOWED_REVIEW_DECISIONS = {"approved", "edited", "rejected", "merge", "keep_separate"}
SLA_HOURS_BY_PRIORITY: dict[str, int] = {
    "P1": 2,
    "P2": 4,
    "P3": 24,
    "P4": 48,
}


def _csv_safe(value: Any) -> str:
    """Neutralize spreadsheet formula injection in CSV exports (R3 5.2)."""
    text = "" if value is None else str(value)
    if text and text[0] in ("=", "+", "-", "@"):
        return f"'{text}"
    return text


def compute_sla_due_at(priority: str, base_time: datetime | None = None) -> datetime:
    """Compute SLA deadline from priority tier (B20) instead of a hardcoded 4h."""
    ref = base_time or datetime.now(UTC).replace(tzinfo=None)
    hours = SLA_HOURS_BY_PRIORITY.get(priority, 24)
    return ref + timedelta(hours=hours)


class ReviewDecisionRequest(BaseModel):
    decision: str  # approved | edited | rejected
    department_override: str | None = None
    priority_override: str | None = None


class PolicyCreateRequest(BaseModel):
    policy_id: str
    title: str
    department: str
    section: str
    effective_date: str
    version: str = "1.0"
    language: str = "en"
    content: str


class ComplaintImportMapping(BaseModel):
    text: str
    latitude: str
    longitude: str
    channel: str | None = None
    external_id: str | None = None
    reported_at: str | None = None
    language_hint: str | None = None


def _normalize_channel(value: str | None) -> str:
    key = re.sub(r"[^a-z0-9]+", "_", (value or "").strip().lower()).strip("_")
    aliases = {
        "online": "web",
        "online_form": "web",
        "web_form": "web",
        "web_portal": "web",
        "web_online_form": "web",
        "online_review": "online_review",
        "online_reviews": "online_review",
        "online_review_site": "online_review",
        "review": "online_review",
        "phone_call": "phone",
        "phone_call_complaints": "phone",
        "call": "phone",
        "whatsapp_message": "whatsapp",
        "offline": "offline_register",
        "offline_register": "offline_register",
        "offline_register_complaints": "offline_register",
        "offline_register_complaint": "offline_register",
        "other": "other",
        "social_media": "social",
        "311": "311",
    }
    channel = aliases.get(key, key or "other")
    if channel not in {
        "web",
        "online_review",
        "phone",
        "whatsapp",
        "offline_register",
        "other",
        "social",
        "311",
    }:
        raise HTTPException(
            status_code=422,
            detail=f"Unsupported complaint channel '{value}'. Choose web, online_review, "
            "phone, whatsapp, offline_register, or other.",
        )
    return channel


def _json_cell(value: Any) -> Any:
    return value.isoformat() if hasattr(value, "isoformat") else value


def _naive_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value
    return value.astimezone(UTC).replace(tzinfo=None)


def create_app(
    database_url: str | None = None,
    *,
    vector_store: VectorStore | None = None,
    embedder: MultilingualEmbedder | None = None,
    broker: EventPublisher | None = None,
    checkpointer: Any | None = None,
    normalizer: NormalizerPipeline | None = None,
    redis_async_client: Any | None = None,
    rate_limiter: Any | None = None,
    distributed_lock: Any | None = None,
    test_mode: bool = False,
    briefing_output_dir: Path = Path("data/briefings"),
) -> FastAPI:
    """Create the API with production adapters or explicitly injected test adapters."""
    settings = get_settings()
    validate_jwt_secret_for_env()
    validate_demo_users_for_env()
    db_url = database_url or settings.database_url
    app = FastAPI(
        title="CityOps AI API",
        version="0.1.0",
        description="Smart-city multilingual complaint triage, RAG routing, and live operations API.",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    spam_detector = SpamDetector(max_identical=5, window_seconds=60)
    login_limiter = SlidingWindowRateLimiter(
        max_requests=settings.login_rate_limit_per_minute,
        window_seconds=60,
    )

    session_factory = get_session_factory(db_url)

    checkpointer_pool = None
    if checkpointer is None:
        checkpointer, checkpointer_pool = create_postgres_checkpointer(db_url)
    if embedder is None:
        embedder = MultilingualEmbedder()
    if vector_store is None:
        vector_store = QdrantVectorStore(vector_size=embedder.dim)
    if broker is None:
        broker = KafkaEventPublisher()
    complaint_ingestor = ComplaintIngestor(publisher=broker)
    if normalizer is None:
        normalizer = NormalizerPipeline()
    if redis_async_client is None:
        from redis.asyncio import Redis

        redis_async_client = Redis.from_url(settings.redis_url, decode_responses=True)
    if rate_limiter is None:
        rate_limiter = RedisRateLimiter()
    if distributed_lock is None:
        distributed_lock = RedisLock()
    ws_manager = ConnectionManager(redis_client=redis_async_client)

    with session_factory() as s:
        policy_rows = s.query(PolicyDocument).all()
        if settings.app_env.lower() == "production":
            active_admins = (
                s.query(User)
                .filter(User.role == "Admin", User.is_active.is_(True))
                .count()
            )
            if active_admins == 0:
                logger.error(
                    "No active Admin user exists in the database. "
                    "Run `python -m services.cli create-user --email ... --role Admin`."
                )
        policies = [
            {
                "policy_id": p.policy_id,
                "title": p.title,
                "department": p.department,
                "section": p.section,
                "effective_date": p.effective_date,
                "version": p.version,
                "language": p.language,
                "content": p.content,
            }
            for p in policy_rows
        ]

    retriever = HybridPolicyRetriever(vector_store=vector_store, embedder=embedder)
    retriever.index_policies(policies)
    workflow = CityOpsWorkflowGraph(
        retriever=retriever,
        vector_store=vector_store,
        embedder=embedder,
        broker=broker,
        checkpointer=checkpointer,
        session_factory=session_factory,
    )
    scheduler = BackgroundScheduler(timezone=ZoneInfo("Asia/Kolkata"))

    def generate_scheduled_briefing() -> None:
        with session_factory() as db:
            run_briefing_graph(
                db,
                retriever=retriever,
                output_dir=briefing_output_dir,
            )

    if not test_mode:
        scheduler.add_job(
            generate_scheduled_briefing,
            "cron",
            hour=6,
            minute=0,
            id="daily-cityops-briefing",
            replace_existing=True,
        )

    async def on_startup() -> None:
        await ws_manager.start()
        if not test_mode:
            scheduler.start()

    async def on_shutdown() -> None:
        if scheduler.running:
            scheduler.shutdown(wait=False)
        await ws_manager.close()
        if redis_async_client is not None:
            await redis_async_client.aclose()
        close_publisher = getattr(broker, "close", None)
        if close_publisher is not None:
            close_publisher()
        if checkpointer_pool is not None:
            checkpointer_pool.close()

    app.router.add_event_handler("startup", on_startup)
    app.router.add_event_handler("shutdown", on_shutdown)
    app.state.workflow = workflow
    app.state.retriever = retriever
    app.state.connection_manager = ws_manager
    app.state.complaint_ingestor = complaint_ingestor

    def get_db():
        with session_factory() as db:
            yield db

    async def process_complaint(
        payload: ComplaintCreate,
        db: Session,
        *,
        commit: bool = True,
        broadcast: bool = True,
    ) -> dict[str, Any]:
        COMPLAINTS_COUNTER.inc()
        channel = _normalize_channel(payload.source)
        normalized_payload = payload.model_copy(update={"source": channel})
        norm = normalizer.normalize(normalized_payload)
        norm = norm.model_copy(update={"reported_at": _naive_utc(norm.reported_at)})
        text_key = re.sub(r"\W+", " ", norm.english_translation.lower()).strip()
        lock_digest = hashlib.sha256(
            f"{round(norm.latitude, 3)}:{round(norm.longitude, 3)}:{text_key}".encode()
        ).hexdigest()
        with distributed_lock.hold(f"cityops:dedupe:{lock_digest}"):
            duplicate = find_duplicate_ticket(
                db,
                external_id=norm.external_id,
                ingestion_id=norm.ingestion_id,
                source=channel,
                text=norm.english_translation,
                latitude=norm.latitude,
                longitude=norm.longitude,
                reported_at=norm.reported_at,
            )
            if duplicate is not None:
                original, similarity, distance = duplicate
                log_duplicate_receipt(
                    db,
                    original=original,
                    external_id=norm.external_id,
                    source=channel,
                    reported_at=norm.reported_at,
                    similarity=similarity,
                    distance_m=distance,
                )
                _link_citizen_complaint(
                    db,
                    ingestion_id=norm.ingestion_id,
                    ticket_id=original.ticket_id,
                    incident_id=original.incident_id,
                    department=original.department,
                )
                result = {
                    "type": "duplicate_ignored",
                    "status": "duplicate_ignored",
                    "ticket_id": original.ticket_id,
                    "incident_id": original.incident_id,
                    "channel": channel,
                    "original_channel": original.source,
                }
                if commit:
                    db.commit()
                if broadcast:
                    await ws_manager.broadcast(result)
                return result

            state = workflow.run(
                {
                    "ticket_id": str(norm.ticket_id),
                    "source": channel,
                    "original_text": norm.original_text,
                    "masked_text": norm.masked_text,
                    "detected_language": norm.detected_language.value,
                    "english_translation": norm.english_translation,
                    "latitude": norm.latitude,
                    "longitude": norm.longitude,
                    "ward_id": norm.ward_id,
                    "reported_at": norm.reported_at.isoformat(),
                }
            )

            inc_id = state.get("incident_id") or str(uuid.uuid4())
            # R6: Lock incident row on Postgres so concurrent duplicates never lose increments
            inc = (
                db.query(Incident)
                .filter(Incident.incident_id == inc_id)
                .with_for_update()
                .first()
            )
            if inc is None:
                inc = Incident(
                    incident_id=inc_id,
                    title=norm.english_translation[:180],
                    category=state.get("category", "roads_transport"),
                    department=state.get("department"),
                    priority=state.get("priority", "P3"),
                    status=state.get("status", "open"),
                    report_count=1,
                    ward_id=norm.ward_id,
                    latitude=norm.latitude,
                    longitude=norm.longitude,
                    geom=f"POINT({norm.longitude} {norm.latitude})",
                    priority_reasons=state.get("priority_reasons", []),
                    cited_policy=state.get("cited_policy"),
                    sla_due_at=compute_sla_due_at(state.get("priority", "P3"), norm.reported_at),
                )
                db.add(inc)
            else:
                inc.report_count += 1
                priority_rank = {"P1": 4, "P2": 3, "P3": 2, "P4": 1}
                new_priority = state.get("priority", inc.priority)
                if priority_rank.get(new_priority, 0) > priority_rank.get(inc.priority, 0):
                    inc.priority = new_priority
                    inc.sla_due_at = compute_sla_due_at(new_priority, norm.reported_at)
                existing_reasons = list(inc.priority_reasons or [])
                for reason in state.get("priority_reasons", []) or []:
                    if reason not in existing_reasons:
                        existing_reasons.append(reason)
                inc.priority_reasons = existing_reasons

            ticket = Ticket(
                ticket_id=str(norm.ticket_id),
                external_id=norm.external_id,
                ingestion_id=norm.ingestion_id,
                incident_id=inc_id,
                source=channel,
                original_text=norm.original_text,
                masked_text=norm.masked_text,
                detected_language=norm.detected_language.value,
                english_translation=norm.english_translation,
                translation_is_machine=norm.translation_is_machine,
                category=state.get("category"),
                category_confidence=state.get("category_confidence"),
                department=state.get("department"),
                priority=state.get("priority", "P3"),
                status=state.get("status", "open"),
                ward_id=norm.ward_id,
                latitude=norm.latitude,
                longitude=norm.longitude,
                geom=f"POINT({norm.longitude} {norm.latitude})",
                is_synthetic=norm.is_synthetic,
                needs_human=bool(state.get("interrupted", False)),
                pending_merge_of=state.get("pending_merge_of"),
                audit_log=state.get("audit_log", []),
                reported_at=norm.reported_at,
            )
            db.add(ticket)
            db.flush()
            _link_citizen_complaint(
                db,
                ingestion_id=norm.ingestion_id,
                ticket_id=ticket.ticket_id,
                incident_id=inc_id,
                department=ticket.department,
            )

            event = {
                "type": "complaint_processed",
                "status": state.get("status", "open"),
                "ticket_id": ticket.ticket_id,
                "incident_id": inc_id,
                "priority": ticket.priority,
                "department": ticket.department,
                "channel": channel,
                "interrupted": bool(state.get("interrupted", False)),
            }
            if commit:
                db.commit()
            if broadcast:
                await ws_manager.broadcast(event)
            return event

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/ready")
    async def readiness() -> dict[str, str]:
        try:
            with session_factory() as db:
                db.execute(text("SELECT 1"))
                ward_count = db.query(Ward).count()
                policy_count = db.query(PolicyDocument).count()
                admin_count = (
                    db.query(User)
                    .filter(User.role == "Admin", User.is_active.is_(True))
                    .count()
                )
            await redis_async_client.ping()
            if hasattr(vector_store, "client"):
                vector_store.client.get_collections()
            producer = getattr(broker, "producer", None)
            if producer is not None:
                producer.list_topics(timeout=2.0)
        except Exception as exc:
            logger.warning("Readiness check failed (%s).", type(exc).__name__)
            raise HTTPException(
                status_code=503, detail="A required service dependency is unavailable."
            ) from exc
        if ward_count == 0 or policy_count == 0:
            raise HTTPException(
                status_code=503,
                detail=(
                    f"Reference seed missing: wards={ward_count}, policies={policy_count}."
                ),
            )
        return {
            "status": "ready",
            "database": "ok",
            "reference_data": f"wards={ward_count},policies={policy_count}",
            "admin_user": "present" if admin_count > 0 else "missing",
            "redis": "ok",
            "qdrant": "ok" if hasattr(vector_store, "client") else "injected",
            "kafka": "ok" if getattr(broker, "producer", None) is not None else "injected",
        }

    @app.get("/metrics")
    def metrics() -> Response:
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

    @app.post("/auth/login", response_model=TokenResponse)
    def login(
        req: LoginRequest,
        request: Request,
        db: Session = Depends(get_db),
    ) -> TokenResponse:
        client_host = resolve_client_ip(request)
        if not login_limiter.allow(client_host):
            raise HTTPException(status_code=429, detail="Too many login attempts.")
        db_user = db.get(User, req.email.strip().lower())
        if db_user is None or not verify_password(req.password, db_user.password_hash):
            raise HTTPException(status_code=401, detail="Invalid credentials")
        if db_user.pending_approval:
            raise HTTPException(
                status_code=403,
                detail="Your account is pending Admin approval before you can sign in.",
            )
        if not db_user.is_active:
            raise HTTPException(status_code=401, detail="Invalid credentials")
        token = create_access_token(
            db_user.email, db_user.role, department=db_user.department
        )
        return TokenResponse(
            access_token=token,
            role=db_user.role,
            email=db_user.email,
            department=db_user.department,
        )

    @app.post("/auth/signup", status_code=201)
    def signup(
        payload: dict[str, Any],
        request: Request,
        db: Session = Depends(get_db),
    ) -> dict[str, Any]:
        client_host = resolve_client_ip(request)
        if not login_limiter.allow(f"signup:{client_host}"):
            raise HTTPException(status_code=429, detail="Too many signup attempts.")
        full_name = str(payload.get("full_name", "")).strip()
        email = str(payload.get("email", "")).strip().lower()
        password = str(payload.get("password", ""))
        role = str(payload.get("role", "Viewer")).strip()
        department = payload.get("department") or None
        if len(full_name) < 2:
            raise HTTPException(status_code=422, detail="Full name is required (min 2 chars).")
        if not email or "@" not in email:
            raise HTTPException(status_code=422, detail="Valid email address is required.")
        if role not in ROLES:
            raise HTTPException(status_code=422, detail=f"role must be one of {ROLES}.")
        if len(password) < MIN_PASSWORD_LENGTH:
            raise HTTPException(
                status_code=422,
                detail=f"Password must be at least {MIN_PASSWORD_LENGTH} characters.",
            )
        if role == "Department Officer" and department not in ALLOWED_DEPARTMENTS:
            raise HTTPException(
                status_code=422,
                detail="Department Officer requires a valid department.",
            )
        if role != "Department Officer":
            department = None
        if db.get(User, email) is not None:
            raise HTTPException(status_code=409, detail="An account with this email already exists.")

        is_viewer = role == "Viewer"
        new_user = User(
            email=email,
            full_name=full_name,
            role=role,
            department=department,
            password_hash=hash_password(password),
            is_active=is_viewer,
            pending_approval=not is_viewer,
        )
        db.add(new_user)
        _record_audit(
            db,
            actor=email,
            action="viewer_signup" if is_viewer else "user_signup_requested",
            target_type="user",
            target_id=email,
            diff={"full_name": full_name, "role": role, "department": department},
            request=request,
        )
        db.commit()
        if is_viewer:
            token = create_access_token(email, role, department=None)
            return {
                "status": "active",
                "access_token": token,
                "token_type": "bearer",
                "email": email,
                "full_name": full_name,
                "role": role,
                "department": None,
            }
        return {
            "status": "pending_approval",
            "email": email,
            "full_name": full_name,
            "role": role,
            "department": department,
            "message": f"Account requested for {full_name}. An Admin must approve it before sign-in.",
        }

    @app.get("/auth/me")
    def me(user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
        return {
            "email": user["sub"],
            "role": user["role"],
            "department": user.get("department"),
        }

    @app.post("/auth/portal-bridge")
    def auth_portal_bridge(
        user: dict[str, Any] = Depends(get_current_user),
        db: Session = Depends(get_db),
    ) -> dict[str, Any]:
        """Issue a linked complaint-portal token for the signed-in Viewer/staff user (no second login)."""
        import secrets

        login_id = str(user["sub"]).strip().lower()
        citizen = db.query(Citizen).filter(Citizen.login_id == login_id).first()
        if citizen is None:
            staff_user = db.get(User, login_id)
            citizen = Citizen(
                login_id=login_id,
                password_hash=hash_password(secrets.token_urlsafe(32)),
                display_name=(staff_user.full_name if staff_user else None) or login_id.split("@")[0],
                preferred_language="en",
                is_active=True,
                token_version=1,
            )
            db.add(citizen)
            db.commit()
            db.refresh(citizen)
        elif not citizen.is_active:
            raise HTTPException(status_code=403, detail="Account is deactivated.")
        token = create_citizen_token(citizen.id, citizen.login_id, citizen.token_version)
        return {
            "id": citizen.id,
            "login_id": citizen.login_id,
            "display_name": citizen.display_name,
            "access_token": token,
            "token_type": "bearer",
        }

    @app.post("/complaints", status_code=202)
    async def submit_complaint(
        payload: ComplaintCreate,
        request: Request,
    ) -> dict[str, Any]:
        client_host = resolve_client_ip(request)
        if not rate_limiter.allow(
            client_host,
            limit=settings.rate_limit_per_minute,
            window_seconds=60,
        ):
            raise HTTPException(status_code=429, detail="Complaint submission rate limit exceeded.")
        if spam_detector.is_spam(payload.text, client_key=client_host):
            raise HTTPException(status_code=429, detail="Repeated spam complaint blocked.")
        try:
            result = complaint_ingestor.ingest(payload.model_dump(mode="json"))
        except DeliveryError as exc:
            logger.error("Complaint broker delivery failed: %s", exc)
            raise HTTPException(
                status_code=503,
                detail="Message broker unavailable; please retry.",
                headers={"Retry-After": "5"},
            ) from exc
        if result["status"] != "published":
            raise HTTPException(status_code=422, detail=result.get("error", "Invalid complaint."))
        return {
            "status": "queued",
            "topic": result["topic"],
            "external_id": result.get("external_id"),
        }

    @app.post("/internal/complaints/process", include_in_schema=False)
    async def process_queued_complaint(
        payload: ComplaintCreate,
        request: Request,
        db: Session = Depends(get_db),
    ) -> dict[str, Any]:
        expected = settings.internal_worker_token
        received = request.headers.get("X-CityOps-Worker-Token", "")
        if not expected or not hmac.compare_digest(received, expected):
            raise HTTPException(status_code=401, detail="Invalid worker credentials.")
        return await process_complaint(payload, db)

    @app.post("/imports/complaints/preview")
    async def preview_complaint_import(
        file: UploadFile = File(...),
        user: dict[str, Any] = Depends(require_roles("Admin")),
    ) -> dict[str, Any]:
        content = await file.read(MAX_UPLOAD_BYTES + 1)
        try:
            headers, rows = parse_upload(file.filename or "", content)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return {
            "columns": headers,
            "mapping": infer_mapping(headers),
            "row_count": len(rows),
            "preview": [
                {header: _json_cell(value) for header, value in zip(headers, row)}
                for row in rows[:10]
            ],
            "max_rows": MAX_IMPORT_ROWS,
        }

    @app.post("/imports/complaints/replace")
    async def replace_complaint_import(
        file: UploadFile = File(...),
        mapping_json: str = Form(...),
        confirm: bool = Form(default=False),
        user: dict[str, Any] = Depends(require_roles("Admin")),
        db: Session = Depends(get_db),
    ) -> dict[str, Any]:
        if not confirm:
            raise HTTPException(
                status_code=400,
                detail="Destructive replace requires explicit confirm=true.",
            )
        content = await file.read(MAX_UPLOAD_BYTES + 1)
        try:
            headers, rows = parse_upload(file.filename or "", content)
            mapping = ComplaintImportMapping.model_validate(json.loads(mapping_json))
        except (ValueError, json.JSONDecodeError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

        for field in ("text", "latitude", "longitude"):
            if getattr(mapping, field) not in headers:
                raise HTTPException(
                    status_code=422,
                    detail=f"Map the required '{field}' field to a column in the uploaded file.",
                )
        for field in ("channel", "external_id", "reported_at", "language_hint"):
            column = getattr(mapping, field)
            if column and column not in headers:
                raise HTTPException(
                    status_code=422,
                    detail=f"The mapped '{field}' column is not present in the uploaded file.",
                )

        positions = {header: index for index, header in enumerate(headers)}
        complaints: list[ComplaintCreate] = []
        errors: list[str] = []
        for row_number, row in enumerate(rows, start=2):

            def value_for(field: str, current_row: list[Any] = row) -> Any:
                column = getattr(mapping, field)
                return (
                    current_row[positions[column]]
                    if column and positions[column] < len(current_row)
                    else None
                )

            try:
                text = str(value_for("text") or "").strip()
                if not text:
                    raise ValueError("complaint text is empty")
                raw_language = str(value_for("language_hint") or "").strip().lower()
                language_aliases = {
                    "english": "en",
                    "telugu": "te",
                    "hindi": "hi",
                    "code-mixed": "mixed",
                    "unknown": "unknown",
                }
                language = language_aliases.get(raw_language, raw_language) or None
                raw_date = value_for("reported_at")
                reported_at = _json_cell(raw_date) if raw_date not in (None, "") else None
                raw_id = value_for("external_id")
                complaint_kwargs: dict[str, Any] = {
                    "external_id": str(raw_id).strip() if raw_id not in (None, "") else None,
                    "source": _normalize_channel(str(value_for("channel") or "other")),
                    "text": text,
                    "latitude": float(value_for("latitude")),
                    "longitude": float(value_for("longitude")),
                    "language_hint": language,
                }
                if reported_at not in (None, ""):
                    complaint_kwargs["reported_at"] = reported_at
                complaints.append(ComplaintCreate(**complaint_kwargs))
            except (TypeError, ValueError, HTTPException) as exc:
                detail = exc.detail if isinstance(exc, HTTPException) else str(exc)
                errors.append(f"Row {row_number}: {detail}")
                if len(errors) == 10:
                    break

        if errors:
            raise HTTPException(
                status_code=422,
                detail={"message": "Upload contains invalid complaint rows.", "rows": errors},
            )
        if not complaints:
            raise HTTPException(status_code=422, detail="No complaint rows were found.")

        try:
            db.query(Ticket).delete(synchronize_session=False)
            db.query(Incident).delete(synchronize_session=False)
            db.flush()
            workflow.clear_complaint_vectors()
            workflow.checkpointer.clear_pending()

            results = []
            duplicate_count = 0
            for complaint in complaints:
                result = await process_complaint(complaint, db, commit=False, broadcast=False)
                results.append(result)
                if result["status"] == "duplicate_ignored":
                    duplicate_count += 1
            db.commit()
        except Exception:
            db.rollback()
            workflow.clear_complaint_vectors()
            workflow.checkpointer.clear_pending()
            raise

        for result in results:
            await ws_manager.broadcast(result)
        return {
            "status": "replaced",
            "imported": len(complaints) - duplicate_count,
            "duplicates_ignored": duplicate_count,
            "channels": sorted({complaint.source for complaint in complaints}),
        }

    @app.get("/incidents")
    def list_incidents(
        bbox: str | None = Query(default=None, description="minLon,minLat,maxLon,maxLat"),
        category: str | None = None,
        priority: str | None = None,
        department: str | None = None,
        status: str | None = None,
        ward_id: str | None = None,
        language: str | None = None,
        hours: int | None = None,
        limit: int = Query(default=500, le=2000),
        user: dict[str, Any] = Depends(get_current_user),
        db: Session = Depends(get_db),
    ) -> list[dict[str, Any]]:
        q = db.query(Incident)
        # S5: Department Officers only see their own department's incidents
        if user.get("role") == "Department Officer" and user.get("department"):
            q = q.filter(Incident.department == user["department"])
        if bbox:
            try:
                parts = [float(x.strip()) for x in bbox.split(",")]
            except ValueError as exc:
                raise HTTPException(
                    status_code=400,
                    detail="Invalid bbox parameter; expected minLon,minLat,maxLon,maxLat numbers.",
                ) from exc
            if len(parts) != 4:
                raise HTTPException(
                    status_code=400,
                    detail="Invalid bbox parameter; expected 4 comma-separated coordinates.",
                )
            min_lon, min_lat, max_lon, max_lat = parts
            if min_lon > max_lon or min_lat > max_lat:
                raise HTTPException(
                    status_code=400,
                    detail="Invalid bbox bounds; min must be <= max.",
                )
            q = q.filter(
                Incident.longitude >= min_lon,
                Incident.longitude <= max_lon,
                Incident.latitude >= min_lat,
                Incident.latitude <= max_lat,
            )
        if category:
            q = q.filter(Incident.category == category)
        if priority:
            q = q.filter(Incident.priority == priority)
        if department:
            q = q.filter(Incident.department == department)
        if status:
            q = q.filter(Incident.status == status)
        if ward_id:
            q = q.filter(Incident.ward_id == ward_id)
        if hours:
            cutoff = datetime.now(UTC).replace(tzinfo=None) - timedelta(hours=hours)
            q = q.filter(Incident.created_at >= cutoff)
        if language:
            inc_subq = (
                db.query(Ticket.incident_id)
                .filter(Ticket.detected_language == language, Ticket.incident_id.isnot(None))
                .subquery()
            )
            q = q.filter(Incident.incident_id.in_(inc_subq))

        rows = q.order_by(Incident.created_at.desc()).limit(limit).all()
        return [
            {
                "incident_id": r.incident_id,
                "title": r.title,
                "category": r.category,
                "department": r.department,
                "priority": r.priority,
                "status": r.status,
                "report_count": r.report_count,
                "ward_id": r.ward_id,
                "latitude": r.latitude,
                "longitude": r.longitude,
                "priority_reasons": r.priority_reasons,
                "cited_policy": r.cited_policy,
                "created_at": r.created_at.isoformat(),
            }
            for r in rows
        ]

    @app.get("/incidents/{incident_id}")
    def get_incident_detail(
        incident_id: str,
        user: dict[str, Any] = Depends(get_current_user),
        db: Session = Depends(get_db),
    ) -> dict[str, Any]:
        inc = db.get(Incident, incident_id)
        if not inc:
            raise HTTPException(status_code=404, detail="Incident not found")
        if (
            user.get("role") == "Department Officer"
            and user.get("department")
            and inc.department != user["department"]
        ):
            raise HTTPException(status_code=403, detail="Forbidden for another department.")
        can_see_raw = user.get("role") in ("Admin", "Operator")
        tickets = db.query(Ticket).filter(Ticket.incident_id == incident_id).all()
        sensors_list = (
            db.query(SensorEvent).filter(SensorEvent.ward_id == inc.ward_id).limit(10).all()
        )
        return {
            "incident_id": inc.incident_id,
            "title": inc.title,
            "category": inc.category,
            "department": inc.department,
            "priority": inc.priority,
            "status": inc.status,
            "report_count": inc.report_count,
            "ward_id": inc.ward_id,
            "latitude": inc.latitude,
            "longitude": inc.longitude,
            "priority_reasons": inc.priority_reasons,
            "cited_policy": inc.cited_policy,
            "created_at": inc.created_at.isoformat(),
            "reports": [
                {
                    "ticket_id": t.ticket_id,
                    "source": t.source,
                    "original_text": t.original_text if can_see_raw else (t.masked_text or t.original_text),
                    "english_translation": t.english_translation,
                    "detected_language": t.detected_language,
                    "reported_at": t.reported_at.isoformat(),
                    "audit_log": t.audit_log,
                }
                for t in tickets
            ],
            "nearby_sensors": [
                {
                    "sensor_id": s.sensor_id,
                    "sensor_type": s.sensor_type,
                    "value": s.value,
                    "unit": s.unit,
                    "is_anomaly": s.is_anomaly,
                    "latitude": s.latitude,
                    "longitude": s.longitude,
                }
                for s in sensors_list
            ],
        }

    def _get_incident_for_action(
        db: Session, incident_id: str, user: dict[str, Any]
    ) -> Incident:
        inc = (
            db.query(Incident)
            .filter(Incident.incident_id == incident_id)
            .with_for_update()
            .first()
        )
        if inc is None:
            raise HTTPException(status_code=404, detail="Incident not found")
        if (
            user.get("role") == "Department Officer"
            and user.get("department")
            and inc.department != user["department"]
        ):
            raise HTTPException(status_code=403, detail="Forbidden for another department.")
        return inc

    def _transition_incident(
        db: Session,
        inc: Incident,
        *,
        to_status: str,
        actor: str,
        event_type: str,
        note: str | None = None,
    ) -> dict[str, Any]:
        from_status = inc.status
        try:
            validate_transition(from_status, to_status)
        except IllegalTransitionError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        now = datetime.now(UTC).replace(tzinfo=None)
        inc.status = to_status
        if to_status == "assigned" and inc.first_response_at is None:
            inc.first_response_at = now
        if to_status == "resolved":
            inc.resolved_at = now
            if note:
                inc.resolution_note = note
        if to_status == "closed":
            inc.closed_at = now
        if to_status == "reopened":
            inc.reopened_count = int(inc.reopened_count or 0) + 1
        evt = IncidentEvent(
            incident_id=inc.incident_id,
            event_type=event_type,
            actor=actor,
            from_status=from_status,
            to_status=to_status,
            note=note,
            created_at=now,
        )
        db.add(evt)
        db.flush()
        # Notify citizens linked to any ticket in this incident (idempotent via source_event_id)
        linked_rows = (
            db.query(CitizenComplaint, Ticket)
            .join(Ticket, Ticket.ticket_id == CitizenComplaint.ticket_id)
            .filter(Ticket.incident_id == inc.incident_id)
            .all()
        )
        seen_citizens: set[str] = set()
        for cc, linked_ticket in linked_rows:
            if cc.citizen_id in seen_citizens:
                continue
            seen_citizens.add(cc.citizen_id)
            db.add(
                CitizenNotification(
                    citizen_id=cc.citizen_id,
                    ticket_id=linked_ticket.ticket_id,
                    incident_id=inc.incident_id,
                    source_event_id=f"incident:{inc.incident_id}:{evt.id}:{cc.citizen_id}",
                    type=event_type,
                    params={
                        "tracking_code": cc.tracking_code,
                        "status": to_status,
                        "stage": _citizen_stage(to_status),
                        "note": note,
                    },
                )
            )
        return {
            "incident_id": inc.incident_id,
            "from_status": from_status,
            "status": to_status,
            "reopened_count": inc.reopened_count,
        }

    @app.post("/incidents/{incident_id}/assign")
    def assign_incident(
        incident_id: str,
        payload: dict[str, Any],
        user: dict[str, Any] = Depends(require_roles("Admin", "Operator", "Department Officer")),
        db: Session = Depends(get_db),
    ) -> dict[str, Any]:
        inc = _get_incident_for_action(db, incident_id, user)
        assignee = str(payload.get("assignee", "")).strip()
        if not assignee:
            raise HTTPException(status_code=422, detail="assignee is required.")
        eta_raw = payload.get("eta_at")
        eta_at: datetime | None = None
        if eta_raw:
            try:
                parsed = datetime.fromisoformat(str(eta_raw))
                eta_at = parsed.astimezone(UTC).replace(tzinfo=None) if parsed.tzinfo else parsed
            except ValueError as exc:
                raise HTTPException(status_code=422, detail="Invalid eta_at timestamp.") from exc
        result = _transition_incident(
            db,
            inc,
            to_status="assigned",
            actor=user["sub"],
            event_type="assigned",
            note=f"Assigned to {assignee}",
        )
        inc.assignee = assignee
        inc.eta_at = eta_at
        db.add(
            WorkOrder(
                incident_id=inc.incident_id,
                department=inc.department or "escalated",
                assignee=assignee,
                status="assigned",
                eta_at=eta_at,
            )
        )
        db.commit()
        return {**result, "assignee": assignee, "eta_at": eta_at.isoformat() if eta_at else None}

    @app.post("/incidents/{incident_id}/start")
    def start_incident(
        incident_id: str,
        user: dict[str, Any] = Depends(require_roles("Admin", "Operator", "Department Officer")),
        db: Session = Depends(get_db),
    ) -> dict[str, Any]:
        inc = _get_incident_for_action(db, incident_id, user)
        result = _transition_incident(
            db, inc, to_status="in_progress", actor=user["sub"], event_type="started"
        )
        wo = (
            db.query(WorkOrder)
            .filter(WorkOrder.incident_id == inc.incident_id)
            .order_by(WorkOrder.created_at.desc())
            .first()
        )
        if wo is not None:
            wo.status = "in_progress"
            wo.started_at = datetime.now(UTC).replace(tzinfo=None)
        db.commit()
        return result

    @app.post("/incidents/{incident_id}/resolve")
    def resolve_incident(
        incident_id: str,
        payload: dict[str, Any] | None = None,
        user: dict[str, Any] = Depends(require_roles("Admin", "Operator", "Department Officer")),
        db: Session = Depends(get_db),
    ) -> dict[str, Any]:
        inc = _get_incident_for_action(db, incident_id, user)
        note = str((payload or {}).get("note", "")).strip() or None
        result = _transition_incident(
            db, inc, to_status="resolved", actor=user["sub"], event_type="resolved", note=note
        )
        wo = (
            db.query(WorkOrder)
            .filter(WorkOrder.incident_id == inc.incident_id)
            .order_by(WorkOrder.created_at.desc())
            .first()
        )
        if wo is not None:
            wo.status = "completed"
            wo.completed_at = datetime.now(UTC).replace(tzinfo=None)
            wo.completion_note = note
        db.commit()
        return result

    @app.post("/incidents/{incident_id}/close")
    def close_incident(
        incident_id: str,
        user: dict[str, Any] = Depends(require_roles("Admin", "Operator", "Department Officer")),
        db: Session = Depends(get_db),
    ) -> dict[str, Any]:
        inc = _get_incident_for_action(db, incident_id, user)
        result = _transition_incident(
            db, inc, to_status="closed", actor=user["sub"], event_type="closed"
        )
        db.commit()
        return result

    @app.post("/incidents/{incident_id}/reopen")
    def reopen_incident(
        incident_id: str,
        payload: dict[str, Any] | None = None,
        user: dict[str, Any] = Depends(require_roles("Admin", "Operator", "Department Officer")),
        db: Session = Depends(get_db),
    ) -> dict[str, Any]:
        inc = _get_incident_for_action(db, incident_id, user)
        note = str((payload or {}).get("note", "")).strip() or None
        result = _transition_incident(
            db, inc, to_status="reopened", actor=user["sub"], event_type="reopened", note=note
        )
        db.commit()
        return result

    @app.get("/incidents/{incident_id}/timeline")
    def get_incident_timeline(
        incident_id: str,
        user: dict[str, Any] = Depends(get_current_user),
        db: Session = Depends(get_db),
    ) -> list[dict[str, Any]]:
        inc = db.get(Incident, incident_id)
        if inc is None:
            raise HTTPException(status_code=404, detail="Incident not found")
        if (
            user.get("role") == "Department Officer"
            and user.get("department")
            and inc.department != user["department"]
        ):
            raise HTTPException(status_code=403, detail="Forbidden for another department.")
        events = (
            db.query(IncidentEvent)
            .filter(IncidentEvent.incident_id == incident_id)
            .order_by(IncidentEvent.created_at.asc())
            .all()
        )
        return [
            {
                "id": e.id,
                "event_type": e.event_type,
                "actor": e.actor,
                "from_status": e.from_status,
                "to_status": e.to_status,
                "note": e.note,
                "created_at": e.created_at.isoformat(),
            }
            for e in events
        ]

    @app.get("/work-orders")
    def list_work_orders(
        department: str | None = None,
        status: str | None = None,
        user: dict[str, Any] = Depends(get_current_user),
        db: Session = Depends(get_db),
    ) -> list[dict[str, Any]]:
        q = db.query(WorkOrder)
        if user.get("role") == "Department Officer" and user.get("department"):
            q = q.filter(WorkOrder.department == user["department"])
        elif department:
            q = q.filter(WorkOrder.department == department)
        if status:
            q = q.filter(WorkOrder.status == status)
        rows = q.order_by(WorkOrder.created_at.desc()).limit(200).all()
        return [
            {
                "id": w.id,
                "incident_id": w.incident_id,
                "department": w.department,
                "assignee": w.assignee,
                "status": w.status,
                "eta_at": w.eta_at.isoformat() if w.eta_at else None,
                "started_at": w.started_at.isoformat() if w.started_at else None,
                "completed_at": w.completed_at.isoformat() if w.completed_at else None,
                "completion_note": w.completion_note,
            }
            for w in rows
        ]

    @app.get("/analytics/lifecycle")
    def get_lifecycle_analytics(
        user: dict[str, Any] = Depends(get_current_user),
        db: Session = Depends(get_db),
    ) -> dict[str, Any]:
        q = db.query(Incident)
        if user.get("role") == "Department Officer" and user.get("department"):
            q = q.filter(Incident.department == user["department"])
        rows = q.all()
        resolved = [r for r in rows if r.resolved_at is not None]
        reopened = [r for r in rows if int(r.reopened_count or 0) > 0]
        mttr_hours = (
            round(
                sum((r.resolved_at - r.created_at).total_seconds() / 3600.0 for r in resolved)
                / len(resolved),
                2,
            )
            if resolved
            else 0.0
        )
        frt_rows = [r for r in rows if r.first_response_at is not None]
        frt_hours = (
            round(
                sum((r.first_response_at - r.created_at).total_seconds() / 3600.0 for r in frt_rows)
                / len(frt_rows),
                2,
            )
            if frt_rows
            else 0.0
        )
        sla_total = 0
        sla_met = 0
        now = datetime.now(UTC).replace(tzinfo=None)
        for r in rows:
            if r.sla_due_at is None:
                continue
            sla_total += 1
            if r.resolved_at is not None:
                if r.resolved_at <= r.sla_due_at:
                    sla_met += 1
            elif now <= r.sla_due_at:
                sla_met += 1
        return {
            "total_incidents": len(rows),
            "resolved_or_reopened_count": len(resolved),
            "mean_time_to_resolve_hours": mttr_hours,
            "mean_first_response_hours": frt_hours,
            "sla_compliance_pct": round(100.0 * sla_met / sla_total, 2) if sla_total else 100.0,
            "reopen_rate_pct": round(100.0 * len(reopened) / len(rows), 2) if rows else 0.0,
        }

    @app.get("/tickets")
    def list_tickets(
        language: str | None = None,
        department: str | None = None,
        limit: int = 100,
        user: dict[str, Any] = Depends(get_current_user),
        db: Session = Depends(get_db),
    ) -> list[dict[str, Any]]:
        q = db.query(Ticket)
        if user.get("role") == "Department Officer" and user.get("department"):
            q = q.filter(Ticket.department == user["department"])
        can_see_raw = user.get("role") in ("Admin", "Operator")
        if language:
            q = q.filter(Ticket.detected_language == language)
        if department:
            q = q.filter(Ticket.department == department)
        rows = q.order_by(Ticket.reported_at.desc()).limit(limit).all()
        return [
            {
                "ticket_id": r.ticket_id,
                "incident_id": r.incident_id,
                "source": r.source,
                "original_text": r.original_text if can_see_raw else (r.masked_text or r.original_text),
                "english_translation": r.english_translation,
                "detected_language": r.detected_language,
                "category": r.category,
                "department": r.department,
                "priority": r.priority,
                "status": r.status,
                "ward_id": r.ward_id,
                "reported_at": r.reported_at.isoformat(),
            }
            for r in rows
        ]

    @app.get("/analytics/summary")
    def get_analytics_summary(
        days: int = Query(default=30, ge=7, le=90),
        user: dict[str, Any] = Depends(get_current_user),
        db: Session = Depends(get_db),
    ) -> dict[str, Any]:
        ticket_filters = []
        incident_filters = []
        if user.get("role") == "Department Officer" and user.get("department"):
            ticket_filters.append(Ticket.department == user["department"])
            incident_filters.append(Incident.department == user["department"])

        def grouped_counts(model: Any, column: Any, filters: list[Any]) -> list[dict[str, Any]]:
            group_key = func.coalesce(column, "unknown")
            rows = (
                db.query(group_key, func.count())
                .select_from(model)
                .filter(*filters)
                .group_by(group_key)
                .order_by(func.count().desc(), group_key.asc())
                .all()
            )
            return [{"name": str(name), "count": int(count)} for name, count in rows]

        ticket_count = db.query(func.count(Ticket.ticket_id)).filter(*ticket_filters).scalar() or 0
        incident_count = (
            db.query(func.count(Incident.incident_id)).filter(*incident_filters).scalar() or 0
        )
        pending_reviews = (
            db.query(func.count(Ticket.ticket_id))
            .filter(
                *ticket_filters,
                Ticket.needs_human.is_(True),
                Ticket.human_decision.is_(None),
            )
            .scalar()
            or 0
        )
        unresolved_incidents = (
            db.query(func.count(Incident.incident_id))
            .filter(*incident_filters, Incident.status != "resolved")
            .scalar()
            or 0
        )
        p1_incidents = (
            db.query(func.count(Incident.incident_id))
            .filter(*incident_filters, Incident.priority == "P1")
            .scalar()
            or 0
        )

        today = datetime.now(UTC).date()
        first_day = today - timedelta(days=days - 1)
        cutoff = datetime.combine(first_day, datetime.min.time())
        ticket_day = func.date(Ticket.reported_at)
        ticket_daily_rows = (
            db.query(ticket_day, func.count(Ticket.ticket_id))
            .filter(*ticket_filters, Ticket.reported_at >= cutoff)
            .group_by(ticket_day)
            .all()
        )
        incident_day = func.date(Incident.created_at)
        incident_daily_rows = (
            db.query(incident_day, func.count(Incident.incident_id))
            .filter(*incident_filters, Incident.created_at >= cutoff)
            .group_by(incident_day)
            .all()
        )
        ticket_daily_counts = {str(day): int(count) for day, count in ticket_daily_rows}
        incident_daily_counts = {str(day): int(count) for day, count in incident_daily_rows}
        daily_activity = [
            {
                "name": (first_day + timedelta(days=offset)).isoformat(),
                "tickets": ticket_daily_counts.get(
                    (first_day + timedelta(days=offset)).isoformat(),
                    0,
                ),
                "incidents": incident_daily_counts.get(
                    (first_day + timedelta(days=offset)).isoformat(),
                    0,
                ),
            }
            for offset in range(days)
        ]

        return {
            "ticket_count": int(ticket_count),
            "incident_count": int(incident_count),
            "pending_reviews": int(pending_reviews),
            "unresolved_incidents": int(unresolved_incidents),
            "p1_incidents": int(p1_incidents),
            "daily_activity": daily_activity,
            "by_language": grouped_counts(Ticket, Ticket.detected_language, ticket_filters),
            "by_category": grouped_counts(Ticket, Ticket.category, ticket_filters),
            "by_ward": grouped_counts(Ticket, Ticket.ward_id, ticket_filters),
            "by_channel": grouped_counts(Ticket, Ticket.source, ticket_filters),
            "by_priority": grouped_counts(Incident, Incident.priority, incident_filters),
            "by_status": grouped_counts(Incident, Incident.status, incident_filters),
            "by_department": grouped_counts(Incident, Incident.department, incident_filters),
        }

    @app.get("/reviews")
    def list_reviews(
        limit: int = Query(default=100, ge=1, le=500),
        offset: int = Query(default=0, ge=0),
        user: dict[str, Any] = Depends(require_roles("Admin", "Operator", "Department Officer")),
        db: Session = Depends(get_db),
    ) -> list[dict[str, Any]]:
        # R4 (S5/S6) & N7: Query pending reviews directly from tickets table with pagination;
        # never return raw LangGraph checkpoint state.
        role = user.get("role")
        can_see_raw = role in ("Admin", "Operator")
        q = db.query(Ticket).filter(
            Ticket.needs_human.is_(True),
            Ticket.human_decision.is_(None),
        )
        if role == "Department Officer":
            dept = user.get("department")
            if not dept:
                return []
            q = q.filter(Ticket.department == dept)

        rows = (
            q.order_by(Ticket.reported_at.desc())
            .offset(offset)
            .limit(limit)
            .all()
        )
        items: list[dict[str, Any]] = []
        for r in rows:
            inc = db.get(Incident, r.incident_id) if r.incident_id else None
            entry: dict[str, Any] = {
                "ticket_id": r.ticket_id,
                "incident_id": r.incident_id,
                "source": r.source,
                "detected_language": r.detected_language,
                "masked_text": r.masked_text or "",
                "english_translation": r.english_translation or r.masked_text or "",
                "category": r.category,
                "department": r.department,
                "priority": r.priority,
                "priority_reasons": inc.priority_reasons if inc else [],
                "cited_policy": inc.cited_policy if inc else None,
                "pending_merge_of": r.pending_merge_of,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            if can_see_raw:
                entry["original_text"] = r.original_text
            items.append(entry)
        return items

    @app.post("/reviews/{ticket_id}/decision")
    async def submit_review_decision(
        ticket_id: str,
        req: ReviewDecisionRequest,
        user: dict[str, Any] = Depends(require_roles("Admin", "Operator")),
        db: Session = Depends(get_db),
    ) -> dict[str, Any]:
        # B6: validate decision enum & override values
        if req.decision not in ALLOWED_REVIEW_DECISIONS:
            raise HTTPException(
                status_code=422,
                detail=f"Invalid decision {req.decision!r}; allowed: {sorted(ALLOWED_REVIEW_DECISIONS)}.",
            )
        if req.department_override and req.department_override not in ALLOWED_DEPARTMENTS:
            raise HTTPException(
                status_code=422,
                detail=f"Invalid department_override {req.department_override!r}.",
            )
        if req.priority_override and req.priority_override not in ALLOWED_PRIORITIES:
            raise HTTPException(
                status_code=422,
                detail=f"Invalid priority_override {req.priority_override!r}.",
            )

        # R7: Lock ticket row to prevent double-decision race conditions
        t = (
            db.query(Ticket)
            .filter(Ticket.ticket_id == ticket_id)
            .with_for_update()
            .first()
        )
        if t is None:
            raise HTTPException(status_code=404, detail="Review ticket not found")
        # B6: require ticket to be genuinely pending (idempotent 409 on replay)
        if not t.needs_human or t.human_decision is not None:
            raise HTTPException(
                status_code=409,
                detail="Ticket is not pending human review or has already been decided.",
            )
        if workflow.checkpointer.load(ticket_id) is None:
            raise HTTPException(status_code=404, detail="Review checkpoint not found")

        REVIEWS_COUNTER.inc()
        old_dept = t.department
        old_priority = t.priority
        try:
            resumed = workflow.resume(
                ticket_id,
                human_decision=req.decision,
                department_override=req.department_override,
                priority_override=req.priority_override,
            )
        except KeyError as exc:
            raise HTTPException(
                status_code=409,
                detail="Review interrupt is no longer pending.",
            ) from exc

        t.human_decision = req.decision
        t.needs_human = False
        t.department = resumed.get("department", t.department)
        t.priority = resumed.get("priority", t.priority)
        t.status = "rejected" if req.decision == "rejected" else resumed.get("status", "dispatched")

        # R5 (B9): Resolve gray-zone merge / keep_separate explicitly
        merged_from_incident: str | None = None
        if req.decision == "merge" and t.pending_merge_of:
            candidate_inc = (
                db.query(Incident)
                .filter(Incident.incident_id == t.pending_merge_of)
                .with_for_update()
                .first()
            )
            if candidate_inc is not None:
                merged_from_incident = t.incident_id
                t.incident_id = candidate_inc.incident_id
                candidate_inc.report_count = int(candidate_inc.report_count or 1) + 1
                priority_rank = {"P1": 4, "P2": 3, "P3": 2, "P4": 1}
                if priority_rank.get(t.priority, 0) > priority_rank.get(candidate_inc.priority, 0):
                    candidate_inc.priority = t.priority
                existing_reasons = list(candidate_inc.priority_reasons or [])
                for reason in resumed.get("priority_reasons", []) or []:
                    if reason not in existing_reasons:
                        existing_reasons.append(reason)
                candidate_inc.priority_reasons = existing_reasons
            t.pending_merge_of = None
        elif req.decision == "keep_separate":
            t.pending_merge_of = None

        audit = list(resumed.get("audit_log", t.audit_log or []))
        audit.append(
            {
                "node": "review_decision",
                "operator": user["sub"],
                "decision": req.decision,
                "decided_at": datetime.now(UTC).isoformat(),
                "old_department": old_dept,
                "new_department": t.department,
                "old_priority": old_priority,
                "new_priority": t.priority,
                "merged_from_incident": merged_from_incident,
            }
        )
        t.audit_log = audit

        # B7: rejecting one ticket must NOT resolve the whole incident
        if t.incident_id and req.decision not in ("rejected", "merge"):
            inc = db.get(Incident, t.incident_id)
            if inc:
                inc.department = t.department
                inc.priority = t.priority
                inc.status = t.status
        db.commit()

        await ws_manager.broadcast(
            {"type": "review_resolved", "ticket_id": ticket_id, "decision": req.decision}
        )
        return {"ticket_id": ticket_id, "status": t.status, "by": user["sub"]}

    @app.get("/departments")
    def list_departments(
        user: dict[str, Any] = Depends(get_current_user),
        db: Session = Depends(get_db),
    ) -> list[dict[str, Any]]:
        depts = [
            "water_sanitation",
            "roads_transport",
            "fire_emergency",
            "electrical_power",
            "solid_waste",
            "escalated",
        ]
        out = []
        for d in depts:
            open_cnt = (
                db.query(Incident)
                .filter(Incident.department == d, Incident.status != "resolved")
                .count()
            )
            out.append({"department": d, "open_count": open_cnt})
        return out

    @app.get("/geo/wards")
    def get_wards_geojson(
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        path = Path("data/geo/wards.geojson")
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}

    @app.get("/geo/sensitive-places")
    def get_sensitive_places(
        user: dict[str, Any] = Depends(get_current_user),
        db: Session = Depends(get_db),
    ) -> list[dict[str, Any]]:
        return [
            {
                "place_id": p.place_id,
                "name": p.name,
                "place_type": p.place_type,
                "ward_id": p.ward_id,
                "latitude": p.latitude,
                "longitude": p.longitude,
            }
            for p in db.query(SensitivePlace).all()
        ]

    @app.get("/sensors")
    def get_sensors(
        user: dict[str, Any] = Depends(get_current_user),
        db: Session = Depends(get_db),
    ) -> list[dict[str, Any]]:
        rows = db.query(SensorEvent).order_by(SensorEvent.recorded_at.desc()).limit(60).all()
        return [
            {
                "event_id": r.event_id,
                "sensor_id": r.sensor_id,
                "sensor_type": r.sensor_type,
                "ward_id": r.ward_id,
                "latitude": r.latitude,
                "longitude": r.longitude,
                "metric_name": r.metric_name,
                "value": r.value,
                "unit": r.unit,
                "is_anomaly": r.is_anomaly,
                "anomaly_reason": r.anomaly_reason,
                "recorded_at": r.recorded_at.isoformat(),
            }
            for r in rows
        ]

    @app.get("/briefings")
    def list_briefings(
        user: dict[str, Any] = Depends(get_current_user),
        db: Session = Depends(get_db),
    ) -> list[dict[str, Any]]:
        rows = db.query(Briefing).order_by(Briefing.briefing_date.desc()).all()
        return [
            {
                "briefing_id": r.briefing_id,
                "briefing_date": r.briefing_date,
                "summary_markdown": r.summary_markdown,
                "fact_check_passed": r.fact_check_passed,
                "metrics_snapshot": r.metrics_snapshot,
            }
            for r in rows
        ]

    @app.post("/briefings/generate")
    def generate_briefing(
        user: dict[str, Any] = Depends(require_roles("Admin", "Operator")),
        db: Session = Depends(get_db),
    ) -> dict[str, Any]:
        return run_briefing_graph(
            db,
            retriever=retriever,
            output_dir=briefing_output_dir,
        )

    @app.get("/briefings/{briefing_date}/download")
    def download_briefing(
        briefing_date: str,
        fmt: str = Query(default="html", pattern="^(html|pdf)$"),
        user: dict[str, Any] = Depends(get_current_user),
        db: Session = Depends(get_db),
    ):
        b = db.query(Briefing).filter(Briefing.briefing_date == briefing_date).first()
        if not b:
            raise HTTPException(status_code=404, detail="Briefing not found")
        raw_path = b.html_path if fmt == "html" else b.pdf_path
        if not raw_path:
            raise HTTPException(status_code=404, detail="Briefing file missing")
        target = Path(raw_path)
        if not target.exists():
            raise HTTPException(status_code=404, detail="Briefing file missing")
        return FileResponse(target, filename=target.name)

    @app.get("/policies")
    def list_policies(
        user: dict[str, Any] = Depends(get_current_user),
        db: Session = Depends(get_db),
    ) -> list[dict[str, Any]]:
        return [
            {
                "policy_id": p.policy_id,
                "title": p.title,
                "department": p.department,
                "section": p.section,
                "effective_date": p.effective_date,
                "version": p.version,
                "language": p.language,
                "content": p.content,
            }
            for p in db.query(PolicyDocument).all()
        ]

    @app.post("/policies")
    def upload_policy(
        req: PolicyCreateRequest,
        user: dict[str, Any] = Depends(require_roles("Admin")),
        db: Session = Depends(get_db),
    ) -> dict[str, Any]:
        pol = db.get(PolicyDocument, req.policy_id)
        if pol is None:
            pol = PolicyDocument(**req.model_dump())
            db.add(pol)
        else:
            for k, v in req.model_dump().items():
                setattr(pol, k, v)
        db.commit()
        all_pols = [
            {
                "policy_id": p.policy_id,
                "title": p.title,
                "department": p.department,
                "section": p.section,
                "effective_date": p.effective_date,
                "version": p.version,
                "language": p.language,
                "content": p.content,
            }
            for p in db.query(PolicyDocument).all()
        ]
        count = retriever.index_policies(all_pols)
        return {"status": "reindexed", "policy_count": count}

    @app.get("/evaluation")
    def get_evaluation_results(
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        # N4: Serve only evaluation artifacts explicitly marked validity == "held_out".
        res_dir = Path("evaluation/results")
        out: dict[str, Any] = {}
        if res_dir.exists():
            for f in sorted(res_dir.glob("*.json")):
                payload = json.loads(f.read_text(encoding="utf-8"))
                if isinstance(payload, dict) and payload.get("validity") == "held_out":
                    out[f.stem] = payload
        return out

    @app.post("/auth/ws-ticket")
    async def issue_ws_ticket(
        payload: dict[str, Any],
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        import secrets

        audience = str(payload.get("audience", "staff"))
        if audience not in ("staff", "citizen"):
            raise HTTPException(status_code=422, detail="audience must be 'staff' or 'citizen'.")
        ticket = secrets.token_urlsafe(24)
        key = f"cityops:ws_ticket:{ticket}"
        record = json.dumps({"sub": user["sub"], "role": user.get("role"), "audience": audience})
        await redis_async_client.set(key, record, ex=30)
        return {"ticket": ticket, "expires_in": 30, "audience": audience}

    @app.websocket("/ws/live")
    async def websocket_live(ws: WebSocket) -> None:
        # R3 1.6: Reject JWTs in the query string; require a one-time Redis ticket.
        if ws.query_params.get("token"):
            await ws.close(code=1008, reason="JWT in query string is not allowed")
            return
        ticket = ws.query_params.get("ticket")
        if not ticket:
            await ws.close(code=1008, reason="WebSocket ticket required")
            return
        raw = await redis_async_client.getdel(f"cityops:ws_ticket:{ticket}")
        if not raw:
            await ws.close(code=1008, reason="Invalid, expired, or reused ticket")
            return
        meta = json.loads(raw)
        if meta.get("audience") != "staff":
            await ws.close(code=1008, reason="Ticket audience mismatch")
            return
        await ws_manager.connect(ws)
        try:
            while True:
                await ws.receive_text()
        except WebSocketDisconnect:
            ws_manager.disconnect(ws)

    def _active_citizen(
        claims: dict[str, Any] = Depends(get_current_citizen_claims),
        db: Session = Depends(get_db),
    ) -> Citizen:
        citizen = db.get(Citizen, claims["sub"])
        if (
            citizen is None
            or not citizen.is_active
            or int(citizen.token_version or 0) != int(claims.get("tv", -1))
        ):
            raise HTTPException(status_code=401, detail="Invalid or expired citizen session")
        return citizen

    @app.post("/citizen/register", status_code=201)
    def citizen_register(
        payload: dict[str, Any],
        request: Request,
        db: Session = Depends(get_db),
    ) -> dict[str, Any]:
        ip = resolve_client_ip(request)
        if not login_limiter.allow(f"cit_reg:{ip}"):
            raise HTTPException(status_code=429, detail="Too many registration attempts.")
        login_id = str(payload.get("login_id", "")).strip().lower()
        password = str(payload.get("password", ""))
        lang = str(payload.get("preferred_language", "en"))
        if not login_id or len(login_id) < 3:
            raise HTTPException(status_code=422, detail="login_id is required.")
        if len(password) < 10:
            raise HTTPException(status_code=422, detail="Password must be at least 10 characters.")
        if lang not in ("en", "te", "hi"):
            raise HTTPException(status_code=422, detail="preferred_language must be en, te, or hi.")
        if db.query(Citizen).filter(Citizen.login_id == login_id).first() is not None:
            raise HTTPException(status_code=409, detail="Account already exists.")
        citizen = Citizen(
            login_id=login_id,
            password_hash=hash_password(password),
            display_name=(str(payload.get("display_name", "")).strip() or None),
            preferred_language=lang,
            is_active=True,
            token_version=0,
        )
        db.add(citizen)
        db.flush()
        codes = generate_recovery_codes(8)
        for code in codes:
            db.add(CitizenRecoveryCode(citizen_id=citizen.id, code_hash=hash_password(code)))
        db.commit()
        token = create_citizen_token(citizen.id, citizen.login_id, citizen.token_version)
        return {
            "id": citizen.id,
            "login_id": citizen.login_id,
            "preferred_language": citizen.preferred_language,
            "access_token": token,
            "token_type": "bearer",
            "recovery_codes": codes,
        }

    @app.post("/citizen/login")
    def citizen_login(
        payload: dict[str, Any],
        request: Request,
        db: Session = Depends(get_db),
    ) -> dict[str, Any]:
        ip = resolve_client_ip(request)
        if not login_limiter.allow(f"cit_login:{ip}"):
            raise HTTPException(status_code=429, detail="Too many login attempts.")
        login_id = str(payload.get("login_id", "")).strip().lower()
        password = str(payload.get("password", ""))
        generic_err = "Invalid login ID or password."
        citizen = db.query(Citizen).filter(Citizen.login_id == login_id).first()
        if citizen is None or not citizen.is_active:
            raise HTTPException(status_code=401, detail=generic_err)
        now = datetime.now(UTC).replace(tzinfo=None)
        if citizen.locked_until and citizen.locked_until > now:
            raise HTTPException(status_code=429, detail="Account temporarily locked.")
        if not verify_password(password, citizen.password_hash):
            citizen.failed_login_count = int(citizen.failed_login_count or 0) + 1
            if citizen.failed_login_count >= settings.citizen_login_max_failures:
                citizen.locked_until = now + timedelta(minutes=15)
            db.commit()
            raise HTTPException(status_code=401, detail=generic_err)
        citizen.failed_login_count = 0
        citizen.locked_until = None
        citizen.last_login_at = now
        db.commit()
        token = create_citizen_token(citizen.id, citizen.login_id, citizen.token_version)
        return {
            "id": citizen.id,
            "login_id": citizen.login_id,
            "preferred_language": citizen.preferred_language,
            "access_token": token,
            "token_type": "bearer",
        }

    @app.get("/citizen/me")
    def citizen_me(citizen: Citizen = Depends(_active_citizen)) -> dict[str, Any]:
        return {
            "id": citizen.id,
            "login_id": citizen.login_id,
            "display_name": citizen.display_name,
            "preferred_language": citizen.preferred_language,
            "created_at": citizen.created_at.isoformat() if citizen.created_at else None,
        }

    @app.patch("/citizen/me")
    def citizen_update_me(
        payload: dict[str, Any],
        citizen: Citizen = Depends(_active_citizen),
        db: Session = Depends(get_db),
    ) -> dict[str, Any]:
        if "display_name" in payload:
            name = payload.get("display_name")
            citizen.display_name = str(name).strip()[:120] if name is not None else None
        if "preferred_language" in payload:
            lang = str(payload.get("preferred_language", "en")).strip().lower()
            if lang not in {"en", "te", "hi"}:
                raise HTTPException(
                    status_code=422, detail="preferred_language must be en, te, or hi."
                )
            citizen.preferred_language = lang
        db.commit()
        return {
            "id": citizen.id,
            "login_id": citizen.login_id,
            "display_name": citizen.display_name,
            "preferred_language": citizen.preferred_language,
        }

    @app.post("/citizen/change-password")
    def citizen_change_password(
        payload: dict[str, Any],
        citizen: Citizen = Depends(_active_citizen),
        db: Session = Depends(get_db),
    ) -> dict[str, Any]:
        current_pw = str(payload.get("current_password", ""))
        new_pw = str(payload.get("new_password", ""))
        if not verify_password(current_pw, citizen.password_hash):
            raise HTTPException(status_code=401, detail="Current password is incorrect.")
        if len(new_pw) < 10:
            raise HTTPException(status_code=422, detail="New password must be at least 10 characters.")
        citizen.password_hash = hash_password(new_pw)
        citizen.token_version = int(citizen.token_version or 1) + 1
        db.commit()
        token = create_citizen_token(citizen.id, citizen.login_id, citizen.token_version)
        return {"status": "password_changed", "access_token": token, "token_type": "bearer"}

    @app.post("/citizen/recovery-codes/regenerate")
    def citizen_regenerate_recovery_codes(
        payload: dict[str, Any],
        citizen: Citizen = Depends(_active_citizen),
        db: Session = Depends(get_db),
    ) -> dict[str, Any]:
        password = str(payload.get("password", ""))
        if not verify_password(password, citizen.password_hash):
            raise HTTPException(status_code=401, detail="Invalid password.")
        db.query(CitizenRecoveryCode).filter(
            CitizenRecoveryCode.citizen_id == citizen.id
        ).delete()
        raw_codes = generate_recovery_codes(8)
        for code in raw_codes:
            db.add(
                CitizenRecoveryCode(
                    citizen_id=citizen.id,
                    code_hash=hash_password(code),
                )
            )
        db.commit()
        return {"recovery_codes": raw_codes}

    @app.post("/citizen/password-reset")
    def citizen_password_reset(
        payload: dict[str, Any],
        db: Session = Depends(get_db),
    ) -> dict[str, Any]:
        login_id = str(payload.get("login_id", "")).strip().lower()
        recovery_code = str(payload.get("recovery_code", "")).strip().upper()
        new_pw = str(payload.get("new_password", ""))
        generic_err = "Invalid login or recovery code."
        if len(new_pw) < 10:
            raise HTTPException(status_code=422, detail="New password must be at least 10 characters.")
        citizen = db.query(Citizen).filter(Citizen.login_id == login_id).first()
        if citizen is None or not citizen.is_active:
            raise HTTPException(status_code=401, detail=generic_err)
        unused_codes = (
            db.query(CitizenRecoveryCode)
            .filter(
                CitizenRecoveryCode.citizen_id == citizen.id,
                CitizenRecoveryCode.used_at.is_(None),
            )
            .all()
        )
        matched: CitizenRecoveryCode | None = None
        for row in unused_codes:
            if verify_password(recovery_code, row.code_hash):
                matched = row
                break
        if matched is None:
            raise HTTPException(status_code=401, detail=generic_err)
        matched.used_at = datetime.now(UTC).replace(tzinfo=None)
        db.flush()
        citizen.password_hash = hash_password(new_pw)
        citizen.failed_login_count = 0
        citizen.locked_until = None
        citizen.token_version = int(citizen.token_version or 1) + 1
        # Issue fresh recovery codes and invalidate old unused ones
        db.query(CitizenRecoveryCode).filter(
            CitizenRecoveryCode.citizen_id == citizen.id,
            CitizenRecoveryCode.used_at.is_(None),
        ).delete()
        new_codes = generate_recovery_codes(8)
        for code in new_codes:
            db.add(CitizenRecoveryCode(citizen_id=citizen.id, code_hash=hash_password(code)))
        db.commit()
        return {"status": "password_reset", "recovery_codes": new_codes}

    @app.post("/citizen/complaints", status_code=202)
    def citizen_create_complaint(
        payload: dict[str, Any],
        citizen: Citizen = Depends(_active_citizen),
        db: Session = Depends(get_db),
    ) -> dict[str, Any]:
        text_val = str(payload.get("text", "")).strip()
        if len(text_val) < 10 or len(text_val) > 2000:
            raise HTTPException(status_code=422, detail="text must be 10-2000 characters.")
        try:
            lat = float(payload["latitude"])
            lon = float(payload["longitude"])
        except (KeyError, ValueError, TypeError) as exc:
            raise HTTPException(status_code=422, detail="latitude and longitude required.") from exc
        if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
            raise HTTPException(status_code=422, detail="Coordinates out of range.")
        day_ago = datetime.now(UTC).replace(tzinfo=None) - timedelta(days=1)
        today_count = (
            db.query(CitizenComplaint)
            .filter(
                CitizenComplaint.citizen_id == citizen.id,
                CitizenComplaint.created_at >= day_ago,
            )
            .count()
        )
        if today_count >= settings.citizen_max_complaints_per_day:
            raise HTTPException(status_code=429, detail="Daily complaint limit reached.")
        tracking_code = generate_tracking_code(12)
        cc = CitizenComplaint(
            citizen_id=citizen.id,
            tracking_code=tracking_code,
            text=text_val,
            latitude=lat,
            longitude=lon,
            language_hint=payload.get("language_hint"),
            status="queued",
        )
        db.add(cc)
        db.flush()
        msg = {
            "message_id": cc.id,
            "tracking_code": tracking_code,
            "citizen_id": citizen.id,
            "complaint": {
                "text": text_val,
                "latitude": lat,
                "longitude": lon,
                "source": "web_portal",
                "language_hint": payload.get("language_hint"),
            },
        }
        try:
            if hasattr(broker, "publish_confirmed"):
                broker.publish_confirmed(settings.kafka_topic_complaints_raw, msg)
            else:
                broker.publish(settings.kafka_topic_complaints_raw, msg)
        except DeliveryError as exc:
            db.rollback()
            raise HTTPException(
                status_code=503,
                detail="Message broker unavailable; complaint not queued.",
                headers={"Retry-After": "5"},
            ) from exc
        db.add(
            CitizenNotification(
                citizen_id=citizen.id,
                source_event_id=f"received:{cc.id}",
                type="received",
                params={"tracking_code": tracking_code},
            )
        )
        db.commit()
        return {
            "id": cc.id,
            "tracking_code": tracking_code,
            "status": cc.status,
            "created_at": cc.created_at.isoformat(),
        }

    def _citizen_stage(incident_status: str | None) -> str:
        mapping = {
            "open": "Received",
            "new": "Received",
            "in_review": "Under review",
            "dispatched": "Dispatched",
            "assigned": "Assigned",
            "in_progress": "In progress",
            "resolved": "Resolved",
            "closed": "Closed",
            "reopened": "Reopened",
            "rejected": "Under review",
        }
        if not incident_status:
            return "Queued"
        return mapping.get(incident_status, incident_status.replace("_", " ").title())

    def _link_citizen_complaint(
        db: Session,
        *,
        ingestion_id: str | None,
        ticket_id: str,
        incident_id: str,
        department: str | None,
    ) -> None:
        if not ingestion_id:
            return
        cc = db.query(CitizenComplaint).filter(CitizenComplaint.id == ingestion_id).first()
        if cc is None:
            return
        cc.ticket_id = ticket_id
        cc.status = "processed"
        src_evt = f"linked:{cc.id}"
        exists = (
            db.query(CitizenNotification)
            .filter(CitizenNotification.source_event_id == src_evt)
            .first()
        )
        if exists is None:
            db.add(
                CitizenNotification(
                    citizen_id=cc.citizen_id,
                    ticket_id=ticket_id,
                    incident_id=incident_id,
                    source_event_id=src_evt,
                    type="processed",
                    params={
                        "tracking_code": cc.tracking_code,
                        "stage": "Received",
                        "department": department,
                    },
                )
            )

    def _enrich_citizen_complaint(
        db: Session,
        row: CitizenComplaint,
        *,
        include_detail: bool = False,
    ) -> dict[str, Any]:
        stage = "Queued" if row.status == "queued" else "Received"
        department: str | None = None
        eta_at: str | None = None
        resolution_note: str | None = None
        incident_status: str | None = None
        timeline: list[dict[str, Any]] = []
        if row.ticket_id:
            ticket = db.query(Ticket).filter(Ticket.ticket_id == row.ticket_id).first()
            if ticket is not None:
                department = ticket.department
                inc = (
                    db.query(Incident)
                    .filter(Incident.incident_id == ticket.incident_id)
                    .first()
                )
                if inc is not None:
                    incident_status = inc.status
                    stage = _citizen_stage(inc.status)
                    department = inc.department or department
                    eta_at = inc.eta_at.isoformat() if inc.eta_at else None
                    resolution_note = inc.resolution_note
                    if include_detail:
                        events = (
                            db.query(IncidentEvent)
                            .filter(IncidentEvent.incident_id == inc.incident_id)
                            .order_by(IncidentEvent.created_at.asc())
                            .all()
                        )
                        timeline = [
                            {
                                "stage": _citizen_stage(e.to_status),
                                "event_type": e.event_type,
                                "note": e.note,
                                "created_at": e.created_at.isoformat() if e.created_at else None,
                            }
                            for e in events
                        ]
        data: dict[str, Any] = {
            "id": row.id,
            "tracking_code": row.tracking_code,
            "status": row.status,
            "incident_status": incident_status,
            "stage": stage,
            "department": department,
            "eta_at": eta_at,
            "resolution_note": resolution_note,
            "ticket_id": row.ticket_id,
            "created_at": row.created_at.isoformat(),
        }
        if include_detail:
            data.update(
                {
                    "text": row.text,
                    "latitude": row.latitude,
                    "longitude": row.longitude,
                    "language_hint": row.language_hint,
                    "timeline": timeline,
                }
            )
        return data

    @app.get("/citizen/complaints")
    def citizen_list_complaints(
        citizen: Citizen = Depends(_active_citizen),
        db: Session = Depends(get_db),
    ) -> list[dict[str, Any]]:
        rows = (
            db.query(CitizenComplaint)
            .filter(CitizenComplaint.citizen_id == citizen.id)
            .order_by(CitizenComplaint.created_at.desc())
            .all()
        )
        return [_enrich_citizen_complaint(db, r) for r in rows]

    @app.get("/citizen/complaints/{complaint_id}")
    def citizen_get_complaint(
        complaint_id: str,
        citizen: Citizen = Depends(_active_citizen),
        db: Session = Depends(get_db),
    ) -> dict[str, Any]:
        row = (
            db.query(CitizenComplaint)
            .filter(
                CitizenComplaint.id == complaint_id,
                CitizenComplaint.citizen_id == citizen.id,
            )
            .first()
        )
        if row is None:
            raise HTTPException(status_code=404, detail="Complaint not found")
        return _enrich_citizen_complaint(db, row, include_detail=True)

    @app.post("/citizen/complaints/{complaint_id}/confirm")
    def citizen_confirm_complaint(
        complaint_id: str,
        payload: dict[str, Any],
        citizen: Citizen = Depends(_active_citizen),
        db: Session = Depends(get_db),
    ) -> dict[str, Any]:
        row = (
            db.query(CitizenComplaint)
            .filter(
                CitizenComplaint.id == complaint_id,
                CitizenComplaint.citizen_id == citizen.id,
            )
            .first()
        )
        if row is None:
            raise HTTPException(status_code=404, detail="Complaint not found")
        if not row.ticket_id:
            raise HTTPException(status_code=409, detail="Complaint has not been processed yet.")
        ticket = db.query(Ticket).filter(Ticket.ticket_id == row.ticket_id).first()
        if ticket is None:
            raise HTTPException(status_code=404, detail="Linked ticket not found.")
        inc = db.query(Incident).filter(Incident.incident_id == ticket.incident_id).first()
        if inc is None:
            raise HTTPException(status_code=404, detail="Linked incident not found.")
        resolved = bool(payload.get("resolved", True))
        comment = str(payload.get("comment", "")).strip()[:1000] or None
        if resolved:
            if inc.status == "resolved":
                _transition_incident(
                    db,
                    inc,
                    to_status="closed",
                    actor=f"citizen:{citizen.id[:8]}",
                    event_type="citizen_confirmed_closed",
                    note=comment or "Citizen confirmed issue resolved.",
                )
            else:
                db.add(
                    IncidentEvent(
                        incident_id=inc.incident_id,
                        event_type="citizen_confirmed",
                        actor=f"citizen:{citizen.id[:8]}",
                        from_status=inc.status,
                        to_status=inc.status,
                        note=comment or "Citizen confirmed resolution.",
                    )
                )
        else:
            _transition_incident(
                db,
                inc,
                to_status="reopened",
                actor=f"citizen:{citizen.id[:8]}",
                event_type="citizen_reopened",
                note=comment or "Citizen reported issue is not resolved.",
            )
        db.commit()
        return {"status": "ok", "incident_status": inc.status, "stage": _citizen_stage(inc.status)}

    @app.post("/citizen/complaints/{complaint_id}/comments")
    def citizen_add_comment(
        complaint_id: str,
        payload: dict[str, Any],
        citizen: Citizen = Depends(_active_citizen),
        db: Session = Depends(get_db),
    ) -> dict[str, Any]:
        text_val = str(payload.get("text", "")).strip()
        if not text_val or len(text_val) > 1000:
            raise HTTPException(status_code=422, detail="Comment must be 1-1000 characters.")
        row = (
            db.query(CitizenComplaint)
            .filter(
                CitizenComplaint.id == complaint_id,
                CitizenComplaint.citizen_id == citizen.id,
            )
            .first()
        )
        if row is None:
            raise HTTPException(status_code=404, detail="Complaint not found")
        if not row.ticket_id:
            raise HTTPException(status_code=409, detail="Complaint is still queued; please wait.")
        ticket = db.query(Ticket).filter(Ticket.ticket_id == row.ticket_id).first()
        if ticket is None:
            raise HTTPException(status_code=404, detail="Linked ticket not found.")
        inc = db.query(Incident).filter(Incident.incident_id == ticket.incident_id).first()
        if inc is None:
            raise HTTPException(status_code=404, detail="Linked incident not found.")
        db.add(
            IncidentEvent(
                incident_id=inc.incident_id,
                event_type="citizen_comment",
                actor=f"citizen:{citizen.id[:8]}",
                from_status=inc.status,
                to_status=inc.status,
                note=text_val,
            )
        )
        db.commit()
        return {"status": "comment_added"}

    @app.post("/citizen/complaints/{complaint_id}/withdraw")
    def citizen_withdraw_complaint(
        complaint_id: str,
        citizen: Citizen = Depends(_active_citizen),
        db: Session = Depends(get_db),
    ) -> dict[str, Any]:
        row = (
            db.query(CitizenComplaint)
            .filter(
                CitizenComplaint.id == complaint_id,
                CitizenComplaint.citizen_id == citizen.id,
            )
            .first()
        )
        if row is None:
            raise HTTPException(status_code=404, detail="Complaint not found")
        if row.ticket_id:
            ticket = db.query(Ticket).filter(Ticket.ticket_id == row.ticket_id).first()
            if ticket is not None:
                inc = db.query(Incident).filter(Incident.incident_id == ticket.incident_id).first()
                if inc is not None and inc.status in {
                    "dispatched",
                    "assigned",
                    "in_progress",
                    "resolved",
                    "closed",
                }:
                    raise HTTPException(
                        status_code=409,
                        detail="Cannot withdraw a complaint after it has been dispatched.",
                    )
                ticket.status = "withdrawn"
                if inc is not None:
                    db.add(
                        IncidentEvent(
                            incident_id=inc.incident_id,
                            event_type="complaint_withdrawn",
                            actor=f"citizen:{citizen.id[:8]}",
                            from_status=inc.status,
                            to_status=inc.status,
                            note=f"Complaint {row.tracking_code} withdrawn by citizen.",
                        )
                    )
        row.status = "withdrawn"
        db.add(
            CitizenNotification(
                citizen_id=citizen.id,
                ticket_id=row.ticket_id,
                source_event_id=f"withdrawn:{row.id}",
                type="complaint_withdrawn",
                params={"tracking_code": row.tracking_code, "stage": "Withdrawn"},
            )
        )
        db.commit()
        return {"status": "withdrawn"}

    @app.post("/citizen/ws-ticket")
    async def citizen_ws_ticket(citizen: Citizen = Depends(_active_citizen)) -> dict[str, Any]:
        import secrets

        ticket = secrets.token_urlsafe(24)
        key = f"cityops:ws_ticket:{ticket}"
        record = json.dumps({"sub": citizen.id, "audience": "citizen"})
        await redis_async_client.set(key, record, ex=30)
        return {"ticket": ticket, "expires_in": 30, "audience": "citizen"}

    @app.websocket("/ws/citizen")
    async def ws_citizen(ws: WebSocket) -> None:
        ticket = ws.query_params.get("ticket")
        if not ticket:
            await ws.close(code=1008, reason="Missing WebSocket ticket")
            return
        raw = await redis_async_client.getdel(f"cityops:ws_ticket:{ticket}")
        if not raw:
            await ws.close(code=1008, reason="Invalid, expired, or reused ticket")
            return
        meta = json.loads(raw)
        if meta.get("audience") != "citizen":
            await ws.close(code=1008, reason="Wrong ticket audience")
            return
        await ws.accept()
        try:
            while True:
                await ws.receive_text()
        except WebSocketDisconnect:
            return

    @app.get("/citizen/notifications")
    def citizen_list_notifications(
        unread: bool = False,
        limit: int = Query(default=50, ge=1, le=200),
        citizen: Citizen = Depends(_active_citizen),
        db: Session = Depends(get_db),
    ) -> list[dict[str, Any]]:
        q = db.query(CitizenNotification).filter(CitizenNotification.citizen_id == citizen.id)
        if unread:
            q = q.filter(CitizenNotification.read_at.is_(None))
        rows = q.order_by(CitizenNotification.created_at.desc()).limit(limit).all()
        return [
            {
                "id": n.id,
                "type": n.type,
                "params": n.params,
                "ticket_id": n.ticket_id,
                "incident_id": n.incident_id,
                "read_at": n.read_at.isoformat() if n.read_at else None,
                "created_at": n.created_at.isoformat(),
            }
            for n in rows
        ]

    @app.get("/citizen/notifications/unread-count")
    def citizen_unread_count(
        citizen: Citizen = Depends(_active_citizen),
        db: Session = Depends(get_db),
    ) -> dict[str, int]:
        count = (
            db.query(CitizenNotification)
            .filter(
                CitizenNotification.citizen_id == citizen.id,
                CitizenNotification.read_at.is_(None),
            )
            .count()
        )
        return {"unread_count": count}

    @app.post("/citizen/notifications/{notif_id}/read")
    def citizen_mark_read(
        notif_id: str,
        citizen: Citizen = Depends(_active_citizen),
        db: Session = Depends(get_db),
    ) -> dict[str, str]:
        notif = (
            db.query(CitizenNotification)
            .filter(
                CitizenNotification.id == notif_id,
                CitizenNotification.citizen_id == citizen.id,
            )
            .first()
        )
        if notif is None:
            raise HTTPException(status_code=404, detail="Notification not found")
        if notif.read_at is None:
            notif.read_at = datetime.now(UTC).replace(tzinfo=None)
            db.commit()
        return {"status": "read"}

    @app.post("/citizen/notifications/read-all")
    def citizen_mark_all_read(
        citizen: Citizen = Depends(_active_citizen),
        db: Session = Depends(get_db),
    ) -> dict[str, str]:
        now = datetime.now(UTC).replace(tzinfo=None)
        (
            db.query(CitizenNotification)
            .filter(
                CitizenNotification.citizen_id == citizen.id,
                CitizenNotification.read_at.is_(None),
            )
            .update({CitizenNotification.read_at: now})
        )
        db.commit()
        return {"status": "ok"}

    @app.get("/citizen/me/export")
    def citizen_export(
        citizen: Citizen = Depends(_active_citizen),
        db: Session = Depends(get_db),
    ) -> dict[str, Any]:
        complaints = (
            db.query(CitizenComplaint)
            .filter(CitizenComplaint.citizen_id == citizen.id)
            .all()
        )
        notifs = (
            db.query(CitizenNotification)
            .filter(CitizenNotification.citizen_id == citizen.id)
            .all()
        )
        return {
            "account": {
                "id": citizen.id,
                "login_id": citizen.login_id,
                "display_name": citizen.display_name,
                "preferred_language": citizen.preferred_language,
            },
            "complaints": [
                {
                    "id": c.id,
                    "tracking_code": c.tracking_code,
                    "status": c.status,
                    "created_at": c.created_at.isoformat(),
                }
                for c in complaints
            ],
            "notifications": [
                {
                    "id": n.id,
                    "type": n.type,
                    "params": n.params,
                    "created_at": n.created_at.isoformat(),
                }
                for n in notifs
            ],
        }

    @app.delete("/citizen/me")
    def citizen_delete_account(
        payload: dict[str, Any],
        citizen: Citizen = Depends(_active_citizen),
        db: Session = Depends(get_db),
    ) -> dict[str, str]:
        password = str(payload.get("password", ""))
        if not verify_password(password, citizen.password_hash):
            raise HTTPException(status_code=401, detail="Invalid password.")
        db.query(CitizenRecoveryCode).filter(
            CitizenRecoveryCode.citizen_id == citizen.id
        ).delete()
        db.query(CitizenNotification).filter(
            CitizenNotification.citizen_id == citizen.id
        ).delete()
        db.query(CitizenComplaint).filter(
            CitizenComplaint.citizen_id == citizen.id
        ).update({CitizenComplaint.citizen_id: None})
        db.delete(citizen)
        db.commit()
        return {"status": "deleted"}

    def _record_audit(
        db: Session,
        *,
        actor: str,
        action: str,
        target_type: str,
        target_id: str | None = None,
        diff: dict[str, Any] | None = None,
        request: Request | None = None,
    ) -> None:
        db.add(
            AuditEvent(
                actor=actor,
                action=action,
                target_type=target_type,
                target_id=target_id,
                diff=diff or {},
                ip=resolve_client_ip(request) if request is not None else None,
                user_agent=(
                    request.headers.get("user-agent", "")[:255]
                    if request is not None
                    else None
                ),
            )
        )

    @app.get("/admin/users")
    def admin_list_users(
        user: dict[str, Any] = Depends(require_roles("Admin")),
        db: Session = Depends(get_db),
    ) -> list[dict[str, Any]]:
        rows = db.query(User).order_by(User.created_at.desc()).all()
        return [
            {
                "email": u.email,
                "full_name": u.full_name,
                "role": u.role,
                "department": u.department,
                "is_active": u.is_active,
                "pending_approval": bool(u.pending_approval),
                "created_at": u.created_at.isoformat() if u.created_at else None,
            }
            for u in rows
        ]

    @app.get("/admin/users/pending")
    def admin_list_pending_users(
        user: dict[str, Any] = Depends(require_roles("Admin")),
        db: Session = Depends(get_db),
    ) -> list[dict[str, Any]]:
        rows = (
            db.query(User)
            .filter(User.pending_approval.is_(True))
            .order_by(User.created_at.asc())
            .all()
        )
        return [
            {
                "email": u.email,
                "full_name": u.full_name or u.email,
                "role": u.role,
                "department": u.department,
                "created_at": u.created_at.isoformat() if u.created_at else None,
            }
            for u in rows
        ]

    @app.post("/admin/users/{email}/approve")
    def admin_approve_user(
        email: str,
        request: Request,
        user: dict[str, Any] = Depends(require_roles("Admin")),
        db: Session = Depends(get_db),
    ) -> dict[str, Any]:
        target_email = email.strip().lower()
        target = db.get(User, target_email)
        if target is None or not target.pending_approval:
            raise HTTPException(status_code=404, detail="Pending signup request not found.")
        target.is_active = True
        target.pending_approval = False
        _record_audit(
            db,
            actor=user["sub"],
            action="user_approved",
            target_type="user",
            target_id=target_email,
            diff={"full_name": target.full_name, "role": target.role, "department": target.department},
            request=request,
        )
        db.commit()
        return {"email": target.email, "full_name": target.full_name, "role": target.role, "status": "approved"}

    @app.post("/admin/users/{email}/reject")
    def admin_reject_user(
        email: str,
        request: Request,
        user: dict[str, Any] = Depends(require_roles("Admin")),
        db: Session = Depends(get_db),
    ) -> dict[str, Any]:
        target_email = email.strip().lower()
        target = db.get(User, target_email)
        if target is None or not target.pending_approval:
            raise HTTPException(status_code=404, detail="Pending signup request not found.")
        full_name = target.full_name
        role = target.role
        db.delete(target)
        _record_audit(
            db,
            actor=user["sub"],
            action="user_rejected",
            target_type="user",
            target_id=target_email,
            diff={"full_name": full_name, "role": role},
            request=request,
        )
        db.commit()
        return {"email": target_email, "status": "rejected"}

    @app.post("/admin/users", status_code=201)
    def admin_create_user(
        payload: dict[str, Any],
        request: Request,
        user: dict[str, Any] = Depends(require_roles("Admin")),
        db: Session = Depends(get_db),
    ) -> dict[str, Any]:
        email = str(payload.get("email", "")).strip().lower()
        role = str(payload.get("role", ""))
        password = str(payload.get("password", ""))
        department = payload.get("department")
        if not email or "@" not in email:
            raise HTTPException(status_code=422, detail="Valid email is required.")
        if role not in ROLES:
            raise HTTPException(status_code=422, detail=f"role must be one of {ROLES}.")
        if len(password) < MIN_PASSWORD_LENGTH:
            raise HTTPException(
                status_code=422,
                detail=f"Password must be at least {MIN_PASSWORD_LENGTH} characters.",
            )
        if db.get(User, email) is not None:
            raise HTTPException(status_code=409, detail="User already exists.")
        new_user = User(
            email=email,
            role=role,
            department=department,
            password_hash=hash_password(password),
            is_active=True,
        )
        db.add(new_user)
        _record_audit(
            db,
            actor=user["sub"],
            action="user_created",
            target_type="user",
            target_id=email,
            diff={"role": role, "department": department},
            request=request,
        )
        db.commit()
        return {"email": email, "role": role, "department": department, "is_active": True}

    @app.patch("/admin/users/{email}")
    def admin_update_user(
        email: str,
        payload: dict[str, Any],
        request: Request,
        user: dict[str, Any] = Depends(require_roles("Admin")),
        db: Session = Depends(get_db),
    ) -> dict[str, Any]:
        target_email = email.strip().lower()
        target = db.get(User, target_email)
        if target is None:
            raise HTTPException(status_code=404, detail="User not found")
        new_role = payload.get("role")
        new_active = payload.get("is_active")
        if new_role is not None:
            if new_role not in ROLES:
                raise HTTPException(status_code=422, detail=f"role must be one of {ROLES}.")
            if target_email == user["sub"] and new_role != target.role:
                raise HTTPException(status_code=400, detail="Cannot change your own role.")
        if (
            target.role == "Admin"
            and target.is_active
            and (new_role not in (None, "Admin") or new_active is False)
        ):
            active_admins = (
                db.query(User)
                .filter(User.role == "Admin", User.is_active.is_(True))
                .count()
            )
            if active_admins <= 1:
                raise HTTPException(
                    status_code=400,
                    detail="Cannot deactivate or demote the last active Admin.",
                )
        before = {"role": target.role, "department": target.department, "is_active": target.is_active}
        if new_role is not None:
            target.role = new_role
        if "department" in payload:
            target.department = payload["department"]
        if new_active is not None:
            target.is_active = bool(new_active)
        after = {"role": target.role, "department": target.department, "is_active": target.is_active}
        _record_audit(
            db,
            actor=user["sub"],
            action="user_updated",
            target_type="user",
            target_id=target_email,
            diff={"before": before, "after": after},
            request=request,
        )
        db.commit()
        return {"email": target.email, **after}

    @app.get("/admin/audit")
    def admin_list_audit(
        action: str | None = None,
        limit: int = Query(default=200, ge=1, le=1000),
        user: dict[str, Any] = Depends(require_roles("Admin")),
        db: Session = Depends(get_db),
    ) -> list[dict[str, Any]]:
        q = db.query(AuditEvent)
        if action:
            q = q.filter(AuditEvent.action == action)
        rows = q.order_by(AuditEvent.created_at.desc()).limit(limit).all()
        return [
            {
                "id": e.id,
                "actor": e.actor,
                "action": e.action,
                "target_type": e.target_type,
                "target_id": e.target_id,
                "diff": e.diff,
                "ip": e.ip,
                "created_at": e.created_at.isoformat(),
            }
            for e in rows
        ]

    @app.get("/admin/audit/export")
    def admin_export_audit_csv(
        request: Request,
        user: dict[str, Any] = Depends(require_roles("Admin")),
        db: Session = Depends(get_db),
    ) -> Response:
        import csv
        import io

        _record_audit(
            db,
            actor=user["sub"],
            action="audit_exported",
            target_type="audit_events",
            request=request,
        )
        db.commit()
        rows = db.query(AuditEvent).order_by(AuditEvent.created_at.desc()).limit(5000).all()
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["id", "created_at", "actor", "action", "target_type", "target_id", "ip", "diff"])
        for e in rows:
            writer.writerow(
                [
                    _csv_safe(e.id),
                    _csv_safe(e.created_at.isoformat()),
                    _csv_safe(e.actor),
                    _csv_safe(e.action),
                    _csv_safe(e.target_type),
                    _csv_safe(e.target_id),
                    _csv_safe(e.ip),
                    _csv_safe(json.dumps(e.diff, ensure_ascii=False)),
                ]
            )
        return Response(
            content=buf.getvalue(),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="audit_events.csv"'},
        )

    return app
