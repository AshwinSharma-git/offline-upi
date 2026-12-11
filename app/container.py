"""Application service container wiring all singleton components."""

from app.config import settings
from app.crypto.hybrid_crypto import HybridCryptoService
from app.crypto.server_key_holder import ServerKeyHolder
from app.database import Base, engine, get_session
from app.services.bridge_ingestion import BridgeIngestionService
from app.services.demo_service import DemoService
from app.services.idempotency import IdempotencyService
from app.services.mesh_simulator import MeshSimulatorService
from app.services.settlement import SettlementService


class AppContainer:
    """Holds application services mirroring Spring's singleton beans."""

    def __init__(self) -> None:
        self.server_key = ServerKeyHolder()
        self.crypto = HybridCryptoService(self.server_key)
        self.idempotency = IdempotencyService(ttl_seconds=settings.idempotency_ttl_seconds)
        self.settlement = SettlementService(session_factory=get_session)
        self.bridge = BridgeIngestionService(
            crypto=self.crypto,
            idempotency=self.idempotency,
            settlement=self.settlement,
            max_age_seconds=settings.packet_max_age_seconds,
        )
        self.mesh = MeshSimulatorService()
        self.demo = DemoService(
            session_factory=get_session,
            crypto=self.crypto,
            server_key=self.server_key,
        )

    def startup(self) -> None:
        """Initialize RSA keys, database schema, and demo accounts."""
        Base.metadata.create_all(bind=engine)
        self.server_key.init()
        self.demo.seed_accounts()


container = AppContainer()
