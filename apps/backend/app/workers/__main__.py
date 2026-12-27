"""Standalone persistent order lifecycle simulator worker.

Run when horizontal API scaling disables embedded workers (ORDER_WORKER_ENABLED=false):
    python -m app.workers
"""

import asyncio
import signal

from app.core.config import Settings
from app.core.observability import configure_logging, logger
from app.db.session import Database
from app.integrations.embeddings import configured_embedder
from app.integrations.vector_store import PineconeStore
from app.workers.orders import simulate


async def main() -> None:
    settings = Settings()
    configure_logging(settings.log_level)
    database = Database(settings)
    embedder = configured_embedder(settings)
    vector_store = PineconeStore(settings)
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop.set)
        except NotImplementedError:
            # Windows fallback relies on KeyboardInterrupt.
            pass
    logger.info("worker.started")
    task = asyncio.create_task(
        simulate(database.sessions, settings, vector_store, embedder), name="order-simulator"
    )
    try:
        await stop.wait()
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        await embedder.aclose()
        await vector_store.aclose()
        await database.close()
        logger.info("worker.stopped")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
