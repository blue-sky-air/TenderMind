"""Worker CLI entrypoint: `python -m app.worker [--once]`."""

from __future__ import annotations

import argparse
import logging
import time

from app.core.config import Settings
from app.db.session import Database
from app.worker.config import WorkerSettings
from app.worker.worker import Worker


def _configure_logging(level_name: str) -> None:
    level = getattr(logging, level_name.upper(), logging.INFO)
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="TenderMind Phase 1 single worker")
    parser.add_argument(
        "--once",
        action="store_true",
        help="process at most one queued job (and recover stale jobs) then exit",
    )
    args = parser.parse_args(argv)

    settings = Settings()
    worker_settings = WorkerSettings()
    _configure_logging(settings.log_level)
    logger = logging.getLogger("tendermind.worker")
    database = Database(settings.database_url)
    worker = Worker(
        settings=settings,
        database=database,
        worker_settings=worker_settings,
    )
    try:
        if args.once:
            worker.run_once()
            return 0
        while True:
            try:
                processed = worker.run_once()
            except Exception as exc:  # noqa: BLE001 - keep single worker alive on DB hiccups
                logger.error("worker loop error: %s", type(exc).__name__)
                processed = None
            if not processed:
                time.sleep(worker_settings.poll_interval_seconds)
    except KeyboardInterrupt:
        logger.info("worker stopping on interrupt")
        return 0
    finally:
        worker.close()
        database.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
