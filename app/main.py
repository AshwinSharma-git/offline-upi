"""FastAPI application entry point for UPI Offline Mesh."""

from contextlib import asynccontextmanager
import logging
import threading

from fastapi import FastAPI
import uvicorn

from app.config import settings
from app.container import container
from app.routes.api import router as api_router
from app.routes.dashboard import router as dashboard_router

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(threadName)s] %(levelname)-5s %(name)s - %(message)s",
    datefmt="%H:%M:%S",
)


def _start_eviction_worker(stop_event: threading.Event) -> threading.Thread:
    """Run periodic idempotency cache eviction every 60 seconds (like @Scheduled)."""

    def _loop() -> None:
        while not stop_event.wait(60.0):
            container.idempotency.evict_expired()

    thread = threading.Thread(target=_loop, name="idempotency-evictor", daemon=True)
    thread.start()
    return thread


@asynccontextmanager
async def lifespan(_app: FastAPI):
    container.startup()
    stop_event = threading.Event()
    evictor = _start_eviction_worker(stop_event)
    try:
        yield
    finally:
        stop_event.set()
        evictor.join(timeout=1.0)


app = FastAPI(
    title="UPI Offline Mesh — Demo",
    description="Offline UPI payments routed through a Bluetooth-style mesh network (FastAPI).",
    version="0.1.0",
    lifespan=lifespan,
)

app.include_router(dashboard_router)
app.include_router(api_router)


if __name__ == "__main__":
    uvicorn.run("app.main:app", host=settings.host, port=settings.port, reload=False)
