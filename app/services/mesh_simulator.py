"""Software simulator for the Bluetooth-style mesh gossip protocol."""

from dataclasses import dataclass
import logging
import threading
from typing import Dict, List

from app.models.schemas import MeshPacket
from app.services.virtual_device import VirtualDevice

logger = logging.getLogger("upimesh.mesh")


@dataclass
class GossipResult:
    """Summary of one gossip round across all virtual devices."""

    transfers: int
    device_counts: Dict[str, int]


@dataclass
class BridgeUpload:
    """A packet queued for upload by an internet-connected bridge device."""

    bridge_node_id: str
    packet: MeshPacket


class MeshSimulatorService:
    """Simulates offline phones gossiping encrypted packets until a bridge gets 4G."""

    def __init__(self) -> None:
        self._devices: Dict[str, VirtualDevice] = {}
        self._lock = threading.Lock()
        self._seed_default_devices()

    def _seed_default_devices(self) -> None:
        # Default scenario: 4 offline phones in a basement, 1 phone outside with 4G
        self._devices["phone-alice"] = VirtualDevice("phone-alice", False)
        self._devices["phone-stranger1"] = VirtualDevice("phone-stranger1", False)
        self._devices["phone-stranger2"] = VirtualDevice("phone-stranger2", False)
        self._devices["phone-stranger3"] = VirtualDevice("phone-stranger3", False)
        self._devices["phone-bridge"] = VirtualDevice("phone-bridge", True)

    def get_devices(self) -> List[VirtualDevice]:
        return list(self._devices.values())

    def get_device(self, device_id: str) -> VirtualDevice | None:
        return self._devices.get(device_id)

    def inject(self, sender_device_id: str, packet: MeshPacket) -> None:
        """Drop a newly created packet into the mesh at the sender's device."""
        sender = self._devices.get(sender_device_id)
        if sender is None:
            raise ValueError(f"Unknown device: {sender_device_id}")
        sender.hold(packet)
        logger.info(
            "Packet %s injected at %s (TTL=%d)",
            packet.packetId[:8],
            sender_device_id,
            packet.ttl,
        )

    def gossip_once(self) -> GossipResult:
        """Run one round of gossip, copying packets between devices and decrementing TTL."""
        with self._lock:
            transfers = 0
            device_list = list(self._devices.values())

            # Snapshot at start of round so packets do not cascade multiple hops in 1 step
            snapshot: Dict[str, List[MeshPacket]] = {
                d.device_id: d.get_held_packets() for d in device_list
            }

            for src in device_list:
                for pkt in snapshot[src.device_id]:
                    if pkt.ttl <= 0:
                        continue
                    for dst in device_list:
                        if dst is src or dst.holds(pkt.packetId):
                            continue
                        copy = MeshPacket(
                            packetId=pkt.packetId,
                            ttl=pkt.ttl - 1,
                            createdAt=pkt.createdAt,
                            ciphertext=pkt.ciphertext,
                        )
                        dst.hold(copy)
                        transfers += 1

            logger.info("Gossip round complete: %d packet transfers", transfers)
            return GossipResult(transfers=transfers, device_counts=self.snapshot_map())

    def snapshot_map(self) -> Dict[str, int]:
        return {d.device_id: d.packet_count() for d in self._devices.values()}

    def collect_bridge_uploads(self) -> List[BridgeUpload]:
        """Collect all packets held by devices with internet connectivity."""
        uploads: List[BridgeUpload] = []
        for device in self._devices.values():
            if not device.has_internet:
                continue
            for pkt in device.get_held_packets():
                uploads.append(BridgeUpload(bridge_node_id=device.device_id, packet=pkt))
        return uploads

    def reset_mesh(self) -> None:
        """Clear all packets from every virtual device."""
        for device in self._devices.values():
            device.clear()
