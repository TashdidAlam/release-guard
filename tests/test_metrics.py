from prometheus_client.parser import text_string_to_metric_families


def samples(client, suffix, **labels):
    text = client.get("/metrics").text
    return {
        tuple(sorted(sample.labels.items())): sample.value
        for family in text_string_to_metric_families(text)
        for sample in family.samples
        if sample.name == f"http_request_duration_seconds_{suffix}"
        and labels.items() <= sample.labels.items()
    }


def count(client, **labels):
    return sum(samples(client, "count", **labels).values())


def test_requests_are_counted_by_method_route_and_status(client):
    client.get("/products")
    client.get("/products")
    client.post("/products", json={})
    assert count(client, method="GET", route="/products", status="200") == 2
    assert count(client, method="POST", route="/products", status="422") == 1
    assert count(client) == 3


def test_route_template_is_used_instead_of_the_path(client):
    client.get("/orders/first-user-input")
    client.get("/orders/second-user-input")
    client.get("/no-such-page")
    assert count(client, route="/orders/{order_id}", status="422") == 2
    assert count(client, route="unmatched", status="404") == 1
    assert "user-input" not in client.get("/metrics").text


def test_unknown_methods_share_one_label(client):
    client.request("MADEUP", "/products")
    assert count(client, method="other", status="405") == 1
    assert "MADEUP" not in client.get("/metrics").text


def test_monitoring_requests_are_not_counted(client):
    client.get("/health")
    client.get("/metrics")
    assert count(client) == 0


def test_unexpected_errors_are_counted(client, monkeypatch):
    def fail(_):
        raise RuntimeError

    monkeypatch.setattr("app.store.Store.list_products", fail)
    client.get("/products")
    assert count(client, route="/products", status="500") == 1


def test_duration_has_a_bucket_at_the_release_limit(client):
    client.get("/version")
    assert sum(samples(client, "bucket", route="/version", le="0.5").values()) == 1


def test_metrics_format(client):
    response = client.get("/metrics")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/plain; version=0.0.4")
