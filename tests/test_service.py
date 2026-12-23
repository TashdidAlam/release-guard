import json
import logging

import pytest

from app.logs import JsonFormatter


def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_version(client):
    assert client.get("/version").json() == {"commit": "abc1234", "environment": "test"}


def test_index_has_security_headers(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "default-src 'self'" in response.headers["content-security-policy"]
    assert response.headers["x-content-type-options"] == "nosniff"


def test_requests_are_logged_without_user_input(client, caplog):
    caplog.set_level(logging.INFO, logger="app")
    response = client.get("/orders/not-a-uuid")
    client.get("/health")
    records = [json.loads(JsonFormatter().format(record)) for record in caplog.records]
    assert len(records) == 1
    assert records[0]["event"] == "request"
    assert records[0]["route"] == "/orders/{order_id}"
    assert records[0]["status"] == 422
    assert records[0]["request_id"] == response.headers["x-request-id"]


def test_unexpected_error_is_logged_and_hidden(make_client, caplog, monkeypatch):
    client = make_client()

    def fail(_):
        raise RuntimeError("secret detail")

    monkeypatch.setattr("app.store.Store.list_products", fail)
    response = client.get("/products")
    assert response.status_code == 500
    assert "secret detail" not in response.text
    assert response.headers["x-content-type-options"] == "nosniff"
    assert "unhandled_error" in [record.getMessage() for record in caplog.records]


@pytest.mark.parametrize("path", ["/chaos/error", "/chaos/slow"])
def test_chaos_is_off_by_default(client, path):
    assert client.get(path).status_code == 404


def test_chaos_when_enabled(make_client):
    client = make_client(chaos_enabled=True)
    assert client.get("/chaos/error").status_code == 500
    assert client.get("/chaos/slow", params={"seconds": 0}).json() == {"slept": 0}
    assert client.get("/chaos/slow", params={"seconds": 31}).status_code == 422
