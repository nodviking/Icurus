"""Response and request bodies. Field names match app/src/app/modules/icurus/api/types.ts."""

from datetime import datetime

from pydantic import BaseModel, EmailStr, Field

from icurus.db.models import Membership, Project, Role, User


class UserOut(BaseModel):
    id: str
    email: str
    name: str
    initials: str
    email_verified: bool
    avatar_url: str | None

    @classmethod
    def of(cls, u: User) -> "UserOut":
        return cls(id=u.id, email=u.email, name=u.name, initials=u.initials, email_verified=u.email_verified, avatar_url=u.avatar_url)


class ProjectSummary(BaseModel):
    id: str
    name: str
    description: str
    demo: bool
    role: Role
    result_count: int
    last_activity: datetime
    last_grade: str | None
    members: list[UserOut]
    member_roles: dict[str, Role] = {}
    personal: bool = False

    @classmethod
    def of(cls, p: Project, m: Membership, result_count: int = 0, last_grade: str | None = None) -> "ProjectSummary":
        members = sorted(p.memberships, key=lambda x: (x.role != Role.owner, x.created_at))
        return cls(id=p.id, name=p.name, description=p.description, demo=p.demo, role=m.role, result_count=result_count, last_activity=p.last_activity, last_grade=last_grade, members=[UserOut.of(x.user) for x in members], member_roles={x.user_id: x.role for x in members}, personal=p.personal)


class ProjectOut(ProjectSummary):
    created_at: datetime
    owner: UserOut
    theme: str | None
    subdomain: str | None = None
    ref: str | None = None
    #: contributors the new Project invited, and those whose invitation could not be sent
    invited: list[str] = []
    not_invited: list[str] = []


class SignupIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    email: EmailStr
    password: str = Field(min_length=10, max_length=200)
    next: str | None = None
    client: str = "web"


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(max_length=200)
    client: str = "web"


class EmailIn(BaseModel):
    email: EmailStr
    next: str | None = None


class ResetConfirmIn(BaseModel):
    token: str
    password: str = Field(min_length=10, max_length=200)
    sign_out_others: bool = True
    client: str = "web"


class HandoffIn(BaseModel):
    token: str


class ProfileIn(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    role: str | None = Field(default=None, max_length=60)
    themes: list[str] | None = None


REF_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._/\-]*$"


class ContributorIn(BaseModel):
    email: EmailStr
    role: Role = Role.editor


class ProjectIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    description: str = Field(default="", max_length=2000)
    theme: str | None = Field(default=None, max_length=20)
    subdomain: str | None = Field(default=None, max_length=80)
    ref: str | None = Field(default=None, max_length=40, pattern=REF_PATTERN)
    contributors: list[ContributorIn] = Field(default=[], max_length=25)


class ProjectPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    description: str | None = Field(default=None, max_length=2000)
    theme: str | None = None


class InviteIn(BaseModel):
    email: EmailStr
    role: Role = Role.editor


class AccessRequestIn(BaseModel):
    message: str = Field(default="", max_length=1000)
