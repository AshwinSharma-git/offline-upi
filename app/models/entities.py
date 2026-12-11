"""SQLAlchemy ORM entities matching the original JPA Account and Transaction models."""

from datetime import datetime, timezone
from decimal import Decimal
import enum

from sqlalchemy import DateTime, Enum, Index, Integer, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class Account(Base):
    """Simulated bank account with optimistic locking via version_id_col."""

    __tablename__ = "accounts"

    vpa: Mapped[str] = mapped_column(String(128), primary_key=True)
    holder_name: Mapped[str] = mapped_column(String(128), nullable=False)
    balance: Mapped[Decimal] = mapped_column(Numeric(19, 2), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    __mapper_args__ = {
        "version_id_col": version,
    }


class TransactionStatus(str, enum.Enum):
    """Final settlement status of a processed transaction."""

    SETTLED = "SETTLED"
    REJECTED = "REJECTED"


class Transaction(Base):
    """Permanent ledger entry for every settled or rejected transaction."""

    __tablename__ = "transactions"
    __table_args__ = (
        Index("idx_packet_hash", "packet_hash", unique=True),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    packet_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    sender_vpa: Mapped[str] = mapped_column(String(128), nullable=False)
    receiver_vpa: Mapped[str] = mapped_column(String(128), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(19, 2), nullable=False)
    signed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    settled_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )
    bridge_node_id: Mapped[str] = mapped_column(String(128), nullable=False)
    hop_count: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[TransactionStatus] = mapped_column(
        Enum(TransactionStatus, native_enum=False),
        nullable=False,
    )
