from sqlalchemy.ext.asyncio import AsyncSession

from icurus.core.trace import trace_id
from icurus.db.models import AuditEvent


def audit(db: AsyncSession, action: str, *, actor: str | None, project: str | None = None, target: str | None = None, **detail) -> None:
    """Records an event in the append-only audit log (R-17). Committed with the caller's transaction."""
    db.add(AuditEvent(action=action, actor_id=actor, project_id=project, target=target, detail=detail, trace_id=trace_id.get()))
