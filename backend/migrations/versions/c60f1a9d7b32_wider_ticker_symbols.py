"""wider ticker symbols: BHARTIARTL.NS and HINDUNILVR.NS have 13 characters

Revision ID: c60f1a9d7b32
Revises: b41c7d20e9aa
"""
import sqlalchemy as sa
from alembic import op

revision = "c60f1a9d7b32"
down_revision = "b41c7d20e9aa"
branch_labels = None
depends_on = None

COLUMNS = {
    "tickers": "symbol",
    "prices": "ticker",
    "headlines": "ticker",
    "sentiment_daily": "ticker",
    "signals": "ticker",
    "holdings": "ticker",
    "watchlist_items": "ticker",
}


def upgrade() -> None:
    for table, column in COLUMNS.items():
        with op.batch_alter_table(table) as b:
            b.alter_column(column, existing_type=sa.String(12), type_=sa.String(20), existing_nullable=False)


def downgrade() -> None:
    """Nothing to undo: older versions work with the wider columns, and narrowing them could cut symbols."""
