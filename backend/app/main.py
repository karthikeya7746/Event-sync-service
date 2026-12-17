"""FastAPI application: REST API under /api, compiled frontend under /."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app import __version__
from app.api.index import build_index
from app.api.routes import router
from app.config import Settings, load_settings
from app.ingestion import IngestionError
from app.pipeline import run_pipeline

# Reuse uvicorn's configured logger so our messages appear in its normal output.
logger = logging.getLogger("uvicorn.error")



def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the application. Tests pass their own Settings."""
    settings = settings or load_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        # Load, normalize and match both sources once, at startup. A file-level
        # problem stops the service (fail fast); record-level problems never do.
        try:
            result = run_pipeline(settings)
        except IngestionError as exc:
            logger.error("Startup aborted: %s", exc)
            raise
        app.state.result = result
        app.state.api_index = build_index(result)  # built once; requests only read it
        for s in result.normalization.summaries:
            logger.info("Loaded %s: %d records (%d normalized, %d unprocessable, %d with warnings, "
                        "%d with errors)", s.file, s.records_loaded, s.normalized, s.unprocessable,
                        s.with_warnings, s.with_errors)
        m = result.matching.summary
        logger.info("Matching: %d accepted (%d high, %d medium), %d possible, %d CRM and %d Calendar "
                    "records unmatched, %d excluded", m.accepted, m.accepted_high, m.accepted_medium,
                    m.possible_matches, m.unmatched_crm, m.unmatched_calendar, m.excluded)
        r = result.reconciliation.summary
        logger.info("Reconciliation: %d unified meetings (%d matched, %d CRM-only, %d Calendar-only), "
                    "%d possible-match and %d duplicate relationships, %d meetings with conflicts, "
                    "%d disputed cancellations", r.meetings_total, r.matched, r.crm_only, r.calendar_only,
                    r.possible_match_relationships, r.duplicate_relationships, r.meetings_with_conflicts,
                    r.disputed_cancellations)
        yield

    app = FastAPI(
        title="Event Sync Service",
        version=__version__,
        description="Read-only API over CRM and Calendar meetings reconciled at startup. "
                    "Match scores are heuristic evidence scores, not probabilities.",
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.result = None
    app.state.api_index = None
    app.include_router(router)  # all /api routes, including the JSON 404 catch-all

    # The compiled frontend is mounted last, so /api/* routes always take priority.
    # In local development the frontend is served by Vite instead, so a missing
    # build directory is expected and only logged.
    if (settings.static_dir / "index.html").is_file():
        app.mount("/", StaticFiles(directory=settings.static_dir, html=True), name="frontend")
    else:
        logger.warning(
            "No compiled frontend at %s; serving the API only. "
            "Use the Vite dev server or run 'npm run build' in frontend/.",
            settings.static_dir,
        )

    return app


app = create_app()
