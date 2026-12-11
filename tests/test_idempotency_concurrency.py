"""Concurrency, tamper-rejection, and hybrid crypto tests mirroring IdempotencyConcurrencyTest.java."""

from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
import threading
import time

import pytest
from sqlalchemy import select

from app.container import container
from app.database import get_session
from app.models.entities import Account
from app.models.schemas import PaymentInstruction


@pytest.fixture(autouse=True)
def setup_app_state():
    """Ensure DB schema, keys, and demo accounts are initialized and cache cleared."""
    container.startup()
    container.idempotency.clear()
    container.mesh.reset_mesh()


def _get_balance(vpa: str) -> Decimal:
    session = get_session()
    try:
        acc = session.scalar(select(Account).where(Account.vpa == vpa))
        assert acc is not None
        return Decimal(acc.balance)
    finally:
        session.close()


def test_single_packet_delivered_by_three_bridges_settles_exactly_once() -> None:
    """Three threads deliver the same packet simultaneously; exactly one must settle."""
    alice_before = _get_balance("alice@demo")
    bob_before = _get_balance("bob@demo")

    packet = container.demo.create_packet(
        sender_vpa="alice@demo",
        receiver_vpa="bob@demo",
        amount=Decimal("100.00"),
        pin="1234",
        ttl=5,
    )

    barrier = threading.Barrier(3)

    def deliver(node_id: str) -> str:
        barrier.wait(timeout=5)
        result = container.bridge.ingest(packet, node_id, 3)
        return result.outcome

    with ThreadPoolExecutor(max_workers=3) as pool:
        outcomes = list(pool.map(deliver, ["bridge-0", "bridge-1", "bridge-2"]))

    assert outcomes.count("SETTLED") == 1, f"expected 1 settled, got {outcomes}"
    assert outcomes.count("DUPLICATE_DROPPED") == 2, f"expected 2 duplicates, got {outcomes}"

    alice_after = _get_balance("alice@demo")
    bob_after = _get_balance("bob@demo")
    assert alice_after == alice_before - Decimal("100.00")
    assert bob_after == bob_before + Decimal("100.00")


def test_tampered_ciphertext_is_rejected() -> None:
    """Flipping a character inside base64 ciphertext must return INVALID."""
    packet = container.demo.create_packet(
        sender_vpa="alice@demo",
        receiver_vpa="bob@demo",
        amount=Decimal("50.00"),
        pin="1234",
        ttl=5,
    )

    chars = list(packet.ciphertext)
    mid = len(chars) // 2
    chars[mid] = "B" if chars[mid] == "A" else "A"
    packet.ciphertext = "".join(chars)

    result = container.bridge.ingest(packet, "bridge-x", 1)
    assert result.outcome == "INVALID"
    assert result.reason == "decryption_failed"


def test_encrypt_decrypt_round_trip() -> None:
    """Sanity-check hybrid RSA-OAEP + AES-256-GCM encryption symmetry."""
    original = PaymentInstruction(
        senderVpa="alice@demo",
        receiverVpa="bob@demo",
        amount=Decimal("123.45"),
        pinHash="abcdef",
        nonce="nonce-1",
        signedAt=int(time.time() * 1000),
    )

    ct = container.crypto.encrypt(original, container.server_key.public_key)
    decrypted = container.crypto.decrypt(ct)

    assert decrypted.senderVpa == original.senderVpa
    assert decrypted.receiverVpa == original.receiverVpa
    assert decrypted.amount == original.amount
    assert decrypted.nonce == original.nonce
