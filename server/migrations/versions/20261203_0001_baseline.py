"""baseline: extensions, schemas, enums, all tables, RLS lockdown.

Hand-reviewed autogenerate output (DATABASE.md §4). On a plain Postgres (CI testcontainer,
local compose) the Supabase-owned ``auth.users`` and the ``anon``/``authenticated`` roles do
not exist, so a marked stub is created; downgrade removes only that stub, never a real
Supabase ``auth`` schema.

Revision ID: 0001
Revises:
Create Date: 2026-12-03 12:22:55.329928
"""

from collections.abc import Sequence

import pgvector.sqlalchemy
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


ENUMS: dict[str, tuple[str, ...]] = {
    "app.branch": ("cs", "ece", "mech", "other"),
    "app.interview_mode": ("full_panel", "focus", "company", "branch", "blitz"),
    "app.session_status": ("created", "active", "ended", "interrupted", "failed"),
    "app.phase": (
        "intro",
        "aptitude",
        "dsa",
        "coding",
        "system_design",
        "core",
        "hr",
        "closing",
    ),
    "app.speaker": ("candidate", "technical", "hr", "stress"),
    "app.agent_id": ("technical", "hr", "stress", "evaluator"),
    "app.answer_color": ("green", "yellow", "red"),
    "app.job_status": ("pending", "running", "ready", "failed"),
    "app.difficulty": ("easy", "medium", "hard"),
    "app.submission_kind": ("run", "submit"),
    "app.submission_status": (
        "queued",
        "running",
        "ok",
        "compile_error",
        "runtime_error",
        "timeout",
        "execution_failed",
    ),
    "corpus.source_kind": ("curated", "session", "contribution"),
    "corpus.contribution_status": ("pending", "accepted", "rejected", "needs_review"),
}
STUB_MARKER = "mockos-local-stub"
API_ROLES = ("anon", "authenticated")


def _prelude() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.execute("CREATE SCHEMA IF NOT EXISTS app")
    op.execute("CREATE SCHEMA IF NOT EXISTS corpus")
    # Supabase stub for plain Postgres only (no-op on Supabase, where auth.users exists).
    op.execute(
        f"""
        DO $$
        BEGIN
          IF to_regclass('auth.users') IS NULL THEN
            CREATE SCHEMA IF NOT EXISTS auth;
            CREATE TABLE auth.users (id uuid PRIMARY KEY);
            COMMENT ON TABLE auth.users IS '{STUB_MARKER}';
          END IF;
          IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
            CREATE ROLE anon NOLOGIN;
          END IF;
          IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
            CREATE ROLE authenticated NOLOGIN;
          END IF;
        END $$;
        """
    )
    for name, values in ENUMS.items():
        quoted = ", ".join(f"'{v}'" for v in values)
        op.execute(f"CREATE TYPE {name} AS ENUM ({quoted})")


def _lockdown() -> None:
    """RLS on every table with no policies; revoke Data API roles (DATABASE.md §2)."""
    for schema in ("app", "corpus"):
        op.execute(
            f"""
            DO $$
            DECLARE t record;
            BEGIN
              FOR t IN SELECT tablename FROM pg_tables WHERE schemaname = '{schema}' LOOP
                EXECUTE format('ALTER TABLE {schema}.%I ENABLE ROW LEVEL SECURITY', t.tablename);
              END LOOP;
            END $$;
            """
        )
        roles = ", ".join(API_ROLES)
        op.execute(f"REVOKE ALL ON SCHEMA {schema} FROM {roles}, PUBLIC")
        op.execute(f"REVOKE ALL ON ALL TABLES IN SCHEMA {schema} FROM {roles}, PUBLIC")
        op.execute(
            f"REVOKE ALL ON ALL SEQUENCES IN SCHEMA {schema} FROM {roles}, PUBLIC"
        )
        op.execute(
            f"ALTER DEFAULT PRIVILEGES IN SCHEMA {schema} REVOKE ALL ON TABLES FROM {roles}"
        )
        op.execute(
            f"ALTER DEFAULT PRIVILEGES IN SCHEMA {schema} REVOKE ALL ON SEQUENCES FROM {roles}"
        )


def _teardown() -> None:
    for name in reversed(ENUMS):
        op.execute(f"DROP TYPE IF EXISTS {name}")
    op.execute("DROP SCHEMA IF EXISTS corpus")
    op.execute("DROP SCHEMA IF EXISTS app")
    op.execute(
        f"""
        DO $$
        BEGIN
          IF obj_description(to_regclass('auth.users'), 'pg_class') = '{STUB_MARKER}' THEN
            DROP TABLE auth.users;
            DROP SCHEMA IF EXISTS auth;
          END IF;
        END $$;
        """
    )


def upgrade() -> None:
    _prelude()
    op.create_table(
        "coding_problems",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("slug", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("statement_md", sa.Text(), nullable=False),
        sa.Column(
            "difficulty",
            postgresql.ENUM(
                "easy",
                "medium",
                "hard",
                name="difficulty",
                schema="app",
                create_type=False,
            ),
            nullable=False,
        ),
        sa.Column(
            "tags", postgresql.ARRAY(sa.Text()), server_default="{}", nullable=False
        ),
        sa.Column(
            "company_slugs",
            postgresql.ARRAY(sa.Text()),
            server_default="{}",
            nullable=False,
        ),
        sa.Column(
            "starter_code", postgresql.JSONB(astext_type=sa.Text()), nullable=False
        ),
        sa.Column("time_limit_ms", sa.Integer(), server_default="2000", nullable=False),
        sa.Column(
            "memory_limit_mb", sa.Integer(), server_default="256", nullable=False
        ),
        sa.Column("expected_complexity", sa.Text(), nullable=True),
        sa.Column("checker", sa.Text(), server_default="exact", nullable=False),
        sa.Column(
            "created_at",
            postgresql.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_coding_problems")),
        sa.UniqueConstraint("slug", name=op.f("uq_coding_problems_slug")),
        schema="app",
    )
    op.create_table(
        "companies",
        sa.Column("slug", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("tracks", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column("profile", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.PrimaryKeyConstraint("slug", name=op.f("pk_companies")),
        schema="corpus",
    )
    op.create_table(
        "session_derived",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("source_ref", sa.Uuid(), nullable=False),
        sa.Column("company_slug", sa.Text(), nullable=True),
        sa.Column(
            "branch",
            postgresql.ENUM(
                "cs",
                "ece",
                "mech",
                "other",
                name="branch",
                schema="app",
                create_type=False,
            ),
            nullable=True,
        ),
        sa.Column(
            "scrubbed_qa", postgresql.JSONB(astext_type=sa.Text()), nullable=False
        ),
        sa.Column("verified", sa.Boolean(), server_default="false", nullable=False),
        sa.Column(
            "created_at",
            postgresql.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_session_derived")),
        schema="corpus",
    )
    op.create_table(
        "coding_test_cases",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("problem_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("stdin", sa.Text(), nullable=False),
        sa.Column("expected", sa.Text(), nullable=False),
        sa.Column("is_hidden", sa.Boolean(), nullable=False),
        sa.Column("weight", sa.REAL(), server_default="1", nullable=False),
        sa.Column("size_class", sa.SmallInteger(), nullable=True),
        sa.ForeignKeyConstraint(
            ["problem_id"],
            ["app.coding_problems.id"],
            name=op.f("fk_coding_test_cases_problem_id_coding_problems"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_coding_test_cases")),
        schema="app",
    )
    op.create_index(
        op.f("ix_app_coding_test_cases_problem_id"),
        "coding_test_cases",
        ["problem_id"],
        unique=False,
        schema="app",
    )
    op.create_table(
        "gift_codes",
        sa.Column("code", sa.Text(), nullable=False),
        sa.Column("issuer_id", sa.Uuid(), nullable=False),
        sa.Column("contribution_id", sa.Uuid(), nullable=True),
        sa.Column("days", sa.SmallInteger(), server_default="14", nullable=False),
        sa.Column("redeemed_by", sa.Uuid(), nullable=True),
        sa.Column("redeemed_at", postgresql.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("expires_at", postgresql.TIMESTAMP(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            postgresql.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["issuer_id"],
            ["auth.users.id"],
            name=op.f("fk_gift_codes_issuer_id_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["redeemed_by"],
            ["auth.users.id"],
            name=op.f("fk_gift_codes_redeemed_by_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("code", name=op.f("pk_gift_codes")),
        schema="app",
    )
    op.create_table(
        "interview_sessions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column(
            "mode",
            postgresql.ENUM(
                "full_panel",
                "focus",
                "company",
                "branch",
                "blitz",
                name="interview_mode",
                schema="app",
                create_type=False,
            ),
            nullable=False,
        ),
        sa.Column("focus_topic", sa.Text(), nullable=True),
        sa.Column("company_slug", sa.Text(), nullable=True),
        sa.Column(
            "branch",
            postgresql.ENUM(
                "cs",
                "ece",
                "mech",
                "other",
                name="branch",
                schema="app",
                create_type=False,
            ),
            nullable=False,
        ),
        sa.Column(
            "status",
            postgresql.ENUM(
                "created",
                "active",
                "ended",
                "interrupted",
                "failed",
                name="session_status",
                schema="app",
                create_type=False,
            ),
            nullable=False,
        ),
        sa.Column("config", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("started_at", postgresql.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("ended_at", postgresql.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column(
            "latency_stats", postgresql.JSONB(astext_type=sa.Text()), nullable=True
        ),
        sa.Column(
            "corpus_eligible", sa.Boolean(), server_default="false", nullable=False
        ),
        sa.Column(
            "created_at",
            postgresql.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["auth.users.id"],
            name=op.f("fk_interview_sessions_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_interview_sessions")),
        schema="app",
    )
    op.create_index(
        "ix_interview_sessions_user_created",
        "interview_sessions",
        ["user_id", "created_at"],
        unique=False,
        schema="app",
    )
    op.create_table(
        "profiles",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("full_name", sa.Text(), nullable=False),
        sa.Column(
            "branch",
            postgresql.ENUM(
                "cs",
                "ece",
                "mech",
                "other",
                name="branch",
                schema="app",
                create_type=False,
            ),
            nullable=False,
        ),
        sa.Column("college", sa.Text(), nullable=True),
        sa.Column("graduation_year", sa.SmallInteger(), nullable=True),
        sa.Column(
            "target_companies",
            postgresql.ARRAY(sa.Text()),
            server_default="{}",
            nullable=False,
        ),
        sa.Column("is_admin", sa.Boolean(), server_default="false", nullable=False),
        sa.Column(
            "corpus_consent", sa.Boolean(), server_default="false", nullable=False
        ),
        sa.Column(
            "corpus_consent_at", postgresql.TIMESTAMP(timezone=True), nullable=True
        ),
        sa.Column("placed_company", sa.Text(), nullable=True),
        sa.Column("access_until", postgresql.TIMESTAMP(timezone=True), nullable=True),
        sa.Column(
            "adult_confirmed_at", postgresql.TIMESTAMP(timezone=True), nullable=True
        ),
        sa.Column("last_seen_at", postgresql.TIMESTAMP(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            postgresql.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            postgresql.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["auth.users.id"],
            name=op.f("fk_profiles_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("user_id", name=op.f("pk_profiles")),
        schema="app",
    )
    op.create_table(
        "resumes",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("storage_path", sa.Text(), nullable=False),
        sa.Column("parsed", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column(
            "parse_status",
            postgresql.ENUM(
                "pending",
                "running",
                "ready",
                "failed",
                name="job_status",
                schema="app",
                create_type=False,
            ),
            server_default="pending",
            nullable=False,
        ),
        sa.Column(
            "created_at",
            postgresql.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["auth.users.id"],
            name=op.f("fk_resumes_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_resumes")),
        schema="app",
    )
    op.create_index(
        op.f("ix_app_resumes_user_id"),
        "resumes",
        ["user_id"],
        unique=False,
        schema="app",
    )
    op.create_table(
        "contributions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=True),
        sa.Column("company_slug", sa.Text(), nullable=True),
        sa.Column("round_type", sa.Text(), nullable=True),
        sa.Column("raw_text", sa.Text(), nullable=False),
        sa.Column("assessment", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column(
            "status",
            postgresql.ENUM(
                "pending",
                "accepted",
                "rejected",
                "needs_review",
                name="contribution_status",
                schema="corpus",
                create_type=False,
            ),
            nullable=False,
        ),
        sa.Column("gift_code", sa.Text(), nullable=True),
        sa.Column("reviewed_by", sa.Uuid(), nullable=True),
        sa.Column("reviewed_at", postgresql.TIMESTAMP(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            postgresql.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["auth.users.id"],
            name=op.f("fk_contributions_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_contributions")),
        schema="corpus",
    )
    op.create_index(
        op.f("ix_corpus_contributions_user_id"),
        "contributions",
        ["user_id"],
        unique=False,
        schema="corpus",
    )
    op.create_table(
        "questions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("company_slug", sa.Text(), nullable=True),
        sa.Column(
            "branch",
            postgresql.ENUM(
                "cs",
                "ece",
                "mech",
                "other",
                name="branch",
                schema="app",
                create_type=False,
            ),
            nullable=True,
        ),
        sa.Column("round_type", sa.Text(), nullable=False),
        sa.Column("topic", sa.Text(), nullable=False),
        sa.Column(
            "difficulty",
            postgresql.ENUM(
                "easy",
                "medium",
                "hard",
                name="difficulty",
                schema="app",
                create_type=False,
            ),
            nullable=False,
        ),
        sa.Column("prompt", sa.Text(), nullable=False),
        sa.Column("reference_notes", sa.Text(), nullable=True),
        sa.Column(
            "source",
            postgresql.ENUM(
                "curated",
                "session",
                "contribution",
                name="source_kind",
                schema="corpus",
                create_type=False,
            ),
            nullable=False,
        ),
        sa.Column("verified", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("frequency", sa.Integer(), server_default="1", nullable=False),
        sa.Column("year", sa.SmallInteger(), nullable=True),
        sa.Column(
            "embedding", pgvector.sqlalchemy.vector.VECTOR(dim=1536), nullable=False
        ),
        sa.Column(
            "created_at",
            postgresql.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["company_slug"],
            ["corpus.companies.slug"],
            name=op.f("fk_questions_company_slug_companies"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_questions")),
        schema="corpus",
    )
    op.create_index(
        "ix_questions_embedding_hnsw",
        "questions",
        ["embedding"],
        unique=False,
        schema="corpus",
        postgresql_using="hnsw",
        postgresql_ops={"embedding": "vector_cosine_ops"},
    )
    op.create_index(
        "ix_questions_filter",
        "questions",
        ["company_slug", "round_type", "difficulty"],
        unique=False,
        schema="corpus",
    )
    op.create_table(
        "code_submissions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("problem_id", sa.Uuid(), nullable=False),
        sa.Column(
            "kind",
            postgresql.ENUM(
                "run", "submit", name="submission_kind", schema="app", create_type=False
            ),
            nullable=False,
        ),
        sa.Column(
            "status",
            postgresql.ENUM(
                "queued",
                "running",
                "ok",
                "compile_error",
                "runtime_error",
                "timeout",
                "execution_failed",
                name="submission_status",
                schema="app",
                create_type=False,
            ),
            server_default="queued",
            nullable=False,
        ),
        sa.Column("language", sa.Text(), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("result", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("passed", sa.Integer(), nullable=True),
        sa.Column("total", sa.Integer(), nullable=True),
        sa.Column("t_ms", sa.Integer(), nullable=False),
        sa.Column(
            "created_at",
            postgresql.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["problem_id"],
            ["app.coding_problems.id"],
            name=op.f("fk_code_submissions_problem_id_coding_problems"),
        ),
        sa.ForeignKeyConstraint(
            ["session_id"],
            ["app.interview_sessions.id"],
            name=op.f("fk_code_submissions_session_id_interview_sessions"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_code_submissions")),
        schema="app",
    )
    op.create_index(
        op.f("ix_app_code_submissions_session_id"),
        "code_submissions",
        ["session_id"],
        unique=False,
        schema="app",
    )
    op.create_table(
        "reports",
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column(
            "status",
            postgresql.ENUM(
                "pending",
                "running",
                "ready",
                "failed",
                name="job_status",
                schema="app",
                create_type=False,
            ),
            nullable=False,
        ),
        sa.Column("metrics", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("radar", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column(
            "moment_of_loss", postgresql.JSONB(astext_type=sa.Text()), nullable=True
        ),
        sa.Column("narrative", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column(
            "annotated_transcript",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
        sa.Column("share_token", sa.Text(), nullable=True),
        sa.Column("shared_at", postgresql.TIMESTAMP(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            postgresql.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            postgresql.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["session_id"],
            ["app.interview_sessions.id"],
            name=op.f("fk_reports_session_id_interview_sessions"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("session_id", name=op.f("pk_reports")),
        sa.UniqueConstraint("share_token", name=op.f("uq_reports_share_token")),
        schema="app",
    )
    op.create_table(
        "session_problems",
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("problem_id", sa.Uuid(), nullable=False),
        sa.Column(
            "assigned_at",
            postgresql.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["problem_id"],
            ["app.coding_problems.id"],
            name=op.f("fk_session_problems_problem_id_coding_problems"),
        ),
        sa.ForeignKeyConstraint(
            ["session_id"],
            ["app.interview_sessions.id"],
            name=op.f("fk_session_problems_session_id_interview_sessions"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("session_id", name=op.f("pk_session_problems")),
        schema="app",
    )
    op.create_table(
        "session_state_checkpoints",
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("state", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("updated_at", postgresql.TIMESTAMP(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["session_id"],
            ["app.interview_sessions.id"],
            name=op.f("fk_session_state_checkpoints_session_id_interview_sessions"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "session_id", name=op.f("pk_session_state_checkpoints")
        ),
        schema="app",
    )
    op.create_table(
        "thought_events",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("t_ms", sa.Integer(), nullable=False),
        sa.Column(
            "agent",
            postgresql.ENUM(
                "technical",
                "hr",
                "stress",
                "evaluator",
                name="agent_id",
                schema="app",
                create_type=False,
            ),
            nullable=False,
        ),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.ForeignKeyConstraint(
            ["session_id"],
            ["app.interview_sessions.id"],
            name=op.f("fk_thought_events_session_id_interview_sessions"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_thought_events")),
        schema="app",
    )
    op.create_index(
        "ix_thought_events_session_t",
        "thought_events",
        ["session_id", "t_ms"],
        unique=False,
        schema="app",
    )
    op.create_table(
        "transcript_segments",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column(
            "speaker",
            postgresql.ENUM(
                "candidate",
                "technical",
                "hr",
                "stress",
                name="speaker",
                schema="app",
                create_type=False,
            ),
            nullable=False,
        ),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("start_ms", sa.Integer(), nullable=False),
        sa.Column("end_ms", sa.Integer(), nullable=False),
        sa.Column("interrupted", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("words", sa.LargeBinary(), nullable=True),
        sa.Column(
            "phase",
            postgresql.ENUM(
                "intro",
                "aptitude",
                "dsa",
                "coding",
                "system_design",
                "core",
                "hr",
                "closing",
                name="phase",
                schema="app",
                create_type=False,
            ),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["session_id"],
            ["app.interview_sessions.id"],
            name=op.f("fk_transcript_segments_session_id_interview_sessions"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_transcript_segments")),
        sa.UniqueConstraint(
            "session_id", "seq", name="uq_transcript_segments_session_seq"
        ),
        schema="app",
    )
    op.create_table(
        "turn_scores",
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("quality", sa.REAL(), nullable=False),
        sa.Column("comfort", sa.REAL(), nullable=False),
        sa.Column("technical", sa.REAL(), nullable=True),
        sa.Column("clarity", sa.REAL(), nullable=True),
        sa.Column("completeness", sa.REAL(), nullable=True),
        sa.Column("acoustic_confidence", sa.REAL(), nullable=True),
        sa.Column(
            "color",
            postgresql.ENUM(
                "green",
                "yellow",
                "red",
                name="answer_color",
                schema="app",
                create_type=False,
            ),
            nullable=False,
        ),
        sa.Column("details", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.ForeignKeyConstraint(
            ["session_id"],
            ["app.interview_sessions.id"],
            name=op.f("fk_turn_scores_session_id_interview_sessions"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("session_id", "seq", name=op.f("pk_turn_scores")),
        schema="app",
    )
    op.create_table(
        "question_exposures",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("question_id", sa.Uuid(), nullable=False),
        sa.Column(
            "asked_at",
            postgresql.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["question_id"],
            ["corpus.questions.id"],
            name=op.f("fk_question_exposures_question_id_questions"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["auth.users.id"],
            name=op.f("fk_question_exposures_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "user_id", "question_id", name=op.f("pk_question_exposures")
        ),
        schema="corpus",
    )
    _lockdown()


def downgrade() -> None:
    op.drop_table("question_exposures", schema="corpus")
    op.drop_table("turn_scores", schema="app")
    op.drop_table("transcript_segments", schema="app")
    op.drop_index(
        "ix_thought_events_session_t", table_name="thought_events", schema="app"
    )
    op.drop_table("thought_events", schema="app")
    op.drop_table("session_state_checkpoints", schema="app")
    op.drop_table("session_problems", schema="app")
    op.drop_table("reports", schema="app")
    op.drop_index(
        op.f("ix_app_code_submissions_session_id"),
        table_name="code_submissions",
        schema="app",
    )
    op.drop_table("code_submissions", schema="app")
    op.drop_index("ix_questions_filter", table_name="questions", schema="corpus")
    op.drop_index(
        "ix_questions_embedding_hnsw",
        table_name="questions",
        schema="corpus",
        postgresql_using="hnsw",
        postgresql_ops={"embedding": "vector_cosine_ops"},
    )
    op.drop_table("questions", schema="corpus")
    op.drop_index(
        op.f("ix_corpus_contributions_user_id"),
        table_name="contributions",
        schema="corpus",
    )
    op.drop_table("contributions", schema="corpus")
    op.drop_index(op.f("ix_app_resumes_user_id"), table_name="resumes", schema="app")
    op.drop_table("resumes", schema="app")
    op.drop_table("profiles", schema="app")
    op.drop_index(
        "ix_interview_sessions_user_created",
        table_name="interview_sessions",
        schema="app",
    )
    op.drop_table("interview_sessions", schema="app")
    op.drop_table("gift_codes", schema="app")
    op.drop_index(
        op.f("ix_app_coding_test_cases_problem_id"),
        table_name="coding_test_cases",
        schema="app",
    )
    op.drop_table("coding_test_cases", schema="app")
    op.drop_table("session_derived", schema="corpus")
    op.drop_table("companies", schema="corpus")
    op.drop_table("coding_problems", schema="app")
    _teardown()
