"""Pydantic schemas for wire packets, payment payloads, and API responses."""

from decimal import Decimal
from typing import Optional

from pydantic import BaseModel, Field


class MeshPacket(BaseModel):
    """Over-the-wire mesh packet format shared between devices and the backend."""

    packetId: str = Field(..., min_length=1)
    ttl: int = Field(..., ge=0)
    createdAt: int
    ciphertext: str = Field(..., min_length=1)


class PaymentInstruction(BaseModel):
    """Decrypted payment instruction payload inside MeshPacket.ciphertext."""

    senderVpa: str
    receiverVpa: str
    amount: Decimal
    pinHash: str
    nonce: str
    signedAt: int


class DemoSendRequest(BaseModel):
    """Request body for POST /api/demo/send."""

    senderVpa: str
    receiverVpa: str
    amount: Decimal
    pin: str
    ttl: Optional[int] = 5
    startDevice: Optional[str] = "phone-alice"


class IngestResult(BaseModel):
    """Response payload for POST /api/bridge/ingest."""

    outcome: str
    packetHash: str
    reason: Optional[str] = None
    transactionId: Optional[int] = None

    @classmethod
    def settled(cls, packet_hash: str, tx_id: int) -> "IngestResult":
        return cls(outcome="SETTLED", packetHash=packet_hash, reason=None, transactionId=tx_id)

    @classmethod
    def duplicate(cls, packet_hash: str) -> "IngestResult":
        return cls(outcome="DUPLICATE_DROPPED", packetHash=packet_hash, reason=None, transactionId=None)

    @classmethod
    def invalid(cls, packet_hash: str, reason: str) -> "IngestResult":
        return cls(outcome="INVALID", packetHash=packet_hash, reason=reason, transactionId=None)
