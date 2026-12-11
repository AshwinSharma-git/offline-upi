"""In-memory atomic idempotency cache (local equivalent of Redis SETNX + TTL)."""

from datetime import datetime, timedelta, timezone
import threading
from typing import Dict


class IdempotencyService:
    """Prevents duplicate settlement when multiple bridges deliver the same packet concurrently."""

    def __init__(self, ttl_seconds: int = 86400) -> None:
        self._ttl_seconds = ttl_seconds
        self._seen: Dict[str, datetime] = {}
        self._lock = threading.Lock()

    def claim(self, packet_hash: str) -> bool:
        """Atomically claim a packet hash. Returns True for first caller, False for duplicates."""
        now = datetime.now(timezone.utc)
        with self._lock:
            if packet_hash in self._seen:
                return False
            self._seen[packet_hash] = now
            return True

    def size(self) -> int:
        with self._lock:
            return len(self._seen)

    def evict_expired(self) -> None:
        """Evict entries older than ttl_seconds so memory stays bounded."""
        cutoff = datetime.now(timezone.utc) - timedelta(seconds=self._ttl_seconds)
        with self._lock:
            expired_keys = [k for k, ts in self._seen.items() if ts < cutoff]
            for key in expired_keys:
                del self._seen[key]

    def clear(self) -> None:
        """Test/demo helper to reset the idempotency cache."""
        with self._lock:
            self._seen.clear()
