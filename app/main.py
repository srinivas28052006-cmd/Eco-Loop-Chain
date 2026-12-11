"""EcoLoopChain FastAPI application.  Run:  uvicorn app.main:app --reload"""
import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app import config
from app.db import Database
from app.routers import api, pages
from app.services import events
from app.services.workflow import Workflow, WorkflowError

logging.basicConfig(level=logging.INFO)


def create_app(database_url: str | None = None) -> FastAPI:
    db = Database(database_url)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        events.bind_loop(asyncio.get_running_loop())
        from app.services.knowledge import warm
        warm()
        yield

    app = FastAPI(title="EcoLoopChain", version="1.0.0", lifespan=lifespan,
                  description="AI-powered industrial waste-to-resource recovery")
    db.init(seed=True)
    config.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    app.state.db = db
    app.state.wf = Workflow(db)

    @app.exception_handler(WorkflowError)
    async def wf_error(_: Request, exc: WorkflowError):
        return JSONResponse({"detail": str(exc)}, status_code=exc.code)

    app.mount("/static", StaticFiles(directory=str(config.BASE_DIR / "static")), name="static")
    app.include_router(api.router)
    app.include_router(pages.router)
    return app


app = create_app()
