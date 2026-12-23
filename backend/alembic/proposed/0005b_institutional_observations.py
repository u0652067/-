"""PROPOSAL ONLY. Not in alembic/versions, so nothing can apply it. Append-only versions of institutional data.

institutional_trades keeps only the last version. This table would keep every version with the time this system
really received it, so reads no longer have to re-parse raw_payloads. Backfilling it from raw_payloads uses fetched_at,
so old days stay invisible to old decisions.

When approved: move to versions/, set down_revision to the head of that moment, and rehearse.
"""
import sqlalchemy as sa
from alembic import op

revision = "0005b"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "institutional_observations",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column("security_id", sa.BigInteger, sa.ForeignKey("securities.id"), nullable=False),
        sa.Column("trade_date", sa.Date, nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("raw_payload_id", sa.BigInteger, sa.ForeignKey("raw_payloads.id"), nullable=False),
        sa.Column("foreign_net", sa.BigInteger),
        sa.Column("trust_net", sa.BigInteger),
        sa.Column("dealer_net", sa.BigInteger),
        sa.Column("total_net", sa.BigInteger),
        sa.UniqueConstraint("security_id", "trade_date", "raw_payload_id", name="uq_institutional_observation"),
    )
    op.create_index("ix_institutional_observations_read", "institutional_observations",
                    ["security_id", "trade_date", "observed_at"])
    op.execute("CREATE TRIGGER institutional_observations_append_only BEFORE UPDATE OR DELETE "
               "ON institutional_observations FOR EACH ROW EXECUTE FUNCTION aqt_forbid_change()")
    op.execute("CREATE TRIGGER institutional_observations_no_truncate BEFORE TRUNCATE "
               "ON institutional_observations FOR EACH STATEMENT EXECUTE FUNCTION aqt_forbid_change()")


def downgrade() -> None:
    op.drop_table("institutional_observations")
