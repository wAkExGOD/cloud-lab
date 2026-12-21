"""Наблюдение повторных доставок SQS и фильтрации SNS на свежих очередях."""
import argparse
import json
import time
from uuid import uuid4

import boto3

from common import NATO

parser = argparse.ArgumentParser()
parser.add_argument("--max-receive", type=int, choices=(2, 3), default=2)
parser.add_argument("--symbol", choices=NATO, default="ALFA")
args = parser.parse_args()
suffix = uuid4().hex[:8]

sqs = boto3.client("sqs")
sns = boto3.client("sns")


def queue(name, attributes=None):
    url = sqs.create_queue(QueueName=f"{name}-{suffix}", Attributes=attributes or {})["QueueUrl"]
    arn = sqs.get_queue_attributes(QueueUrl=url, AttributeNames=["QueueArn"])["Attributes"]["QueueArn"]
    return url, arn


dlq, dlq_arn = queue("orders-dlq")
main, _ = queue("orders-main", {
    "VisibilityTimeout": "2",
    "RedrivePolicy": json.dumps({"deadLetterTargetArn": dlq_arn, "maxReceiveCount": args.max_receive}),
})
sqs.send_message(QueueUrl=main, MessageBody="broken-order")
print(f"maxReceiveCount={args.max_receive}")
for attempt in range(1, args.max_receive + 2):
    messages = sqs.receive_message(QueueUrl=main, MessageSystemAttributeNames=["ApproximateReceiveCount"]).get("Messages", [])
    if messages:
        print(f"опрос {attempt}: сообщение получено, ReceiveCount={messages[0]['Attributes']['ApproximateReceiveCount']}")
    else:
        print(f"опрос {attempt}: исходная очередь пуста")
    if attempt == 1:
        immediate = sqs.receive_message(QueueUrl=main).get("Messages", [])
        print(f"немедленный повторный опрос: {len(immediate)} сообщений")
        assert not immediate
    if attempt <= args.max_receive:
        assert len(messages) == 1
        time.sleep(2.2)
    else:
        assert not messages
moved = sqs.receive_message(QueueUrl=dlq).get("Messages", [])
assert len(moved) == 1 and moved[0]["Body"] == "broken-order"
print("в очереди недоставленных:", len(moved), moved[0]["Body"])

topic = sns.create_topic(Name=f"alerts-filtered-{suffix}")["TopicArn"]
urls = {}
for name, policy in (("high-risk", {"severity": ["high"]}), ("all-events", None),
                     ("selected-symbol", {"symbol": [args.symbol]})):
    url, arn = queue(name)
    attrs = {"RawMessageDelivery": "true"}
    if policy:
        attrs["FilterPolicy"] = json.dumps(policy)
    sns.subscribe(TopicArn=topic, Protocol="sqs", Endpoint=arn, Attributes=attrs)
    urls[name] = url
other = next(symbol for symbol in NATO if symbol != args.symbol)
events = [(args.symbol, "low"), (args.symbol, "high"), (other, "high")]
for symbol, severity in events:
    event = {"symbol": symbol, "severity": severity}
    sns.publish(TopicArn=topic, Message=json.dumps(event), MessageAttributes={
        key: {"DataType": "String", "StringValue": value} for key, value in event.items()
    })
expected = {"high-risk": events[1:], "all-events": events, "selected-symbol": events[:2]}
for name, url in urls.items():
    received = sqs.receive_message(QueueUrl=url, MaxNumberOfMessages=10).get("Messages", [])
    bodies = [json.loads(message["Body"]) for message in received]
    assert sorted((body["symbol"], body["severity"]) for body in bodies) == sorted(expected[name])
    print(f"очередь {name}: {len(bodies)} сообщ. {bodies}")
