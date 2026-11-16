"""Tables for accounts, Projects and membership (ICU-VIS-001 §13, data model).

Science tables (regions, datasets, pipelines, results, ...) are added by later migrations.
"""

from datetime import datetime
from enum import StrEnum

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    event,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from icurus.core.ids import short_id
from icurus.db.base import Base, Timestamped, now


class Role(StrEnum):
    owner = "owner"
    editor = "editor"
    viewer = "viewer"


RANK = {Role.viewer: 0, Role.editor: 1, Role.owner: 2}


class User(Timestamped, Base):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(String(16), primary_key=True, default=lambda: short_id("u"))
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(120))
    password_hash: Mapped[str | None] = mapped_column(String(200))
    google_sub: Mapped[str | None] = mapped_column(String(64), unique=True)
    email_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    avatar_url: Mapped[str | None] = mapped_column(String(500))
    # onboarding answers (AU-02.c): wording depth and the order of example questions, never limits
    profile_role: Mapped[str | None] = mapped_column(String(60))
    themes: Mapped[list[str]] = mapped_column(JSON, default=list)
    affiliation: Mapped[str | None] = mapped_column(String(200))
    #: per-event email preferences (ICU-IA-001 §13); missing keys use the defaults
    prefs: Mapped[dict] = mapped_column(JSON, default=dict)
    password_set_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    @property
    def initials(self) -> str:
        parts = [p for p in self.name.split() if p]
        return ("".join(p[0] for p in parts[:2]) or self.email[0]).upper()


class Session(Timestamped, Base):
    __tablename__ = "sessions"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)  # sha256 of the token
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    client: Mapped[str] = mapped_column(String(20), default="web")  # web | desktop
    user_agent: Mapped[str | None] = mapped_column(String(300))
    last_active: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    user: Mapped[User] = relationship(lazy="joined")


class EmailToken(Timestamped, Base):
    """One-time links: verify email, sign in by link, reset password, desktop sign-in hand-off."""

    __tablename__ = "email_tokens"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)  # sha256 of the token
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    purpose: Mapped[str] = mapped_column(String(20))  # verify | magic | reset | handoff
    next: Mapped[str | None] = mapped_column(String(500))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Project(Timestamped, Base):
    __tablename__ = "projects"
    id: Mapped[str] = mapped_column(String(16), primary_key=True, default=lambda: short_id("p"))
    name: Mapped[str] = mapped_column(String(80))
    description: Mapped[str] = mapped_column(Text, default="")
    theme: Mapped[str | None] = mapped_column(String(20))
    #: the research subdomain within the theme, in the owner's words
    subdomain: Mapped[str | None] = mapped_column(String(80))
    #: the owner's own reference for this Project, for example a grant or study number
    ref: Mapped[str | None] = mapped_column(String(40))
    demo: Mapped[bool] = mapped_column(Boolean, default=False)
    #: set on the one hidden Project that stores the Regions, uploads and land Results of this
    #: user's independent chats. It is never listed and cannot be shared.
    personal_owner_id: Mapped[str | None] = mapped_column(String(16), unique=True)
    settings: Mapped[dict] = mapped_column(JSON, default=dict)
    last_activity: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    memberships: Mapped[list["Membership"]] = relationship(back_populates="project", lazy="selectin", cascade="all, delete-orphan")

    @property
    def personal(self) -> bool:
        return self.personal_owner_id is not None

    @property
    def scope(self) -> str | None:
        """The `project_id` of conversations in this Project: NULL for independent chats."""
        return None if self.personal else self.id


class Membership(Timestamped, Base):
    __tablename__ = "memberships"
    __table_args__ = (UniqueConstraint("project_id", "user_id"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    role: Mapped[Role] = mapped_column(Enum(Role, name="role"))
    project: Mapped[Project] = relationship(back_populates="memberships", lazy="joined")
    user: Mapped[User] = relationship(lazy="joined")


def project_load():
    """Load options for a Project with its members: relationships never lazy-load in async code."""
    from sqlalchemy.orm import selectinload

    return [selectinload(Project.memberships).joinedload(Membership.user)]


def membership_load():
    from sqlalchemy.orm import joinedload

    return [joinedload(Membership.project).selectinload(Project.memberships).joinedload(Membership.user), joinedload(Membership.user)]


class Invitation(Timestamped, Base):
    """Signed, single-use, expiring, bound to one email (D-7)."""

    __tablename__ = "invitations"
    id: Mapped[str] = mapped_column(String(16), primary_key=True, default=lambda: short_id("i"))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    inviter_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    email: Mapped[str] = mapped_column(String(320), index=True)
    role: Mapped[Role] = mapped_column(Enum(Role, name="role"))
    status: Mapped[str] = mapped_column(String(10), default="pending")  # pending | accepted | expired | revoked | declined
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    project: Mapped[Project] = relationship(lazy="joined")
    inviter: Mapped[User] = relationship(lazy="joined")


class AccessRequest(Timestamped, Base):
    __tablename__ = "access_requests"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    message: Mapped[str] = mapped_column(Text, default="")
    via: Mapped[str | None] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(String(10), default="open")


class AuditEvent(Base):
    """Append-only (R-17): the application never updates or deletes rows of this table."""

    __tablename__ = "audit_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, index=True)
    project_id: Mapped[str | None] = mapped_column(String(16), index=True)
    actor_id: Mapped[str | None] = mapped_column(String(16))
    action: Mapped[str] = mapped_column(String(60))
    target: Mapped[str | None] = mapped_column(String(120))
    detail: Mapped[dict] = mapped_column(JSON, default=dict)
    trace_id: Mapped[str | None] = mapped_column(String(32))


class Notification(Timestamped, Base):
    """In-app notifications (ICU-IA-001 §13). `link` opens the exact state."""

    __tablename__ = "notifications"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(40))
    project_id: Mapped[str | None] = mapped_column(String(16))
    text: Mapped[str] = mapped_column(Text)
    link: Mapped[str] = mapped_column(String(500))
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    #: what the notification is about, for grouping within ten minutes (AC-02.a)
    target: Mapped[str | None] = mapped_column(String(80))
    count: Mapped[int] = mapped_column(Integer, default=1)


# ---------- science (ICU-VIS-001 §6) ----------


class Region(Timestamped, Base):
    __tablename__ = "regions"
    id: Mapped[str] = mapped_column(String(16), primary_key=True, default=lambda: short_id("g", 6))
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    # GeoJSON geometry in WGS84; areas are geodesic (CC-8). PostGIS is not required.
    geometry: Mapped[dict] = mapped_column(JSON)
    bbox: Mapped[list[float]] = mapped_column(JSON)
    area_km2: Mapped[float]
    source: Mapped[str] = mapped_column(String(20))  # drawn | uploaded | place | buffer
    source_detail: Mapped[str] = mapped_column(String(300), default="")
    parent_id: Mapped[str | None] = mapped_column(String(16))
    created_by: Mapped[str | None] = mapped_column(String(16))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Pipeline(Timestamped, Base):
    """A versioned graph of Tool steps. Editing an executed Pipeline creates a new version (R-1)."""

    __tablename__ = "pipelines"
    id: Mapped[str] = mapped_column(String(24), primary_key=True)  # "<lineage>.v<n>"
    lineage: Mapped[str] = mapped_column(String(16), index=True)
    version: Mapped[int] = mapped_column(Integer)
    parent_id: Mapped[str | None] = mapped_column(String(24))
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(10), default="draft")  # draft | approved | executed
    spec: Mapped[dict] = mapped_column(JSON)
    plan: Mapped[dict] = mapped_column(JSON, default=dict)
    author_id: Mapped[str | None] = mapped_column(String(16))
    thread_id: Mapped[str | None] = mapped_column(String(16))


class Result(Timestamped, Base):
    """One run's output. A complete Result is immutable (R-1)."""

    __tablename__ = "results"
    id: Mapped[str] = mapped_column(String(24), primary_key=True)  # "<lineage>.v<n>", e.g. r9.v2
    lineage: Mapped[str] = mapped_column(String(16), index=True)
    version: Mapped[int] = mapped_column(Integer)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    pipeline_id: Mapped[str] = mapped_column(String(24))
    region_id: Mapped[str | None] = mapped_column(String(16))
    title: Mapped[str] = mapped_column(String(160))
    theme: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(12), default="queued")  # queued | running | checking | complete | failed | cancelled
    grade: Mapped[str | None] = mapped_column(String(1))
    values: Mapped[dict] = mapped_column(JSON, default=dict)
    checks: Mapped[list] = mapped_column(JSON, default=list)
    reasons: Mapped[dict] = mapped_column(JSON, default=dict)
    evidence: Mapped[dict] = mapped_column(JSON, default=dict)
    outputs: Mapped[dict] = mapped_column(JSON, default=dict)
    execution: Mapped[dict] = mapped_column(JSON, default=dict)
    error: Mapped[dict | None] = mapped_column(JSON)
    author_id: Mapped[str | None] = mapped_column(String(16))
    thread_id: Mapped[str | None] = mapped_column(String(16))
    demo: Mapped[bool] = mapped_column(Boolean, default=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    #: the research answer this land run belongs to; a land Result is then listed through it
    answer_id: Mapped[str | None] = mapped_column(String(16), index=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    execution_mode: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="real",
        server_default="real",
     )


class Job(Timestamped, Base):
    __tablename__ = "jobs"
    id: Mapped[str] = mapped_column(String(16), primary_key=True, default=lambda: short_id("j"))
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    result_id: Mapped[str | None] = mapped_column(String(24), index=True)
    kind: Mapped[str] = mapped_column(String(20), default="run")
    title: Mapped[str] = mapped_column(String(160))
    status: Mapped[str] = mapped_column(String(12), default="queued")
    progress: Mapped[float] = mapped_column(default=0.0)
    log: Mapped[list] = mapped_column(JSON, default=list)
    created_by: Mapped[str | None] = mapped_column(String(16))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Layer(Timestamped, Base):
    """Anything on the globe. Style is shared with the Project (IA-P7); visibility is personal (URL)."""

    __tablename__ = "layers"
    id: Mapped[str] = mapped_column(String(16), primary_key=True, default=lambda: short_id("l", 6))
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(160))
    kind: Mapped[str] = mapped_column(String(12))  # result | catalogue | dataset | mask
    source: Mapped[str] = mapped_column(String(200))  # result id, collection id, dataset id
    object_key: Mapped[str | None] = mapped_column(String(300))
    style: Mapped[dict] = mapped_column(JSON, default=dict)
    time: Mapped[str | None] = mapped_column(String(60))
    order: Mapped[int] = mapped_column(Integer, default=0)


# ---------- conversation (ICU-VIS-001 §15.2) ----------


class Thread(Timestamped, Base):
    """An AI conversation. Private by default; shared Threads are the Project's group discussion (D-4).
    With no `project_id` it is an independent chat, which only its owner can reach."""

    __tablename__ = "threads"
    id: Mapped[str] = mapped_column(String(16), primary_key=True, default=lambda: short_id("th", 5))
    project_id: Mapped[str | None] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(160), default="New thread")
    visibility: Mapped[str] = mapped_column(String(8), default="private")  # private | shared
    owner_id: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(160), default="")  # where it stopped, shown in the list
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    #: orchestrator state between turns: pending clarification, current plan, place being resolved
    state: Mapped[dict] = mapped_column(JSON, default=dict)


class Message(Timestamped, Base):
    __tablename__ = "messages"
    id: Mapped[str] = mapped_column(String(24), primary_key=True)  # "<thread>.m<seq>"
    thread_id: Mapped[str] = mapped_column(ForeignKey("threads.id", ondelete="CASCADE"), index=True)
    seq: Mapped[int] = mapped_column(Integer)
    role: Mapped[str] = mapped_column(String(10))  # user | assistant
    # text | understanding | clarify | plan | run | answer | scope | error
    kind: Mapped[str] = mapped_column(String(16), default="text")
    text: Mapped[str] = mapped_column(Text, default="")
    data: Mapped[dict] = mapped_column(JSON, default=dict)
    author_id: Mapped[str | None] = mapped_column(String(16))


class ThreadRead(Base):
    __tablename__ = "thread_reads"
    thread_id: Mapped[str] = mapped_column(ForeignKey("threads.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(16), primary_key=True)
    seq: Mapped[int] = mapped_column(Integer, default=0)


class Snapshot(Timestamped, Base):
    """A frozen, read-only view of one Result version or of the Paper (R-18). It never computes on
    open, needs no account, and an Owner can withdraw it (permanently for that link)."""

    __tablename__ = "snapshots"
    id: Mapped[str] = mapped_column(String(16), primary_key=True, default=lambda: short_id("s", 6))
    token: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(8))  # result | paper
    result_id: Mapped[str | None] = mapped_column(String(24))
    title: Mapped[str] = mapped_column(String(200))
    frozen: Mapped[dict] = mapped_column(JSON)
    preview_key: Mapped[str | None] = mapped_column(String(300))
    created_by: Mapped[str] = mapped_column(String(16))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    views: Mapped[int] = mapped_column(Integer, default=0)


# ---------- Paper, Comments, Data, Tools, connections (M5) ----------


class PaperBlock(Timestamped, Base):
    """One block of the Project's Paper. Figures embed a specific Result version (P5)."""

    __tablename__ = "paper_blocks"
    id: Mapped[str] = mapped_column(String(16), primary_key=True, default=lambda: short_id("b", 6))
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    position: Mapped[float] = mapped_column(default=0.0)
    # heading | paragraph | list | quote | figure | table | methods | reference | divider
    type: Mapped[str] = mapped_column(String(12))
    content: Mapped[dict] = mapped_column(JSON, default=dict)
    result_id: Mapped[str | None] = mapped_column(String(24))
    dismissed_version: Mapped[int | None] = mapped_column(Integer)
    locked_by: Mapped[str | None] = mapped_column(String(16))
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_by: Mapped[str | None] = mapped_column(String(16))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Comment(Timestamped, Base):
    """Anchored to a Result version, a Paper block, or a point with its camera (§15.3)."""

    __tablename__ = "comments"
    id: Mapped[str] = mapped_column(String(16), primary_key=True, default=lambda: short_id("c", 6))
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    anchor: Mapped[str] = mapped_column(String(40))  # result:<id> | block:<id> | point
    lon: Mapped[float | None]
    lat: Mapped[float | None]
    cam: Mapped[dict | None] = mapped_column(JSON)
    parent_id: Mapped[str | None] = mapped_column(String(16), index=True)
    author_id: Mapped[str] = mapped_column(String(16))
    text: Mapped[str] = mapped_column(Text)
    resolved: Mapped[bool] = mapped_column(Boolean, default=False)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Dataset(Timestamped, Base):
    __tablename__ = "datasets"
    id: Mapped[str] = mapped_column(String(16), primary_key=True, default=lambda: short_id("d", 6))
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    created_by: Mapped[str] = mapped_column(String(16))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class DatasetVersion(Timestamped, Base):
    """A file as uploaded and inspected. Results keep pointing to the version they used (R-1)."""

    __tablename__ = "dataset_versions"
    id: Mapped[str] = mapped_column(String(24), primary_key=True)  # "<dataset>.v<n>"
    dataset_id: Mapped[str] = mapped_column(ForeignKey("datasets.id", ondelete="CASCADE"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(14), default="uploading")  # uploading | reading | needs_details | ready | rejected
    object_key: Mapped[str | None] = mapped_column(String(300))
    size_bytes: Mapped[int] = mapped_column(Integer, default=0)
    meta: Mapped[dict] = mapped_column(JSON, default=dict)
    bands: Mapped[list] = mapped_column(JSON, default=list)  # [{index, name, standard}]
    missing: Mapped[list] = mapped_column(JSON, default=list)
    error: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[str] = mapped_column(String(16))


class FormulaTool(Timestamped, Base):
    """A measurement defined without code (D-5): parsed, never executed (R-13); shared only after
    its Benchmark passes on the current engine (R-12)."""

    __tablename__ = "formula_tools"
    id: Mapped[str] = mapped_column(String(16), primary_key=True, default=lambda: short_id("f", 5))
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    author_id: Mapped[str] = mapped_column(String(16))
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text, default="")
    inputs: Mapped[list] = mapped_column(JSON, default=list)  # [{alias, s2, landsat, kind}]
    constants: Mapped[dict] = mapped_column(JSON, default=dict)
    expression: Mapped[str] = mapped_column(Text, default="")
    output: Mapped[dict] = mapped_column(JSON, default=dict)  # {type, unit, range: [lo, hi]}
    scope: Mapped[str] = mapped_column(String(10), default="private")  # private | project
    in_library: Mapped[bool] = mapped_column(Boolean, default=False)
    benchmarks: Mapped[list] = mapped_column(JSON, default=list)
    benchmark_result: Mapped[dict] = mapped_column(JSON, default=dict)
    version: Mapped[int] = mapped_column(Integer, default=1)
    installed_from: Mapped[str | None] = mapped_column(String(16))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class StacConnection(Timestamped, Base):
    """An Owner's external STAC catalogue. The key is encrypted and never sent to the browser or
    the model (R-14)."""

    __tablename__ = "stac_connections"
    id: Mapped[str] = mapped_column(String(16), primary_key=True, default=lambda: short_id("k", 5))
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(160))
    url: Mapped[str] = mapped_column(String(500))
    key_encrypted: Mapped[str | None] = mapped_column(Text)
    collections: Mapped[list] = mapped_column(JSON, default=list)
    tested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[str] = mapped_column(String(16))


class KeyValue(Base):
    """Small server-wide values, for example the Demo Project template."""

    __tablename__ = "key_values"
    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    value: Mapped[dict] = mapped_column(JSON, default=dict)


# ---------- research engine (ICU-BE-003 §21, Table 37, p. 60) ----------
#
# One answer per question, with the intent, the selection trace, the task graph and its tasks,
# raw outputs, findings and visuals that produced it. Enumerations are VARCHAR with a CHECK
# constraint (native_enum=False), so values can be added by a plain migration.


def _enum(*values: str, name: str) -> Enum:
    return Enum(*values, name=name, native_enum=False, create_constraint=True, length=max(len(v) for v in values))


MODES = ("base", "mild", "deep")
ANSWER_STATUSES = ("queued", "understanding", "planning", "waiting_review", "running", "composing", "complete", "failed", "cancelled")
TASK_STATUSES = ("queued", "running", "succeeded", "failed", "cancelled", "skipped")
TASK_HOSTS = ("backend", "terra", "helios", "cosmos")
FINDING_KINDS = ("quantity", "series", "field", "event_list", "object", "category", "comparison", "text")
CAPABILITY_STATUSES = ("implemented", "experimental", "planned", "unavailable", "failed")
WORKER_STATES = ("online", "busy", "degraded", "offline", "not_configured")
FRAMES = ("earth_geographic", "sky_icrs", "heliographic", "selenographic", "station", "global")


class Answer(Timestamped, Base):
    """One question's answer; a re-run creates a new version with `parent_id` (p. 60)."""

    __tablename__ = "answers"
    __table_args__ = (Index("ix_answers_project_id_created_at", "project_id", text("created_at DESC")),)
    id: Mapped[str] = mapped_column(String(16), primary_key=True, default=lambda: short_id("an"))
    project_id: Mapped[str | None] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    thread_id: Mapped[str] = mapped_column(ForeignKey("threads.id", ondelete="CASCADE"), index=True)
    message_id: Mapped[str | None] = mapped_column(ForeignKey("messages.id", ondelete="SET NULL"))
    mode: Mapped[str] = mapped_column(_enum(*MODES, name="mode"))
    #: the depth the user chose; `mode` is what ran, which differs only when an explanation asked as Deep runs as Mild
    requested_mode: Mapped[str | None] = mapped_column(String(8))
    #: why it failed, kept for debugging; the document holds what the reader sees
    error: Mapped[dict | None] = mapped_column(JSONB)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(_enum(*ANSWER_STATUSES, name="status"), default="queued")
    headline: Mapped[str] = mapped_column(Text, default="")
    document: Mapped[dict] = mapped_column(JSONB, default=dict)
    grade: Mapped[str | None] = mapped_column(String(1))
    version: Mapped[int] = mapped_column(Integer, default=1)
    parent_id: Mapped[str | None] = mapped_column(ForeignKey("answers.id", ondelete="SET NULL"))
    created_by: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)


class Intent(Timestamped, Base):
    """The output of Understand: a ResearchIntent (p. 29)."""

    __tablename__ = "intents"
    id: Mapped[str] = mapped_column(String(16), primary_key=True, default=lambda: short_id("in"))
    answer_id: Mapped[str] = mapped_column(ForeignKey("answers.id", ondelete="CASCADE"), index=True)
    intent: Mapped[dict] = mapped_column(JSONB)
    model: Mapped[str] = mapped_column(String(80))
    tokens: Mapped[int] = mapped_column(Integer, default=0)


class SelectionTrace(Timestamped, Base):
    """Candidates with their scores, the choice and the rejected chains, for "Why these tools" (p. 32)."""

    __tablename__ = "selection_traces"
    id: Mapped[str] = mapped_column(String(16), primary_key=True, default=lambda: short_id("tr"))
    answer_id: Mapped[str] = mapped_column(ForeignKey("answers.id", ondelete="CASCADE"), index=True)
    candidates: Mapped[list] = mapped_column(JSONB, default=list)
    choice: Mapped[dict] = mapped_column(JSONB, default=dict)
    rejected: Mapped[list] = mapped_column(JSONB, default=list)


class TaskGraph(Timestamped, Base):
    """The compiled plan of an answer (p. 35). Land Pipelines keep using `pipelines`."""

    __tablename__ = "task_graphs"
    id: Mapped[str] = mapped_column(String(16), primary_key=True, default=lambda: short_id("pl"))
    answer_id: Mapped[str] = mapped_column(ForeignKey("answers.id", ondelete="CASCADE"), index=True)
    graph: Mapped[dict] = mapped_column(JSONB)
    budget: Mapped[dict] = mapped_column(JSONB, default=dict)
    status: Mapped[str] = mapped_column(String(16), default="draft")


class Task(Timestamped, Base):
    """One executed task of a task graph."""

    __tablename__ = "tasks"
    id: Mapped[str] = mapped_column(String(16), primary_key=True, default=lambda: short_id("tk"))
    graph_id: Mapped[str] = mapped_column(ForeignKey("task_graphs.id", ondelete="CASCADE"), index=True)
    capability_id: Mapped[str] = mapped_column(String(80))
    capability_version: Mapped[str] = mapped_column(String(20))
    params: Mapped[dict] = mapped_column(JSONB, default=dict)
    cache_key: Mapped[str] = mapped_column(String(128), index=True)
    status: Mapped[str] = mapped_column(_enum(*TASK_STATUSES, name="status"), default="queued")
    host: Mapped[str] = mapped_column(_enum(*TASK_HOSTS, name="host"), default="backend")
    timings: Mapped[dict] = mapped_column(JSONB, default=dict)
    error: Mapped[dict | None] = mapped_column(JSONB)


class RawOutput(Timestamped, Base):
    """A task's raw output in full, for reproducibility."""

    __tablename__ = "raw_outputs"
    id: Mapped[str] = mapped_column(String(16), primary_key=True, default=lambda: short_id("ro"))
    task_id: Mapped[str] = mapped_column(ForeignKey("tasks.id", ondelete="CASCADE"), index=True)
    payload: Mapped[dict] = mapped_column(JSONB, default=dict)
    artifact_keys: Mapped[list] = mapped_column(JSONB, default=list)
    sha256: Mapped[str] = mapped_column(String(64))


class Finding(Timestamped, Base):
    """A value with units, uncertainty, provenance and validity (p. 48). Immutable after insert."""

    __tablename__ = "findings"
    id: Mapped[str] = mapped_column(String(16), primary_key=True, default=lambda: short_id("f"))
    answer_id: Mapped[str] = mapped_column(ForeignKey("answers.id", ondelete="CASCADE"), index=True)
    task_id: Mapped[str | None] = mapped_column(ForeignKey("tasks.id", ondelete="SET NULL"))
    kind: Mapped[str] = mapped_column(_enum(*FINDING_KINDS, name="kind"))
    value: Mapped[dict] = mapped_column(JSONB)
    display: Mapped[dict] = mapped_column(JSONB)
    provenance: Mapped[dict] = mapped_column(JSONB)
    validity: Mapped[dict] = mapped_column(JSONB, default=dict)
    importance: Mapped[float] = mapped_column(Float, default=0.0)


class Visual(Timestamped, Base):
    """A visual specification (p. 50); its PNG is rendered on demand."""

    __tablename__ = "visuals"
    id: Mapped[str] = mapped_column(String(16), primary_key=True, default=lambda: short_id("v"))
    answer_id: Mapped[str] = mapped_column(ForeignKey("answers.id", ondelete="CASCADE"), index=True)
    spec: Mapped[dict] = mapped_column(JSONB)
    finding_ids: Mapped[list] = mapped_column(JSONB, default=list)
    static_key: Mapped[str | None] = mapped_column(String(300))


class Capability(Base):
    """Mirror of the code capability registry, for the UI (p. 28 to 29)."""

    __tablename__ = "capabilities"
    id: Mapped[str] = mapped_column(String(80), primary_key=True)
    version: Mapped[str] = mapped_column(String(20))
    descriptor: Mapped[dict] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(_enum(*CAPABILITY_STATUSES, name="status"), default="planned")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)


class Worker(Base):
    """A Kaggle model worker: terra, helios or cosmos (p. 37)."""

    __tablename__ = "workers"
    id: Mapped[str] = mapped_column(String(16), primary_key=True)
    name: Mapped[str] = mapped_column(String(40))
    url: Mapped[str] = mapped_column(String(300), default="")
    state: Mapped[str] = mapped_column(_enum(*WORKER_STATES, name="state"), default="not_configured")
    last_health: Mapped[dict | None] = mapped_column(JSONB)
    requests_month: Mapped[int] = mapped_column(Integer, default=0)
    last_error: Mapped[dict | None] = mapped_column(JSONB)


class ExchangeObject(Base):
    """One pre-signed upload URL issued to a worker, and the object it may have created in the
    exchange bucket. The rows are the ledger the bucket limits are enforced from
    (icurus/execution/exchange.py): issuing a URL counts as one Class A operation, measuring the
    object afterwards as one Class B operation."""

    __tablename__ = "exchange_objects"
    key: Mapped[str] = mapped_column(String(300), primary_key=True)
    worker: Mapped[str] = mapped_column(String(16))
    task_id: Mapped[str] = mapped_column(String(64), index=True)
    name: Mapped[str] = mapped_column(String(64))
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, index=True)
    #: measured size after the task; None until measured, 0 when nothing was uploaded
    bytes: Mapped[int | None] = mapped_column(BigInteger)
    measured_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    #: why the object was removed: expired, too_large
    deleted_reason: Mapped[str | None] = mapped_column(String(20))


class Target(Timestamped, Base):
    """What a question is about, in its frame (p. 30). Generalises Regions: every Region is an
    `earth_geographic` Target with the same id and `region_id` set. Geometry is GeoJSON, like
    Regions, because PostGIS is not required (ICU-BE-003 asks for PostGIS; see the next steps, G-11)."""

    __tablename__ = "targets"
    id: Mapped[str] = mapped_column(String(16), primary_key=True, default=lambda: short_id("tg"))
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    frame: Mapped[str] = mapped_column(_enum(*FRAMES, name="frame"))
    name: Mapped[str] = mapped_column(String(160))
    geometry: Mapped[dict | None] = mapped_column(JSONB)
    coordinates: Mapped[dict | None] = mapped_column(JSONB)
    source: Mapped[str] = mapped_column(String(40))
    region_id: Mapped[str | None] = mapped_column(String(16), unique=True)


class LlmCall(Timestamped, Base):
    """One language model call, for budgets and audit (p. 34 §9.6)."""

    __tablename__ = "llm_calls"
    __table_args__ = (Index("ix_llm_calls_created_at", "created_at"),)
    id: Mapped[str] = mapped_column(String(16), primary_key=True, default=lambda: short_id("lc", 10))
    answer_id: Mapped[str | None] = mapped_column(ForeignKey("answers.id", ondelete="SET NULL"), index=True)
    purpose: Mapped[str] = mapped_column(String(40))
    model: Mapped[str] = mapped_column(String(80))
    tokens_in: Mapped[int] = mapped_column(Integer, default=0)
    tokens_out: Mapped[int] = mapped_column(Integer, default=0)
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(20))


class DataCache(Base):
    """Index of the data connector cache (p. 47 Table 28)."""

    __tablename__ = "data_cache"
    key: Mapped[str] = mapped_column(String(200), primary_key=True)
    source: Mapped[str] = mapped_column(String(80))
    params_hash: Mapped[str] = mapped_column(String(64))
    location: Mapped[str] = mapped_column(String(500))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    bytes: Mapped[int] = mapped_column(BigInteger, default=0)


# Regions stay the Region API's store; each one is mirrored as an earth_geographic Target with the
# same id (p. 60 "Migration"), whichever code path creates, renames, reshapes or deletes it.


def _region_target(r: Region) -> dict:
    return {"name": r.name, "geometry": r.geometry, "source": r.source}


@event.listens_for(Region, "after_insert")
def _region_inserted(_mapper, connection, r: Region) -> None:
    if r.deleted_at is None:
        connection.execute(Target.__table__.insert().values(id=r.id, project_id=r.project_id, frame="earth_geographic", region_id=r.id, created_at=r.created_at or now(), **_region_target(r)))


@event.listens_for(Region, "after_update")
def _region_updated(_mapper, connection, r: Region) -> None:
    t = Target.__table__
    if r.deleted_at is not None:
        connection.execute(t.delete().where(t.c.region_id == r.id))
    else:
        connection.execute(t.update().where(t.c.region_id == r.id).values(**_region_target(r)))
