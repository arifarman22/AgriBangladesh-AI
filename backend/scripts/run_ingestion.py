"""
Ingestion Runner
=================
Run the full document ingestion pipeline for all sources.
Can be executed as a standalone script or scheduled via cron/task queue.

Usage:
    python -m scripts.run_ingestion --source all --max-pages 5
    python -m scripts.run_ingestion --source brri --max-pages 10
"""

import asyncio
import argparse
import logging
import sys

sys.path.insert(0, ".")

from app.core.config import settings
from app.core.logging import setup_logging
from app.db.session import AsyncSessionLocal
from app.core.ingestion import DocumentIngestionPipeline
from app.core.ingestion.scrapers import SourceOrg

setup_logging()
logger = logging.getLogger(__name__)


async def run(source: str, max_pages: int):
    async with AsyncSessionLocal() as db:
        pipeline = DocumentIngestionPipeline(db)

        if source == "all":
            logger.info("Running ingestion for ALL sources...")
            stats_list = await pipeline.run_all_sources(max_pages=max_pages)
            for stats in stats_list:
                logger.info(stats.summary())
        else:
            source_org = SourceOrg(source)
            logger.info(f"Running ingestion for: {source_org.value}")
            stats = await pipeline.run_source(source_org, max_pages=max_pages)
            logger.info(stats.summary())

        await db.commit()


def main():
    parser = argparse.ArgumentParser(description="AgriBangladesh AI - Document Ingestion")
    parser.add_argument(
        "--source",
        choices=["all", "fao", "brri", "bari", "dae", "irri"],
        default="all",
        help="Source to ingest from",
    )
    parser.add_argument(
        "--max-pages",
        type=int,
        default=5,
        help="Maximum pages to scrape per source section",
    )
    args = parser.parse_args()
    asyncio.run(run(args.source, args.max_pages))


if __name__ == "__main__":
    main()
