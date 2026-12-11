"""Demo helper service: seeds demo accounts and simulates sender-phone encryption."""

from decimal import Decimal
import hashlib
import logging
import time
from typing import Callable
import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.crypto.hybrid_crypto import HybridCryptoService
from app.crypto.server_key_holder import ServerKeyHolder
from app.database import db_write_lock
from app.models.entities import Account
from app.models.schemas import MeshPacket, PaymentInstruction

logger = logging.getLogger("upimesh.demo")


class DemoService:
    """Seeds demo accounts on startup and builds encrypted MeshPackets."""

    def __init__(
        self,
        session_factory: Callable[[], Session],
        crypto: HybridCryptoService,
        server_key: ServerKeyHolder,
    ) -> None:
        self._session_factory = session_factory
        self._crypto = crypto
        self._server_key = server_key

    def seed_accounts(self) -> None:
        """Seed 4 demo accounts if the accounts table is empty."""
        with db_write_lock:
            session = self._session_factory()
            try:
                count = session.scalar(select(func.count()).select_from(Account))
                if count == 0:
                    session.add_all(
                        [
                            Account(vpa="alice@demo", holder_name="Alice", balance=Decimal("5000.00")),
                            Account(vpa="bob@demo", holder_name="Bob", balance=Decimal("1000.00")),
                            Account(vpa="carol@demo", holder_name="Carol", balance=Decimal("2500.00")),
                            Account(vpa="dave@demo", holder_name="Dave", balance=Decimal("500.00")),
                        ]
                    )
                    session.commit()
                    logger.info("Seeded 4 demo accounts")
            finally:
                session.close()

    def create_packet(
        self,
        sender_vpa: str,
        receiver_vpa: str,
        amount: Decimal,
        pin: str,
        ttl: int,
    ) -> MeshPacket:
        """Simulate the sender phone creating, encrypting, and wrapping a payment."""
        now_ms = int(time.time() * 1000)
        instruction = PaymentInstruction(
            senderVpa=sender_vpa,
            receiverVpa=receiver_vpa,
            amount=amount,
            pinHash=hashlib.sha256(pin.encode("utf-8")).hexdigest(),
            nonce=str(uuid.uuid4()),
            signedAt=now_ms,
        )
        ciphertext = self._crypto.encrypt(instruction, self._server_key.public_key)
        return MeshPacket(
            packetId=str(uuid.uuid4()),
            ttl=ttl,
            createdAt=now_ms,
            ciphertext=ciphertext,
        )
