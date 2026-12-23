from uuid import uuid4

import pytest


def place(client, *lines, customer="Ada"):
    body = {
        "customer": customer,
        "lines": [{"product_id": product, "quantity": quantity} for product, quantity in lines],
    }
    return client.post("/orders", json=body)


def move(client, order, status):
    return client.post(f"/orders/{order['id']}/status", json={"status": status})


def stock(client):
    return {product["id"]: product["stock"] for product in client.get("/products").json()}


def test_order_uses_product_prices_and_lowers_stock(shop):
    response = place(shop, ("KEY-75", 2), ("MOU-WL", 1), customer="  Ada  ")
    assert response.status_code == 201
    order = response.json()
    assert order["customer"] == "Ada"
    assert order["total_cents"] == 2 * 8900 + 3450
    assert order["status"] == "new"
    assert stock(shop) == {"KEY-75": 8, "MOU-WL": 2}
    assert shop.get(f"/orders/{order['id']}").json() == order


def test_order_is_all_or_nothing(shop):
    response = place(shop, ("KEY-75", 1), ("MOU-WL", 4))
    assert response.status_code == 409
    assert response.json()["detail"] == "Not enough stock: Mouse"
    assert stock(shop) == {"KEY-75": 10, "MOU-WL": 3}
    assert shop.get("/orders").json() == []


def test_unknown_product(shop):
    assert place(shop, ("NOPE-1", 1)).status_code == 404


def test_orders_are_listed_newest_first(shop):
    for customer in ("first", "second"):
        place(shop, ("KEY-75", 1), customer=customer)
    assert [order["customer"] for order in shop.get("/orders").json()] == ["second", "first"]


@pytest.mark.parametrize(
    "body",
    [
        {"customer": "", "lines": [{"product_id": "KEY-75", "quantity": 1}]},
        {"customer": "Ada", "lines": []},
        {"customer": "Ada", "lines": [{"product_id": "KEY-75", "quantity": 0}]},
        {"customer": "Ada", "lines": [{"product_id": "KEY-75", "quantity": 1}] * 2},
        {"customer": "x" * 81, "lines": [{"product_id": "KEY-75", "quantity": 1}]},
    ],
)
def test_invalid_order_is_rejected(shop, body):
    assert shop.post("/orders", json=body).status_code == 422


def test_order_moves_to_shipped(shop):
    order = place(shop, ("KEY-75", 1)).json()
    assert move(shop, order, "packed").json()["status"] == "packed"
    shipped = move(shop, order, "shipped").json()
    assert [event["status"] for event in shipped["history"]] == ["new", "packed", "shipped"]
    assert stock(shop)["KEY-75"] == 9


@pytest.mark.parametrize(
    "steps", [["shipped"], ["packed", "new"], ["packed", "shipped", "cancelled"]]
)
def test_impossible_status_change(shop, steps):
    order = place(shop, ("KEY-75", 1)).json()
    codes = [move(shop, order, status).status_code for status in steps]
    assert codes[-1] == 409
    assert set(codes[:-1]) <= {200}


def test_cancelling_returns_stock_once(shop):
    order = place(shop, ("KEY-75", 4)).json()
    assert move(shop, order, "cancelled").status_code == 200
    assert move(shop, order, "cancelled").status_code == 409
    assert stock(shop)["KEY-75"] == 10


def test_unknown_order(client):
    assert client.get(f"/orders/{uuid4()}").status_code == 404
    assert client.get("/orders/not-a-uuid").status_code == 422


def test_products(shop):
    duplicate = {"id": "KEY-75", "name": "Other", "price_cents": 1, "stock": 1}
    assert shop.post("/products", json=duplicate).status_code == 409
    assert shop.post("/products", json={**duplicate, "id": "bad id"}).status_code == 422
    assert shop.post("/products/KEY-75/restock", json={"quantity": 5}).json()["stock"] == 15
    assert shop.post("/products/NOPE-1/restock", json={"quantity": 5}).status_code == 404


def test_sample_products_can_be_added_twice(client):
    first = client.post("/products/samples").json()
    assert len(first) == 8
    assert client.post("/products/samples").json() == first


def test_summary(shop):
    place(shop, ("KEY-75", 1))
    packed = place(shop, ("MOU-WL", 1)).json()
    move(shop, packed, "packed")
    cancelled = place(shop, ("KEY-75", 2)).json()
    move(shop, cancelled, "cancelled")

    summary = shop.get("/summary").json()
    assert (summary["to_pack"], summary["to_ship"]) == (1, 1)
    assert len(summary["days"]) == 7
    assert summary["days"][-1]["orders"] == 2
    assert summary["days"][-1]["revenue_cents"] == 8900 + 3450
    assert [product["id"] for product in summary["low_stock"]] == ["MOU-WL"]
