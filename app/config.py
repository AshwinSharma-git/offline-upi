"""Application configuration matching the original application.properties."""

from dataclasses import dataclass
import os


@dataclass(frozen=True)
class Settings:
    """Runtime settings for the UPI Offline Mesh server."""

    host: str = os.getenv("UPI_MESH_HOST", "0.0.0.0")
    port: int = int(os.getenv("UPI_MESH_PORT", "8080"))
    database_url: str = os.getenv("UPI_MESH_DATABASE_URL", "sqlite:///:memory:")
    idempotency_ttl_seconds: int = int(os.getenv("UPI_MESH_IDEMPOTENCY_TTL_SECONDS", "86400"))
    packet_max_age_seconds: int = int(os.getenv("UPI_MESH_PACKET_MAX_AGE_SECONDS", "86400"))


settings = Settings()
