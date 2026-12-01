"""Baseline of schema `core`: no tables yet (they start with identity, roadmap C1).

Revision ID: 0001
Revises:
Create Date: 2026-12-01
"""

from collections.abc import Sequence

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """env.py creates the schema and the version table."""


def downgrade() -> None:
    """The schema stays: the version table lives in it."""
