"""independent chats, project form fields, execution records (master redesign, 1 Nov 2026)

Threads and answers may have no Project (project_id NULL: an independent chat). Each user gets at
most one hidden personal Project for the Regions, uploads and land Results those chats produce.
Projects gain a subdomain and a reference. Answers keep the depth asked for and why they failed.
Answers and Results can be removed by soft delete. No existing row changes meaning.

Revision ID: 0008
Revises: 0007
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None

VIEW = """
    CREATE VIEW results_unified AS
    SELECT r.id, r.project_id, 'result'::text AS kind, r.title::text AS title, NULL::text AS mode,
           r.grade::text AS grade, r.status::text AS status, r.created_at, r.thread_id::text AS thread_id,
           jsonb_build_array('land') AS domain_tags
    FROM results r
    {result_filter}
    UNION ALL
    SELECT a.id, a.project_id, 'answer'::text, a.headline::text, a.mode::text,
           a.grade::text, a.status::text, a.created_at, a.thread_id::text,
           COALESCE(a.document -> 'domain_tags', '[]'::jsonb)
    FROM answers a
    {answer_filter}
"""


def upgrade() -> None:
    op.add_column("projects", sa.Column("subdomain", sa.String(length=80), nullable=True))
    op.add_column("projects", sa.Column("ref", sa.String(length=40), nullable=True))
    op.add_column("projects", sa.Column("personal_owner_id", sa.String(length=16), nullable=True))
    op.create_unique_constraint("uq_projects_personal_owner_id", "projects", ["personal_owner_id"])
    op.alter_column("threads", "project_id", existing_type=sa.String(length=16), nullable=True)
    op.alter_column("answers", "project_id", existing_type=sa.String(length=16), nullable=True)
    op.create_index("ix_threads_independent_owner", "threads", ["owner_id"], postgresql_where=sa.text("project_id IS NULL"))
    op.add_column("answers", sa.Column("requested_mode", sa.String(length=8), nullable=True))
    op.add_column("answers", sa.Column("error", postgresql.JSONB(astext_type=sa.Text()), nullable=True))
    op.add_column("answers", sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("results", sa.Column("answer_id", sa.String(length=16), nullable=True))
    op.add_column("results", sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index(op.f("ix_results_answer_id"), "results", ["answer_id"])
    op.execute("UPDATE answers SET requested_mode = mode")
    op.execute("DROP VIEW IF EXISTS results_unified")
    op.execute(VIEW.format(result_filter="WHERE r.deleted_at IS NULL", answer_filter="WHERE a.deleted_at IS NULL"))


def downgrade() -> None:
    bind = op.get_bind()
    if bind.execute(sa.text("SELECT EXISTS (SELECT 1 FROM threads WHERE project_id IS NULL)")).scalar():
        raise RuntimeError("Independent chats exist: they have no Project to fall back to, so this migration will not remove them.")
    op.execute("DROP VIEW IF EXISTS results_unified")
    op.execute(VIEW.format(result_filter="", answer_filter=""))
    op.drop_index(op.f("ix_results_answer_id"), table_name="results")
    op.drop_column("results", "deleted_at")
    op.drop_column("results", "answer_id")
    op.drop_column("answers", "deleted_at")
    op.drop_column("answers", "error")
    op.drop_column("answers", "requested_mode")
    op.drop_index("ix_threads_independent_owner", table_name="threads")
    op.alter_column("answers", "project_id", existing_type=sa.String(length=16), nullable=False)
    op.alter_column("threads", "project_id", existing_type=sa.String(length=16), nullable=False)
    op.drop_constraint("uq_projects_personal_owner_id", "projects", type_="unique")
    op.drop_column("projects", "personal_owner_id")
    op.drop_column("projects", "ref")
    op.drop_column("projects", "subdomain")
