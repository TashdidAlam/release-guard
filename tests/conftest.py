import boto3
import pytest
from fastapi.testclient import TestClient
from moto import mock_aws

from app.config import Settings
from app.main import create_app
from scripts.create_local_tables import create_tables

REGION = "us-east-1"
SETTINGS = {
    "environment": "test",
    "commit": "abc1234",
    "region": REGION,
    "orders_table": "orders-test",
    "products_table": "orders-test-products",
}


@pytest.fixture
def make_client(monkeypatch):
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    monkeypatch.delenv("AWS_PROFILE", raising=False)

    def build(chaos_enabled: bool = False, **kwargs) -> TestClient:
        settings = Settings(**SETTINGS, chaos_enabled=chaos_enabled)
        return TestClient(create_app(settings), **kwargs)

    with mock_aws():
        create_tables(
            boto3.client("dynamodb", region_name=REGION),
            SETTINGS["orders_table"],
            SETTINGS["products_table"],
        )
        yield build


@pytest.fixture
def client(make_client):
    return make_client()


@pytest.fixture
def shop(client):
    for product in (
        {"id": "KEY-75", "name": "Keyboard", "price_cents": 8900, "stock": 10},
        {"id": "MOU-WL", "name": "Mouse", "price_cents": 3450, "stock": 3},
    ):
        assert client.post("/products", json=product).status_code == 201
    return client
