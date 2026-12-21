"""Условная замена записи DynamoDB с учётом записей старой схемы без версии."""
from botocore.exceptions import ClientError


def read(table, key):
    return table.get_item(Key=key, ConsistentRead=True).get("Item", {})


def write(table, item, previous):
    version = previous.get("version")
    request = {
        "Item": {**item, "version": 1 if version is None else version + 1},
        "ExpressionAttributeNames": {"#v": "version"},
        "ConditionExpression": "attribute_not_exists(#v)",
    }
    if version is not None:
        request["ConditionExpression"] = "#v = :expected"
        request["ExpressionAttributeValues"] = {":expected": version}
    try:
        table.put_item(**request)
    except ClientError as error:
        if error.response["Error"]["Code"] != "ConditionalCheckFailedException":
            raise
        return False
    return True


def ensure_table(resource, name, key_types):
    try:
        table = resource.create_table(
            TableName=name, BillingMode="PAY_PER_REQUEST",
            KeySchema=[{"AttributeName": key, "KeyType": kind}
                       for key, kind in zip(key_types, ("HASH", "RANGE"))],
            AttributeDefinitions=[{"AttributeName": key, "AttributeType": kind}
                                  for key, kind in key_types.items()],
        )
        table.wait_until_exists()
        return table
    except resource.meta.client.exceptions.ResourceInUseException:
        return resource.Table(name)
