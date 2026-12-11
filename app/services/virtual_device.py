"""Virtual phone node in the simulated Bluetooth mesh."""

import threading
from typing import List

from app.models.schemas import MeshPacket


class VirtualDevice:
    """Represents one offline or bridge phone holding mesh packets."""

    def __init__(self, device_id: str, has_internet: bool) -> None:
        self.device_id = device_id
        self.has_internet = has_internet
        self._held_packets: dict[str, MeshPacket] = {}
        self._lock = threading.Lock()

    def hold(self, packet: MeshPacket) -> None:
        """Store packet if not already held (put-if-absent by packetId)."""
        with self._lock:
            if packet.packetId not in self._held_packets:
                self._held_packets[packet.packetId] = packet

    def get_held_packets(self) -> List[MeshPacket]:
        """Return a snapshot list of packets currently held by this device."""
        with self._lock:
            return list(self._held_packets.values())

    def holds(self, packet_id: str) -> bool:
        """Check whether this device already holds packet_id."""
        with self._lock:
            return packet_id in self._held_packets

    def packet_count(self) -> int:
        """Return number of packets currently held."""
        with self._lock:
            return len(self._held_packets)

    def clear(self) -> None:
        """Clear all held packets."""
        with self._lock:
            self._held_packets.clear()
