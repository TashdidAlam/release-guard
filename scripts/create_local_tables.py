import os

import boto3
from botocore.config import Config


def create_tables(client, orders_table: str, products_table: str) -> None:
    id_key = {"AttributeName": "id", "KeyType": "HASH"}
    client.create_table(
        TableName=products_table,
        KeySchema=[id_key],
        AttributeDefinitions=[{"AttributeName": "id", "AttributeType": "S"}],
        BillingMode="PAY_PER_REQUEST",
    )
    client.create_table(
        TableName=orders_table,
        KeySchema=[id_key],
        AttributeDefinitions=[
            {"AttributeName": name, "AttributeType": "S"} for name in ("id", "kind", "created_at")
        ],
        GlobalSecondaryIndexes=[
            {
                "IndexName": "by_date",
                "KeySchema": [
                    {"AttributeName": "kind", "KeyType": "HASH"},
                    {"AttributeName": "created_at", "KeyType": "RANGE"},
                ],
                "Projection": {"ProjectionType": "ALL"},
            }
        ],
        BillingMode="PAY_PER_REQUEST",
    )


if __name__ == "__main__":
    dynamodb = boto3.client(
        "dynamodb",
        region_name=os.environ["AWS_REGION"],
        config=Config(retries={"mode": "standard", "total_max_attempts": 8}),
    )
    try:
        create_tables(dynamodb, os.environ["ORDERS_TABLE"], os.environ["PRODUCTS_TABLE"])
        print("Created the tables")
    except dynamodb.exceptions.ResourceInUseException:
        print("The tables already exist")
