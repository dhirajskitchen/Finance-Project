"""identities, audit log, watchlist, sentiment, model versions, risk snapshots, summaries, job runs

Revision ID: b41c7d20e9aa
Revises: 73b697bfc98b
"""
import sqlalchemy as sa
from alembic import op

revision = "b41c7d20e9aa"
down_revision = "73b697bfc98b"
branch_labels = None
depends_on = None

TS = sa.DateTime(timezone=True)
NAMING = {"uq": "uq_%(table_name)s_%(column_0_name)s"}


def _unique_name(table: str, *columns: str) -> str:
    """The original unique constraints are unnamed: Postgres picked a name, SQLite gets one from NAMING."""
    if op.get_bind().dialect.name == "postgresql":
        return f"{table}_{'_'.join(columns)}_key"
    return f"uq_{table}_{columns[0]}"


def upgrade() -> None:
    op.create_table(
        "identities",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("provider", sa.String(20), nullable=False),
        sa.Column("provider_sub", sa.String(255), nullable=False),
        sa.Column("email", sa.String(320), nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.UniqueConstraint("provider", "provider_sub", name="uq_identities_provider_sub"),
    )
    op.create_index("ix_identities_user_id", "identities", ["user_id"])
    # Sign-in methods move out of users. Two users sharing one address can't be merged safely here, so the
    # unique index below fails loudly in that case instead of guessing.
    op.execute("UPDATE users SET email = lower(email)")
    op.execute(
        "INSERT INTO identities (user_id, provider, provider_sub, email, created_at) "
        "SELECT id, provider, provider_sub, email, created_at FROM users"
    )
    with op.batch_alter_table("users", naming_convention=NAMING) as b:
        b.drop_constraint(_unique_name("users", "provider", "provider_sub"), type_="unique")
        b.drop_index("ix_users_email")
        b.drop_column("provider")
        b.drop_column("provider_sub")
        b.add_column(sa.Column("name", sa.String(200)))
        b.add_column(sa.Column("avatar_url", sa.String(500)))
        b.add_column(sa.Column("role", sa.String(10), nullable=False, server_default="user"))
        b.add_column(sa.Column("default_currency", sa.String(3), nullable=False, server_default="USD"))
        b.add_column(sa.Column("last_login_at", TS))
        b.create_unique_constraint("users_email_key", ["email"])

    with op.batch_alter_table("refresh_tokens") as b:
        b.add_column(sa.Column("issued_at", TS))
        b.add_column(sa.Column("rotated_at", TS))
        b.add_column(sa.Column("user_agent", sa.String(300)))
        b.add_column(sa.Column("ip", sa.String(64)))

    with op.batch_alter_table("tickers") as b:
        b.add_column(sa.Column("industry", sa.String(120)))
        b.add_column(sa.Column("exchange", sa.String(20), nullable=False, server_default="US"))
        b.add_column(sa.Column("currency", sa.String(3), nullable=False, server_default="USD"))
        b.add_column(sa.Column("in_universe", sa.Boolean(), nullable=False, server_default=sa.false()))
        b.add_column(sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()))
    op.execute(sa.text("UPDATE tickers SET in_universe = :t").bindparams(sa.bindparam("t", True, sa.Boolean())))

    with op.batch_alter_table("portfolios") as b:
        b.add_column(sa.Column("base_currency", sa.String(3), nullable=False, server_default="USD"))
        b.add_column(sa.Column("created_at", TS))
    with op.batch_alter_table("holdings") as b:
        b.add_column(sa.Column("created_at", TS))

    with op.batch_alter_table("headlines") as b:
        b.add_column(sa.Column("url", sa.String(1000)))
        b.add_column(sa.Column("scored_at", TS))
        b.create_unique_constraint("uq_headlines_ticker_url", ["ticker", "url"])
        b.create_index("ix_headlines_ticker_published", ["ticker", "published_at"])

    with op.batch_alter_table("signals", naming_convention=NAMING) as b:
        b.drop_constraint(_unique_name("signals", "ticker", "date"), type_="unique")
        b.add_column(sa.Column("features", sa.JSON()))
        b.add_column(sa.Column("created_at", TS))
        b.create_unique_constraint("uq_signals_ticker_date_model", ["ticker", "date", "model_version"])

    op.create_table(
        "audit_log",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer()),
        sa.Column("event", sa.String(50), nullable=False),
        sa.Column("ip", sa.String(64)),
        sa.Column("user_agent", sa.String(300)),
        sa.Column("details", sa.JSON()),
        sa.Column("created_at", TS, nullable=False),
    )
    op.create_index("ix_audit_log_user_id", "audit_log", ["user_id"])
    op.create_index("ix_audit_log_event", "audit_log", ["event"])

    op.create_table(
        "sentiment_daily",
        sa.Column("ticker", sa.String(12), sa.ForeignKey("tickers.symbol"), primary_key=True),
        sa.Column("date", sa.Date(), primary_key=True),
        sa.Column("mean_score", sa.Float(), nullable=False),
        sa.Column("n_headlines", sa.Integer(), nullable=False),
        sa.Column("pos_share", sa.Float(), nullable=False),
        sa.Column("neg_share", sa.Float(), nullable=False),
    )

    op.create_table(
        "model_versions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(40), nullable=False),
        sa.Column("version", sa.String(40), nullable=False, unique=True),
        sa.Column("horizon_days", sa.Integer(), nullable=False),
        sa.Column("trained_at", TS, nullable=False),
        sa.Column("train_end_date", sa.Date(), nullable=False),
        sa.Column("metrics", sa.JSON(), nullable=False),
        sa.Column("baseline_metrics", sa.JSON(), nullable=False),
        sa.Column("meta", sa.JSON(), nullable=False),
        sa.Column("artifact_path", sa.String(300)),
        sa.Column("artifact", sa.Text()),
        sa.Column("is_active", sa.Boolean(), nullable=False),
    )

    op.create_table(
        "watchlist_items",
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("ticker", sa.String(12), sa.ForeignKey("tickers.symbol"), primary_key=True),
        sa.Column("added_at", TS, nullable=False),
    )

    op.create_table(
        "risk_snapshots",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("portfolio_id", sa.Integer(), sa.ForeignKey("portfolios.id", ondelete="CASCADE"), nullable=False),
        sa.Column("as_of", sa.Date(), nullable=False),
        sa.Column("metrics", sa.JSON(), nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.UniqueConstraint("portfolio_id", "as_of", name="uq_risk_snapshots_portfolio_as_of"),
    )
    op.create_index("ix_risk_snapshots_portfolio_id", "risk_snapshots", ["portfolio_id"])

    op.create_table(
        "summaries",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("portfolio_id", sa.Integer(), sa.ForeignKey("portfolios.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("metrics_hash", sa.String(64), nullable=False),
        sa.Column("metrics_json", sa.JSON(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("validated", sa.Boolean(), nullable=False),
        sa.Column("fallback_used", sa.Boolean(), nullable=False),
        sa.Column("model_name", sa.String(80)),
        sa.Column("created_at", TS, nullable=False),
    )
    for c in ("portfolio_id", "user_id", "metrics_hash"):
        op.create_index(f"ix_summaries_{c}", "summaries", [c])

    op.create_table(
        "job_runs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("job_name", sa.String(50), nullable=False),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("started_at", TS),
        sa.Column("finished_at", TS),
        sa.Column("params", sa.JSON()),
        sa.Column("details", sa.JSON()),
    )
    op.create_index("ix_job_runs_job_name", "job_runs", ["job_name"])
    op.create_index("ix_job_runs_status", "job_runs", ["status"])


def downgrade() -> None:
    for t in (
        "job_runs", "summaries", "risk_snapshots", "watchlist_items", "model_versions", "sentiment_daily", "audit_log",
    ):  # fmt: skip
        op.drop_table(t)
    # The old schema allows one signal per ticker and day, whichever model made it: keep the newest
    op.execute("DELETE FROM signals WHERE id NOT IN (SELECT max(id) FROM signals GROUP BY ticker, date)")
    with op.batch_alter_table("signals") as b:
        b.drop_constraint("uq_signals_ticker_date_model", type_="unique")
        b.drop_column("created_at")
        b.drop_column("features")
        b.create_unique_constraint(_unique_name("signals", "ticker", "date"), ["ticker", "date"])
    with op.batch_alter_table("headlines") as b:
        b.drop_index("ix_headlines_ticker_published")
        b.drop_constraint("uq_headlines_ticker_url", type_="unique")
        b.drop_column("scored_at")
        b.drop_column("url")
    with op.batch_alter_table("holdings") as b:
        b.drop_column("created_at")
    with op.batch_alter_table("portfolios") as b:
        b.drop_column("created_at")
        b.drop_column("base_currency")
    with op.batch_alter_table("tickers") as b:
        for c in ("is_active", "in_universe", "currency", "exchange", "industry"):
            b.drop_column(c)
    with op.batch_alter_table("refresh_tokens") as b:
        for c in ("ip", "user_agent", "rotated_at", "issued_at"):
            b.drop_column(c)
    # Each user keeps the first sign-in method; users without one (the demo account) can't exist in the old schema
    op.execute("DELETE FROM users WHERE id NOT IN (SELECT user_id FROM identities)")
    with op.batch_alter_table("users") as b:
        b.add_column(sa.Column("provider", sa.String(20)))
        b.add_column(sa.Column("provider_sub", sa.String(255)))
    for c in ("provider", "provider_sub"):
        op.execute(
            f"UPDATE users SET {c} = (SELECT i.{c} FROM identities i WHERE i.id = "
            "(SELECT min(id) FROM identities WHERE user_id = users.id))"
        )
    with op.batch_alter_table("users") as b:
        b.drop_constraint("users_email_key", type_="unique")
        for c in ("last_login_at", "default_currency", "role", "avatar_url", "name"):
            b.drop_column(c)
        b.alter_column("provider", existing_type=sa.String(20), nullable=False)
        b.alter_column("provider_sub", existing_type=sa.String(255), nullable=False)
        b.create_unique_constraint(_unique_name("users", "provider", "provider_sub"), ["provider", "provider_sub"])
        b.create_index("ix_users_email", ["email"])
    op.drop_table("identities")
