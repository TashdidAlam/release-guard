from http import HTTPMethod

from fastapi import Response
from prometheus_client import (
    CONTENT_TYPE_PLAIN_0_0_4,
    CollectorRegistry,
    Histogram,
    generate_latest,
)

MONITORING_ROUTES = {"/health", "/metrics"}

# A release is judged at 500 ms, so 0.5 has to be one of the bounds.
DURATION_BUCKETS = (0.01, 0.025, 0.05, 0.1, 0.2, 0.3, 0.4, 0.5, 0.75, 1, 2.5, 5, 10)


class Metrics:
    def __init__(self) -> None:
        self._registry = CollectorRegistry()
        self._duration = Histogram(
            "http_request_duration_seconds",
            "Time to answer HTTP requests",
            ["method", "route", "status"],
            buckets=DURATION_BUCKETS,
            registry=self._registry,
        )

    def record(self, method: str, route: str, status: int, seconds: float) -> None:
        # Clients can send any method name, and each new one would add a time series.
        known_method = method if method in HTTPMethod else "other"
        self._duration.labels(known_method, route, status).observe(seconds)

    def response(self) -> Response:
        return Response(generate_latest(self._registry), media_type=CONTENT_TYPE_PLAIN_0_0_4)
