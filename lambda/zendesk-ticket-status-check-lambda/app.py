import json
import os
import logging
import boto3

logger = logging.getLogger()
logger.setLevel(logging.INFO)

ssm = boto3.client("ssm")
ddb_default = boto3.resource("dynamodb")
ddb_us_east_1 = boto3.resource("dynamodb", region_name="us-east-1")
s3 = boto3.client("s3")


def _get_table_name():
    param_name = os.environ.get("TABLE_NAME_PARAM")
    if not param_name:
        return None
    resp = ssm.get_parameter(Name=param_name)
    return resp["Parameter"]["Value"]


def _scan_calsaws_demo_first5():
    table = ddb_us_east_1.Table("calsaws_demo")
    resp = table.scan(Limit=5)
    items = resp.get("Items", [])
    logger.info("calsaws_demo first %d items: %s", len(items), json.dumps(items)[:1000])
    return items


def _fetch_s3_test_object():
    bucket = "amazon-q-scai-datasource"
    key = "data.xlsx"
    # Fetch small header only to validate access
    obj = s3.get_object(Bucket=bucket, Key=key, Range="bytes=0-64")
    size = obj.get("ContentLength", 0)
    logger.info("S3 object %s/%s fetched (first bytes), content-length header: %s", bucket, key, size)
    return True


def lambda_handler(event, context):
    # Optional: resolve default table from SSM (existing behavior retained)
    default_table_name = _get_table_name()
    if default_table_name:
        table = ddb_default.Table(default_table_name)
        try:
            _ = table.scan(Limit=1)
        except Exception:
            pass

    # Required test operations
    items = []
    s3_ok = False
    try:
        items = _scan_calsaws_demo_first5()
    except Exception as e:
        logger.exception("Failed to scan calsaws_demo: %s", e)

    try:
        s3_ok = _fetch_s3_test_object()
    except Exception as e:
        logger.exception("Failed to fetch S3 object: %s", e)

    return {
        "statusCode": 200,
        "body": json.dumps({
            "message": "Diagnostics complete",
            "calsaws_demo_first5": items,
            "s3_fetch_ok": s3_ok,
        })
    }
