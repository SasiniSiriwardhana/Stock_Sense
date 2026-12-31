"""FastAPI application factory mounting REST APIs, SSR web pages, and static assets."""

from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api import (
    auth,
    categories,
    dashboard,
    forecasts,
    inventory,
    notifications,
    products,
    reports,
    sales,
    suppliers,
    users,
)
from app.config import get_settings
from app.core.exceptions import StockSenseError
from app.web import router as web_router

STATIC_DIR = Path(__file__).resolve().parent / "static"


def create_app() -> FastAPI:
    """Construct and configure the complete StockSense FastAPI application."""
    settings = get_settings()

    application = FastAPI(
        title=f"{settings.app_name} API",
        description="Smart Inventory & Demand Forecasting Platform for SMEs.",
        version="1.0.0",
        docs_url="/api/docs",
        redoc_url="/api/redoc",
        openapi_url="/api/openapi.json",
    )

    # Restrict cross-origin browser API calls to configured origins
    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Translate uncaught domain exceptions into structured JSON error responses
    @application.exception_handler(StockSenseError)
    async def domain_exception_handler(_request: Request, exc: StockSenseError) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.message})

    # Lightweight readiness endpoint for container orchestration and uptime checks
    @application.get("/health", tags=["System"])
    def health_check() -> dict:
        return {"status": "healthy", "service": settings.app_name, "environment": settings.app_env}

    # Serve static CSS/JS assets under /static
    application.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    # Mount versioned REST API routers
    api_prefix = "/api/v1"
    for module_router in (
        auth.router,
        users.router,
        categories.router,
        suppliers.router,
        products.router,
        inventory.router,
        sales.router,
        dashboard.router,
        forecasts.router,
        notifications.router,
        reports.router,
    ):
        application.include_router(module_router, prefix=api_prefix)

    # Mount server-rendered Jinja2 HTML views at the root
    application.include_router(web_router)

    return application


app = create_app()
