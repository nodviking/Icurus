"""Request dependencies: the database, the signed-in user, and Project roles (R-16)."""

from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from icurus.core.errors import ApiError, forbidden, not_found, unauthorized
from icurus.core.security import session_user
from icurus.db.models import RANK, Answer, Membership, Project, Role, User, project_load
from icurus.db.session import get_db

COOKIE = "icurus_session"

Db = Annotated[AsyncSession, Depends(get_db)]


def raw_session(request: Request) -> str | None:
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return request.cookies.get(COOKIE)


async def optional_user(request: Request, db: Db) -> User | None:
    return await session_user(db, raw_session(request))


async def current_user(user: Annotated[User | None, Depends(optional_user)]) -> User:
    if not user:
        raise unauthorized()
    return user


OptionalUser = Annotated[User | None, Depends(optional_user)]
CurrentUser = Annotated[User, Depends(current_user)]


async def membership(db: AsyncSession, project_id: str, user: User) -> tuple[Project, Membership]:
    """The Project and the user's membership. Non-members get 403 without learning anything (WS-01.d)."""
    project = await db.get(Project, project_id, options=project_load())
    if not project or project.deleted_at:
        raise not_found("This Project")
    m = next((x for x in project.memberships if x.user_id == user.id), None)
    if not m:
        raise forbidden()
    return project, m


def require(min_role: Role, reason: str = ""):
    """Server-side authorisation on every request, by Project and role (R-16)."""

    async def dep(project_id: str, db: Db, user: CurrentUser) -> tuple[Project, Membership]:
        project, m = await membership(db, project_id, user)
        if RANK[m.role] < RANK[min_role]:
            raise ApiError(403, "role", reason or f"This needs the {min_role.value.title()} role.")
        if project.personal and min_role == Role.owner:  # settings, members and sharing are a Project's, not a private workspace's
            raise ApiError(409, "independent_chat", "Independent chats have no Project settings or members.")
        return project, m

    return dep


AsViewer = Annotated[tuple[Project, Membership], Depends(require(Role.viewer))]
AsEditor = Annotated[tuple[Project, Membership], Depends(require(Role.editor, "Viewers can read and comment."))]
AsOwner = Annotated[tuple[Project, Membership], Depends(require(Role.owner, "Only Owners can do this."))]


def answer_in_scope(a: Answer | None, project: Project, m: Membership) -> bool:
    """The answer belongs to this Project, or is one of this user's independent answers. The server
    decides this on every request, whatever Project the client says it is in."""
    if a is None or a.deleted_at is not None:
        return False
    if project.personal:
        return a.project_id is None and a.created_by == m.user_id
    return a.project_id == project.id


async def admin_user(user: CurrentUser) -> User:
    """Deployment owners (G-5): ICURUS_ADMIN_EMAILS."""
    from icurus.core.config import settings

    if user.email.lower() not in {e.lower() for e in settings().admin_emails}:
        raise ApiError(403, "admin_only", "Only the deployment's owners can do this.")
    return user


AsAdmin = Annotated[User, Depends(admin_user)]
