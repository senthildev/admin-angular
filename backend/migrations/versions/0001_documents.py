"""documents table (one partition per collection)

Revision ID: 0001
Revises:
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "documents",
        sa.Column("collection", sa.String(120), primary_key=True),
        sa.Column("id", sa.String(200), primary_key=True),
        sa.Column("data", sa.JSON().with_variant(postgresql.JSONB(), "postgresql"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_documents_collection_updated", "documents", ["collection", "updated_at"])
    if op.get_bind().dialect.name == "postgresql":
        op.execute("CREATE INDEX ix_documents_data_gin ON documents USING gin (data jsonb_path_ops)")
        op.execute("ALTER TABLE documents ADD CONSTRAINT ck_documents_data_object CHECK (jsonb_typeof(data) = 'object')")


def downgrade() -> None:
    op.drop_table("documents")
