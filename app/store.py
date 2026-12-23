from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

import boto3
from boto3.dynamodb.conditions import Attr, Key
from botocore.config import Config
from botocore.exceptions import ClientError

from app.models import NEXT_STATUSES, DaySales, NewOrder, Order, Product, Status, Summary

ORDER_LIST_LIMIT = 200
LOW_STOCK = 5
SUMMARY_DAYS = 7

# The defaults wait up to 60 seconds four times. A few such requests block the whole app.
QUICK_FAILURE = Config(
    connect_timeout=1, read_timeout=2, retries={"mode": "standard", "total_max_attempts": 2}
)

# All orders share one partition of the by_date index, so they can be read newest first.
ORDER_KIND = "order"


class NotFoundError(Exception):
    pass


class ConflictError(Exception):
    pass


def now() -> str:
    return datetime.now(UTC).isoformat()


def failed_items(error: ClientError) -> list[int]:
    reasons = error.response.get("CancellationReasons", [])
    return [i for i, reason in enumerate(reasons) if reason["Code"] == "ConditionalCheckFailed"]


class Store:
    def __init__(self, orders_table: str, products_table: str, region: str) -> None:
        dynamodb = boto3.resource("dynamodb", region_name=region, config=QUICK_FAILURE)
        self._client = dynamodb.meta.client
        self._orders = dynamodb.Table(orders_table)
        self._products = dynamodb.Table(products_table)

    def list_products(self) -> list[Product]:
        products = [Product.model_validate(item) for item in self._pages(self._products.scan)]
        return sorted(products, key=lambda product: product.name)

    def create_product(self, product: Product) -> Product:
        try:
            self._products.put_item(
                Item=product.model_dump(), ConditionExpression=Attr("id").not_exists()
            )
        except self._client.exceptions.ConditionalCheckFailedException:
            raise ConflictError(f"{product.id} already exists") from None
        return product

    def restock(self, product_id: str, quantity: int) -> Product:
        try:
            result = self._products.update_item(
                Key={"id": product_id},
                UpdateExpression="SET stock = stock + :quantity",
                ConditionExpression=Attr("id").exists(),
                ExpressionAttributeValues={":quantity": quantity},
                ReturnValues="ALL_NEW",
            )
        except self._client.exceptions.ConditionalCheckFailedException:
            raise NotFoundError("Product not found") from None
        return Product.model_validate(result["Attributes"])

    def list_orders(self) -> list[Order]:
        result = self._orders.query(
            IndexName="by_date",
            KeyConditionExpression=Key("kind").eq(ORDER_KIND),
            ScanIndexForward=False,
            Limit=ORDER_LIST_LIMIT,
        )
        return [Order.model_validate(item) for item in result["Items"]]

    def get_order(self, order_id: str) -> Order:
        item = self._orders.get_item(Key={"id": order_id}, ConsistentRead=True).get("Item")
        if item is None:
            raise NotFoundError("Order not found")
        return Order.model_validate(item)

    def create_order(self, new_order: NewOrder) -> Order:
        lines = []
        for line in new_order.lines:
            item = self._products.get_item(Key={"id": line.product_id}).get("Item")
            if item is None:
                raise NotFoundError(f"Product {line.product_id} not found")
            product = Product.model_validate(item)
            lines.append(
                {**line.model_dump(), "name": product.name, "price_cents": product.price_cents}
            )

        created_at = now()
        order = Order(
            id=str(uuid4()),
            customer=new_order.customer,
            lines=lines,
            total_cents=sum(line["price_cents"] * line["quantity"] for line in lines),
            status=Status.NEW,
            created_at=created_at,
            history=[{"status": Status.NEW, "at": created_at}],
        )
        item = {**order.model_dump(mode="json"), "kind": ORDER_KIND}
        changes = [self._stock_change(line["product_id"], -line["quantity"]) for line in lines]
        changes.append({"Put": {"TableName": self._orders.name, "Item": item}})
        try:
            self._client.transact_write_items(TransactItems=changes)
        except self._client.exceptions.TransactionCanceledException as error:
            names = [lines[i]["name"] for i in failed_items(error) if i < len(lines)]
            if names:
                raise ConflictError(f"Not enough stock: {', '.join(names)}") from None
            raise ConflictError("Someone else changed the stock, please try again") from None
        return order

    def change_status(self, order_id: str, status: Status) -> Order:
        order = self.get_order(order_id)
        if status not in NEXT_STATUSES[order.status]:
            raise ConflictError(f"A {order.status} order can't become {status}")

        changes = [
            {
                "Update": {
                    "TableName": self._orders.name,
                    "Key": {"id": order_id},
                    "UpdateExpression": (
                        "SET #status = :status, history = list_append(history, :event)"
                    ),
                    "ConditionExpression": "#status = :current",
                    "ExpressionAttributeNames": {"#status": "status"},
                    "ExpressionAttributeValues": {
                        ":status": status.value,
                        ":current": order.status.value,
                        ":event": [{"status": status.value, "at": now()}],
                    },
                }
            }
        ]
        if status == Status.CANCELLED:
            changes += [self._stock_change(line.product_id, line.quantity) for line in order.lines]
        try:
            self._client.transact_write_items(TransactItems=changes)
        except self._client.exceptions.TransactionCanceledException:
            raise ConflictError("Someone else changed this order, please reload") from None
        return self.get_order(order_id)

    def summary(self) -> Summary:
        today = datetime.now(UTC).date()
        dates = [today - timedelta(days=i) for i in reversed(range(SUMMARY_DAYS))]
        recent = [
            Order.model_validate(item)
            for item in self._pages(
                self._orders.query,
                IndexName="by_date",
                KeyConditionExpression=Key("kind").eq(ORDER_KIND)
                & Key("created_at").gte(dates[0].isoformat()),
            )
        ]
        return Summary(
            to_pack=self._count(Status.NEW),
            to_ship=self._count(Status.PACKED),
            days=[self._day_sales(day, recent) for day in dates],
            low_stock=[product for product in self.list_products() if product.stock <= LOW_STOCK],
        )

    @staticmethod
    def _day_sales(day: date, orders: list[Order]) -> DaySales:
        sold = [
            order
            for order in orders
            if order.created_at.startswith(day.isoformat()) and order.status != Status.CANCELLED
        ]
        return DaySales(
            date=day.isoformat(),
            orders=len(sold),
            revenue_cents=sum(order.total_cents for order in sold),
        )

    def _count(self, status: Status) -> int:
        pages = self._raw_pages(
            self._orders.query,
            IndexName="by_date",
            KeyConditionExpression=Key("kind").eq(ORDER_KIND),
            FilterExpression=Attr("status").eq(status.value),
            Select="COUNT",
        )
        return sum(page["Count"] for page in pages)

    def _stock_change(self, product_id: str, change: int) -> dict:
        update = {
            "TableName": self._products.name,
            "Key": {"id": product_id},
            "UpdateExpression": "SET stock = stock + :change",
            "ConditionExpression": "attribute_exists(id)",
            "ExpressionAttributeValues": {":change": change},
        }
        if change < 0:
            update["ConditionExpression"] = "stock >= :needed"
            update["ExpressionAttributeValues"][":needed"] = -change
        return {"Update": update}

    def _pages(self, operation, **kwargs) -> Iterator[dict]:
        for page in self._raw_pages(operation, **kwargs):
            yield from page["Items"]

    @staticmethod
    def _raw_pages(operation, **kwargs) -> Iterator[dict]:
        while True:
            page = operation(**kwargs)
            yield page
            if "LastEvaluatedKey" not in page:
                return
            kwargs["ExclusiveStartKey"] = page["LastEvaluatedKey"]
