"""Server-side ingestion pipeline: hash -> claim -> decrypt -> freshness -> settle."""

import logging
import time

from app.crypto.hybrid_crypto import HybridCryptoService
from app.models.schemas import IngestResult, MeshPacket
from app.services.idempotency import IdempotencyService
from app.services.settlement import SettlementService

logger = logging.getLogger("upimesh.ingestion")


class BridgeIngestionService:
    """Orchestrates deduplication, decryption, replay checks, and settlement."""

    def __init__(
        self,
        crypto: HybridCryptoService,
        idempotency: IdempotencyService,
        settlement: SettlementService,
        max_age_seconds: int = 86400,
    ) -> None:
        self._crypto = crypto
        self._idempotency = idempotency
        self._settlement = settlement
        self._max_age_seconds = max_age_seconds

    def ingest(self, packet: MeshPacket, bridge_node_id: str, hop_count: int) -> IngestResult:
        """Process one inbound packet from a bridge node."""
        try:
            packet_hash = self._crypto.hash_ciphertext(packet.ciphertext)

            # 1. Idempotency gate
            if not self._idempotency.claim(packet_hash):
                logger.info(
                    "DUPLICATE packet %s... from bridge %s — dropped",
                    packet_hash[:12],
                    bridge_node_id,
                )
                return IngestResult.duplicate(packet_hash)

            # 2. Decrypt & verify GCM tag
            try:
                instruction = self._crypto.decrypt(packet.ciphertext)
            except Exception as exc:
                logger.warning("Decryption failed for packet %s...: %s", packet_hash[:12], exc)
                return IngestResult.invalid(packet_hash, "decryption_failed")

            # 3. Freshness check (replay protection)
            now_ms = int(time.time() * 1000)
            age_seconds = (now_ms - instruction.signedAt) // 1000
            if age_seconds > self._max_age_seconds:
                logger.warning("Packet %s... too old (%ds), rejected", packet_hash[:12], age_seconds)
                return IngestResult.invalid(packet_hash, "stale_packet")
            if age_seconds < -300:  # small clock-skew tolerance
                return IngestResult.invalid(packet_hash, "future_dated")

            # 4. Settle
            tx = self._settlement.settle(instruction, packet_hash, bridge_node_id, hop_count)
            return IngestResult.settled(packet_hash, tx.id)
        except Exception as exc:
            logger.exception("Ingestion error: %s", exc)
            return IngestResult.invalid("?", f"internal_error: {exc}")
