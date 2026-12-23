import logging
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.config import Settings, load_settings
from app.faults import fault_injector
from app.logs import log, setup_logging
from app.metrics import MONITORING_ROUTES, Metrics
from app.models import NewOrder, Order, Product, Restock, Sku, StatusChange, Summary
from app.samples import SAMPLE_PRODUCTS
from app.store import ConflictError, NotFoundError, Store

STATIC_DIR = Path(__file__).parent / "static"

SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; base-uri 'none'; form-action 'self'; "
        "frame-ancestors 'none'; object-src 'none'"
    ),
    "Cross-Origin-Resource-Policy": "same-origin",
    "Permissions-Policy": "camera=(), geolocation=(), microphone=()",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
}


@asynccontextmanager
async def lifespan(_: FastAPI):
    setup_logging()
    yield


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or load_settings()
    store = Store(settings.orders_table, settings.products_table, settings.region)
    metrics = Metrics()
    app = FastAPI(
        title="Order desk",
        docs_url=None,
        redoc_url=None,
        lifespan=lifespan,
        dependencies=[Depends(fault_injector(settings))],
    )
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

    @app.middleware("http")
    async def observe_request(request: Request, call_next):
        request_id = str(uuid4())
        started = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:
            log("unhandled_error", logging.ERROR, exc_info=True, request_id=request_id)
            response = JSONResponse({"detail": "Internal server error"}, status_code=500)
        response.headers.update(SECURITY_HEADERS)
        response.headers["X-Request-ID"] = request_id

        # The route template keeps user input out of the logs and metrics.
        route = getattr(request.scope.get("route"), "path", "unmatched")
        if route not in MONITORING_ROUTES:
            seconds = time.perf_counter() - started
            metrics.record(request.method, route, response.status_code, seconds)
            log(
                "request",
                request_id=request_id,
                method=request.method,
                route=route,
                status=response.status_code,
                duration_ms=round(seconds * 1000, 1),
            )
        return response

    @app.exception_handler(NotFoundError)
    async def not_found(_: Request, error: NotFoundError) -> JSONResponse:
        return JSONResponse({"detail": str(error)}, status_code=404)

    @app.exception_handler(ConflictError)
    async def conflict(_: Request, error: ConflictError) -> JSONResponse:
        return JSONResponse({"detail": str(error)}, status_code=409)

    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/metrics", include_in_schema=False)
    def read_metrics() -> Response:
        return metrics.response()

    @app.get("/version")
    def version() -> dict[str, str]:
        return {"commit": settings.commit, "environment": settings.environment}

    @app.get("/summary")
    def summary() -> Summary:
        return store.summary()

    @app.get("/products")
    def list_products() -> list[Product]:
        return store.list_products()

    @app.post("/products", status_code=201)
    def create_product(product: Product) -> Product:
        return store.create_product(product)

    @app.post("/products/samples")
    def add_sample_products() -> list[Product]:
        for product in SAMPLE_PRODUCTS:
            try:
                store.create_product(product)
            except ConflictError:
                continue
        return store.list_products()

    @app.post("/products/{product_id}/restock")
    def restock(product_id: Sku, body: Restock) -> Product:
        return store.restock(product_id, body.quantity)

    @app.get("/orders")
    def list_orders() -> list[Order]:
        return store.list_orders()

    @app.post("/orders", status_code=201)
    def create_order(new_order: NewOrder) -> Order:
        order = store.create_order(new_order)
        log("order_created", order_id=order.id, total_cents=order.total_cents)
        return order

    @app.get("/orders/{order_id}")
    def get_order(order_id: UUID) -> Order:
        return store.get_order(str(order_id))

    @app.post("/orders/{order_id}/status")
    def change_status(order_id: UUID, change: StatusChange) -> Order:
        order = store.change_status(str(order_id), change.status)
        log("order_status_changed", order_id=order.id, status=order.status.value)
        return order

    if settings.chaos_enabled:

        @app.get("/chaos/error")
        def chaos_error() -> None:
            raise HTTPException(status_code=500, detail="Chaos: forced error")

        @app.get("/chaos/slow")
        def chaos_slow(seconds: Annotated[float, Query(ge=0, le=30)] = 5) -> dict[str, float]:
            time.sleep(seconds)
            return {"slept": seconds}

    return app
