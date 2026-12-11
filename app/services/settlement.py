"""Transactional ledger settlement service with optimistic locking."""

from datetime import datetime, timezone
from decimal import Decimal
import logging
from typing import Callable

from sqlalchemy.orm import Session

from app.database import db_write_lock
from app.models.entities import Account, Transaction, TransactionStatus
from app.models.schemas import PaymentInstruction

logger = logging.getLogger("upimesh.settlement")


class SettlementService:
    """Executes atomic debit, credit, and immutable transaction ledger writes."""

    def __init__(self, session_factory: Callable[[], Session]) -> None:
        self._session_factory = session_factory

    def settle(
        self,
        instruction: PaymentInstruction,
        packet_hash: str,
        bridge_node_id: str,
        hop_count: int,
    ) -> Transaction:
        """Debit sender and credit receiver in a single DB transaction."""
        with db_write_lock:
            session = self._session_factory()
            try:
                sender = session.get(Account, instruction.senderVpa)
                if sender is None:
                    raise ValueError(f"Unknown sender VPA: {instruction.senderVpa}")

                receiver = session.get(Account, instruction.receiverVpa)
                if receiver is None:
                    raise ValueError(f"Unknown receiver VPA: {instruction.receiverVpa}")

                amount = Decimal(instruction.amount)
                if amount <= Decimal("0"):
                    raise ValueError("Amount must be positive")

                signed_at_dt = datetime.fromtimestamp(instruction.signedAt / 1000.0, tz=timezone.utc)

                if sender.balance < amount:
                    logger.warning(
                        "Insufficient balance: %s has ₹%s, tried to send ₹%s",
                        sender.vpa,
                        sender.balance,
                        amount,
                    )
                    tx = self._build_transaction(
                        instruction=instruction,
                        packet_hash=packet_hash,
                        signed_at=signed_at_dt,
                        bridge_node_id=bridge_node_id,
                        hop_count=hop_count,
                        status=TransactionStatus.REJECTED,
                    )
                    session.add(tx)
                    session.commit()
                    session.refresh(tx)
                    return tx

                sender.balance = sender.balance - amount
                receiver.balance = receiver.balance + amount

                tx = self._build_transaction(
                    instruction=instruction,
                    packet_hash=packet_hash,
                    signed_at=signed_at_dt,
                    bridge_node_id=bridge_node_id,
                    hop_count=hop_count,
                    status=TransactionStatus.SETTLED,
                )
                session.add(tx)
                session.commit()
                session.refresh(tx)

                logger.info(
                    "SETTLED ₹%s from %s to %s (packetHash=%s..., bridge=%s, hops=%d)",
                    amount,
                    sender.vpa,
                    receiver.vpa,
                    packet_hash[:12],
                    bridge_node_id,
                    hop_count,
                )
                return tx
            except Exception:
                session.rollback()
                raise
            finally:
                session.close()

    @staticmethod
    def _build_transaction(
        instruction: PaymentInstruction,
        packet_hash: str,
        signed_at: datetime,
        bridge_node_id: str,
        hop_count: int,
        status: TransactionStatus,
    ) -> Transaction:
        return Transaction(
            packet_hash=packet_hash,
            sender_vpa=instruction.senderVpa,
            receiver_vpa=instruction.receiverVpa,
            amount=Decimal(instruction.amount),
            signed_at=signed_at,
            settled_at=datetime.now(timezone.utc),
            bridge_node_id=bridge_node_id,
            hop_count=hop_count,
            status=status,
        )
