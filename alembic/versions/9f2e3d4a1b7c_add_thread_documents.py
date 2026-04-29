"""add thread_documents

Revision ID: 9f2e3d4a1b7c
Revises: 2e0eac9a63e6
Create Date: 2026-04-22 10:35:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "9f2e3d4a1b7c"
down_revision: Union[str, Sequence[str], None] = "2e0eac9a63e6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "thread_documents",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("thread_id", sa.String(length=64), sa.ForeignKey("threads.id"), nullable=False),
        sa.Column("document_id", sa.Integer(), sa.ForeignKey("documents.id"), nullable=False),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_thread_documents_id", "thread_documents", ["id"])
    op.create_index("ix_thread_documents_thread_id", "thread_documents", ["thread_id"])
    op.create_index("ix_thread_documents_document_id", "thread_documents", ["document_id"])
    op.create_index("ix_thread_documents_user_id", "thread_documents", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_thread_documents_user_id", table_name="thread_documents")
    op.drop_index("ix_thread_documents_document_id", table_name="thread_documents")
    op.drop_index("ix_thread_documents_thread_id", table_name="thread_documents")
    op.drop_index("ix_thread_documents_id", table_name="thread_documents")
    op.drop_table("thread_documents")
