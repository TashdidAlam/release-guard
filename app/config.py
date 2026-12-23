import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    environment: str
    commit: str
    region: str
    orders_table: str
    products_table: str
    chaos_enabled: bool
    fault_error_rate: float = 0
    fault_slow_rate: float = 0
    fault_slow_seconds: float = 1

    def __post_init__(self) -> None:
        for name in ("fault_error_rate", "fault_slow_rate"):
            if not 0 <= getattr(self, name) <= 1:
                raise ValueError(f"{name} must be between 0 and 1")
        if not 0 <= self.fault_slow_seconds <= 30:
            raise ValueError("fault_slow_seconds must be between 0 and 30")


def load_settings() -> Settings:
    return Settings(
        environment=os.getenv("APP_ENV", "local"),
        commit=os.getenv("GIT_COMMIT", "unknown"),
        region=os.getenv("AWS_REGION", "us-east-1"),
        orders_table=os.getenv("ORDERS_TABLE", "orders-local"),
        products_table=os.getenv("PRODUCTS_TABLE", "orders-local-products"),
        chaos_enabled=os.getenv("CHAOS_ENABLED", "false").lower() == "true",
        fault_error_rate=float(os.getenv("FAULT_ERROR_RATE", "0")),
        fault_slow_rate=float(os.getenv("FAULT_SLOW_RATE", "0")),
        fault_slow_seconds=float(os.getenv("FAULT_SLOW_SECONDS", "1")),
    )
