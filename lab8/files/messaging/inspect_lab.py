"""Снимки состояния Moto для отчёта и проверка доставки события report.ready."""
import argparse
import json

import boto3

parser = argparse.ArgumentParser()
commands = parser.add_subparsers(dest="command", required=True)
commands.add_parser("subscribe")
commands.add_parser("notifications")
report = commands.add_parser("report")
report.add_argument("bucket")
report.add_argument("symbol")
table = commands.add_parser("table")
table.add_argument("name")
args = parser.parse_args()

if args.command == "table":
    client = boto3.client("dynamodb")
    rows = [item for page in client.get_paginator("scan").paginate(TableName=args.name)
            for item in page["Items"]]
    print(json.dumps(sorted(rows, key=lambda row: (row["symbol"]["S"],
                                                   int(row["window_start"]["N"]))),
                     sort_keys=True, indent=2))
elif args.command == "report":
    s3 = boto3.client("s3")
    key = f"reports/{args.symbol}/report.json"
    listing = s3.list_objects_v2(Bucket=args.bucket)
    print("объекты:", [obj["Key"] for obj in listing.get("Contents", [])])
    print(s3.get_object(Bucket=args.bucket, Key=key)["Body"].read().decode())
else:
    sqs = boto3.client("sqs")
    url = sqs.create_queue(QueueName="report-audit")["QueueUrl"]
    if args.command == "subscribe":
        sns = boto3.client("sns")
        topic = sns.create_topic(Name="reports-ready")["TopicArn"]
        arn = sqs.get_queue_attributes(QueueUrl=url, AttributeNames=["QueueArn"])["Attributes"]["QueueArn"]
        print(sns.subscribe(TopicArn=topic, Protocol="sqs", Endpoint=arn,
                            Attributes={"RawMessageDelivery": "true"})["SubscriptionArn"])
    else:
        messages = sqs.receive_message(QueueUrl=url, MaxNumberOfMessages=10).get("Messages", [])
        assert messages, "очередь report-audit пуста"
        for message in messages:
            event = json.loads(message["Body"])
            assert event["event"] == "report.ready"
            print(json.dumps(event))
            sqs.delete_message(QueueUrl=url, ReceiptHandle=message["ReceiptHandle"])
