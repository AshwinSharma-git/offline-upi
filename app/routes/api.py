"""Public REST API endpoints matching the original ApiController."""

from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict, List

from fastapi import APIRouter, Header, HTTPException
from sqlalchemy import desc, select

from app.container import container
from app.database import db_write_lock, get_session
from app.models.entities import Account, Transaction
from app.models.schemas import DemoSendRequest, IngestResult, MeshPacket

router = APIRouter(prefix="/api", tags=["UPI Offline Mesh API"])


# ------------------------------------------------------------------------- key


@router.get("/server-key")
def get_server_public_key() -> Dict[str, str]:
    """Return the server's RSA-2048 public key so senders can encrypt offline."""
    return {
        "publicKey": container.server_key.get_public_key_base64(),
        "algorithm": "RSA-2048 / OAEP-SHA256",
        "hybridScheme": "RSA-OAEP encrypts an AES-256-GCM session key",
    }


# ------------------------------------------------------------------------ demo


@router.post("/demo/send")
def demo_send(req: DemoSendRequest) -> Dict[str, Any]:
    """Simulate sender phone: encrypt payment instruction and inject into mesh."""
    ttl = 5 if req.ttl is None else req.ttl
    start_device = "phone-alice" if not req.startDevice else req.startDevice

    try:
        packet = container.demo.create_packet(
            sender_vpa=req.senderVpa,
            receiver_vpa=req.receiverVpa,
            amount=req.amount,
            pin=req.pin,
            ttl=ttl,
        )
        container.mesh.inject(start_device, packet)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return {
        "packetId": packet.packetId,
        "ciphertextPreview": packet.ciphertext[:64] + "...",
        "ttl": packet.ttl,
        "injectedAt": start_device,
    }


# -------------------------------------------------------------------- mesh sim


@router.get("/mesh/state")
def mesh_state() -> Dict[str, Any]:
    """Return current virtual device queues and idempotency cache size."""
    device_data = []
    for device in container.mesh.get_devices():
        device_data.append(
            {
                "deviceId": device.device_id,
                "hasInternet": device.has_internet,
                "packetCount": device.packet_count(),
                "packetIds": [pkt.packetId[:8] for pkt in device.get_held_packets()],
            }
        )
    return {
        "devices": device_data,
        "idempotencyCacheSize": container.idempotency.size(),
    }


@router.post("/mesh/gossip")
def mesh_gossip() -> Dict[str, Any]:
    """Run one gossip round across all virtual devices in the mesh."""
    result = container.mesh.gossip_once()
    return {
        "transfers": result.transfers,
        "deviceCounts": result.device_counts,
    }


@router.post("/mesh/flush")
def mesh_flush() -> Dict[str, Any]:
    """Simulate internet-connected bridges uploading held packets concurrently."""
    uploads = container.mesh.collect_bridge_uploads()
    results: List[Dict[str, Any]] = []

    if uploads:
        def upload_one(up) -> Dict[str, Any]:
            res = container.bridge.ingest(
                up.packet,
                up.bridge_node_id,
                max(0, 5 - up.packet.ttl),
            )
            return {
                "bridgeNode": up.bridge_node_id,
                "packetId": up.packet.packetId[:8],
                "outcome": res.outcome,
                "reason": "" if res.reason is None else res.reason,
                "transactionId": -1 if res.transactionId is None else res.transactionId,
            }

        with ThreadPoolExecutor(max_workers=max(1, len(uploads))) as executor:
            results = list(executor.map(upload_one, uploads))

    return {
        "uploadsAttempted": len(uploads),
        "results": results,
    }


@router.post("/mesh/reset")
def mesh_reset() -> Dict[str, str]:
    """Clear all virtual device queues and the idempotency cache."""
    container.mesh.reset_mesh()
    container.idempotency.clear()
    return {"status": "mesh and idempotency cache cleared"}


# ---------------------------------------------------------------------- bridge


@router.post("/bridge/ingest", response_model=IngestResult)
def ingest(
    packet: MeshPacket,
    x_bridge_node_id: str = Header(default="unknown", alias="X-Bridge-Node-Id"),
    x_hop_count: int = Header(default=0, alias="X-Hop-Count"),
) -> IngestResult:
    """Production bridge ingestion endpoint."""
    return container.bridge.ingest(packet, x_bridge_node_id, x_hop_count)


# -------------------------------------------------------------------- accounts


@router.get("/accounts")
def list_accounts() -> List[Dict[str, Any]]:
    """Return all demo accounts and current balances."""
    with db_write_lock:
        session = get_session()
        try:
            accounts = session.scalars(select(Account)).all()
            return [
                {
                    "vpa": acc.vpa,
                    "holderName": acc.holder_name,
                    "balance": float(acc.balance),
                    "version": acc.version,
                }
                for acc in accounts
            ]
        finally:
            session.close()


@router.get("/transactions")
def list_transactions() -> List[Dict[str, Any]]:
    """Return the 20 most recent settled/rejected transactions."""
    with db_write_lock:
        session = get_session()
        try:
            txs = session.scalars(
                select(Transaction).order_by(desc(Transaction.id)).limit(20)
            ).all()
            return [
                {
                    "id": tx.id,
                    "packetHash": tx.packet_hash,
                    "senderVpa": tx.sender_vpa,
                    "receiverVpa": tx.receiver_vpa,
                    "amount": float(tx.amount),
                    "signedAt": tx.signed_at.isoformat(),
                    "settledAt": tx.settled_at.isoformat(),
                    "bridgeNodeId": tx.bridge_node_id,
                    "hopCount": tx.hop_count,
                    "status": tx.status.value,
                }
                for tx in txs
            ]
        finally:
            session.close()
