"""Регистрирует функцию и конфигурацию Kinesis event source mapping в Moto."""
import argparse
import io
import json
import zipfile
from pathlib import Path

import boto3
from botocore.exceptions import ClientError, ParamValidationError

parser = argparse.ArgumentParser()
parser.add_argument("--stream", default="ticks")
parser.add_argument("--parallel", type=int, default=5)
args = parser.parse_args()

iam = boto3.client("iam")
lam = boto3.client("lambda")
kin = boto3.client("kinesis")
stream = kin.describe_stream_summary(StreamName=args.stream)["StreamDescriptionSummary"]["StreamARN"]
role_name = "quantflow-lab10-lambda"
try:
    role = iam.create_role(RoleName=role_name, AssumeRolePolicyDocument=json.dumps({
        "Version": "2012-10-17", "Statement": [{"Effect": "Allow",
            "Principal": {"Service": "lambda.amazonaws.com"}, "Action": "sts:AssumeRole"}],
    }))["Role"]
except iam.exceptions.EntityAlreadyExistsException:
    role = iam.get_role(RoleName=role_name)["Role"]
iam.put_role_policy(RoleName=role_name, PolicyName="ReadLabStream", PolicyDocument=json.dumps({
    "Version": "2012-10-17", "Statement": [{"Effect": "Allow", "Resource": stream,
        "Action": ["kinesis:DescribeStream", "kinesis:DescribeStreamSummary", "kinesis:ListShards",
                   "kinesis:GetShardIterator", "kinesis:GetRecords"]}],
}))

archive = io.BytesIO()
with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as bundle:
    bundle.write(Path(__file__).with_name("lambda_handler.py"), "lambda_handler.py")
function = "quantflow-anomalies"
try:
    lam.create_function(FunctionName=function, Runtime="python3.12", Role=role["Arn"],
                        Handler="lambda_handler.handler", Code={"ZipFile": archive.getvalue()})
except lam.exceptions.ResourceConflictException:
    lam.update_function_code(FunctionName=function, ZipFile=archive.getvalue())

options = dict(BatchSize=100, MaximumBatchingWindowInSeconds=5, Enabled=False)
existing = lam.list_event_source_mappings(FunctionName=function, EventSourceArn=stream)["EventSourceMappings"]
try:
    if existing:
        mapping = lam.update_event_source_mapping(UUID=existing[0]["UUID"],
                                                   ParallelizationFactor=args.parallel, **options)
    else:
        mapping = lam.create_event_source_mapping(FunctionName=function, EventSourceArn=stream,
                                                  StartingPosition="TRIM_HORIZON",
                                                  ParallelizationFactor=args.parallel, **options)
except (ClientError, ParamValidationError) as error:
    if args.parallel != 11:
        raise
    print(f"коэффициент 11: отклонён ({error})")
else:
    fields = ("UUID", "State", "BatchSize", "MaximumBatchingWindowInSeconds",
              "ParallelizationFactor", "EventSourceArn")
    print(json.dumps({key: mapping.get(key) for key in fields}, ensure_ascii=False))
    if args.parallel == 11:
        print("коэффициент 11: запрос принят эмулятором")
