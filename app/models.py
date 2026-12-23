from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
Sku = Annotated[str, StringConstraints(pattern=r"^[A-Z0-9-]{3,20}$")]
Quantity = Annotated[int, Field(ge=1, le=1000)]


class Status(StrEnum):
    NEW = "new"
    PACKED = "packed"
    SHIPPED = "shipped"
    CANCELLED = "cancelled"


NEXT_STATUSES = {
    Status.NEW: {Status.PACKED, Status.CANCELLED},
    Status.PACKED: {Status.SHIPPED, Status.CANCELLED},
    Status.SHIPPED: set(),
    Status.CANCELLED: set(),
}


class Product(BaseModel):
    id: Sku
    name: Name
    price_cents: int = Field(ge=1, le=10_000_000)
    stock: int = Field(ge=0, le=100_000)


class Restock(BaseModel):
    quantity: Quantity


class NewLine(BaseModel):
    product_id: Sku
    quantity: Quantity


class NewOrder(BaseModel):
    customer: Name
    lines: list[NewLine] = Field(min_length=1, max_length=10)

    @field_validator("lines")
    @classmethod
    def products_are_unique(cls, lines: list[NewLine]) -> list[NewLine]:
        if len({line.product_id for line in lines}) != len(lines):
            raise ValueError("each product can only be listed once")
        return lines


class Line(NewLine):
    name: str
    price_cents: int


class Event(BaseModel):
    status: Status
    at: str


class Order(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    customer: str
    lines: list[Line]
    total_cents: int
    status: Status
    created_at: str
    history: list[Event]


class StatusChange(BaseModel):
    status: Status


class DaySales(BaseModel):
    date: str
    orders: int
    revenue_cents: int


class Summary(BaseModel):
    to_pack: int
    to_ship: int
    days: list[DaySales]
    low_stock: list[Product]
