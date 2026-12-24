from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from threading import RLock

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

from .api.agent import router as agent_router
from .api.discovery import router as discovery_router
from .api.food import router as food_router
from .api.home import router as home_router
from .api.internal import router as internal_router
from .api.memory import router as memory_router
from .api.nutrition import router as nutrition_router
from .api.planning import router as planning_router
from .api.proactivity import router as proactivity_router
from .api.proactivity import simulate as proactivity_simulate
from .api.receipts import router as receipts_router
from .api.routes import router
from .api.run_events import router as run_events_router
from .api.schedule import router as schedule_router
from .api.shopping import router as shopping_router
from .core.config import Settings
from .core.database import build_engine, build_session_factory
from .core.errors import AppError
from .services.memory import get_memory_provider
from .services.memory_diagnostics import MemoryDiagnosticsMiddleware, mark
from .services.receipt_parser import VisionReceiptParser
from .services.recipe_discovery import ModelDiscoveryProvider


def create_app(settings: Settings | None = None):
    settings = settings or Settings()
    engine = build_engine(settings.database_url)

    @asynccontextmanager
    async def lifespan(app):
        initial_provider = app.state.memory_provider
        try:
            yield
        finally:
            try:
                try:
                    close = getattr(app.state.memory_provider, "close", None)
                    if close:
                        close()
                finally:
                    if initial_provider is not app.state.memory_provider:
                        close = getattr(initial_provider, "close", None)
                        if close:
                            close()
            finally:
                engine.dispose()

    app = FastAPI(title="SoloMeal", version="1.0.0", lifespan=lifespan)
    app.add_middleware(MemoryDiagnosticsMiddleware)
    app.state.settings = settings
    app.state.proactivity_clock = lambda: datetime.now(timezone.utc)
    app.state.proactivity_offsets = {}
    app.state.proactivity_offset_lock = RLock()
    app.state.proactivity_day = timedelta(days=1)
    app.state.memory_provider = get_memory_provider(settings)
    app.state.engine = engine
    app.state.sessions = build_session_factory(engine)
    app.state.receipt_parser = VisionReceiptParser(settings)
    app.state.recipe_discovery = ModelDiscoveryProvider(settings)

    @app.exception_handler(AppError)
    async def application_error(request: Request, exc: AppError):
        if exc.code == "MEMORY_OUTCOME_UNKNOWN":
            mark(operation_status="unknown")
        elif exc.code == "MEMORY_PENDING":
            mark(operation_status="pending")
        headers = {"WWW-Authenticate": "Bearer"} if exc.status == 401 else None
        return JSONResponse(
            status_code=exc.status,
            content={"error": {"code": exc.code, "message": exc.message}},
            headers=headers,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        # Do not reflect raw credentials or other submitted input in errors.
        fields = [{"location": list(e["loc"]), "type": e["type"]} for e in exc.errors()]
        return JSONResponse(
            status_code=422, content={"error": {"code": "VALIDATION_ERROR", "fields": fields}}
        )

    @app.exception_handler(SQLAlchemyError)
    async def database_error(request: Request, exc: SQLAlchemyError):
        return JSONResponse(
            status_code=503,
            content={
                "error": {"code": "DATABASE_UNAVAILABLE", "message": "Database operation failed"}
            },
        )

    app.include_router(router)
    app.include_router(food_router)
    app.include_router(agent_router)
    app.include_router(run_events_router)
    app.include_router(planning_router)
    app.include_router(proactivity_router)
    if settings.demo_mode:
        app.add_api_route("/api/v1/proactivity/simulate", proactivity_simulate, methods=["POST"])
    app.include_router(schedule_router)
    app.include_router(shopping_router)
    app.include_router(home_router)
    app.include_router(nutrition_router)
    app.include_router(internal_router)
    app.include_router(memory_router)
    app.include_router(receipts_router)
    app.include_router(discovery_router)
    return app
