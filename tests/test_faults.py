import random
import time

import pytest

from app.config import load_settings


def test_faults_are_off_by_default(monkeypatch):
    for name in ("FAULT_ERROR_RATE", "FAULT_SLOW_RATE", "FAULT_SLOW_SECONDS"):
        monkeypatch.delenv(name, raising=False)
    settings = load_settings()
    assert settings.fault_error_rate == 0
    assert settings.fault_slow_rate == 0


def test_faults_are_read_from_the_environment(monkeypatch):
    monkeypatch.setenv("FAULT_ERROR_RATE", "0.2")
    monkeypatch.setenv("FAULT_SLOW_RATE", "0.3")
    monkeypatch.setenv("FAULT_SLOW_SECONDS", "1.5")
    settings = load_settings()
    assert settings.fault_error_rate == 0.2
    assert settings.fault_slow_rate == 0.3
    assert settings.fault_slow_seconds == 1.5


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("FAULT_ERROR_RATE", "20"),
        ("FAULT_SLOW_RATE", "-0.1"),
        ("FAULT_SLOW_RATE", "nan"),
        ("FAULT_SLOW_SECONDS", "60"),
    ],
)
def test_invalid_fault_settings_stop_the_app(monkeypatch, name, value):
    monkeypatch.setenv(name, value)
    with pytest.raises(ValueError, match=name.lower()):
        load_settings()


def test_error_rate_fails_a_share_of_the_requests(make_client):
    random.seed(1)
    client = make_client(fault_error_rate=0.2)
    codes = [client.get("/version").status_code for _ in range(200)]
    assert set(codes) == {200, 500}
    assert 20 <= codes.count(500) <= 60


def test_failed_requests_change_nothing(make_client, monkeypatch):
    client = make_client(fault_error_rate=1)
    product = {"id": "KEY-75", "name": "Keyboard", "price_cents": 8900, "stock": 10}
    assert client.post("/products", json=product).status_code == 500
    monkeypatch.setattr("app.faults.random.random", lambda: 1)
    assert client.get("/products").json() == []


def test_failed_requests_keep_their_route_in_the_metrics(make_client):
    client = make_client(fault_error_rate=1)
    client.get("/orders/some-id")
    assert 'route="/orders/{order_id}",status="500"' in client.get("/metrics").text


def test_slow_rate_delays_requests(make_client):
    client = make_client(fault_slow_rate=1, fault_slow_seconds=0.3)
    started = time.perf_counter()
    assert client.get("/version").status_code == 200
    assert time.perf_counter() - started > 0.25


def test_monitoring_is_never_affected(make_client):
    client = make_client(fault_error_rate=1, fault_slow_rate=1, fault_slow_seconds=30)
    started = time.perf_counter()
    assert client.get("/health").status_code == 200
    assert client.get("/metrics").status_code == 200
    assert time.perf_counter() - started < 5
