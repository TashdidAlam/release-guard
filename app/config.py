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


def load_settings() -> Settings:
    return Settings(
        environment=os.getenv("APP_ENV", "local"),
        commit=os.getenv("GIT_COMMIT", "unknown"),
        region=os.getenv("AWS_REGION", "us-east-1"),
        orders_table=os.getenv("ORDERS_TABLE", "orders-local"),
        products_table=os.getenv("PRODUCTS_TABLE", "orders-local-products"),
        chaos_enabled=os.getenv("CHAOS_ENABLED", "false").lower() == "true",
    )
