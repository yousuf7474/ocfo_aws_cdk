import boto3
import os

dynamodb = boto3.client("dynamodb")

# set your DynamoDB table name
TABLE_NAME = os.getenv("VIP_TABLE", "dc-vip-check-dynamodb")

def lambda_handler(event, context):
    print(event)
    # --- 1. extract attributes sent from Amazon Connect ---
    attributes = event.get("Details", {}).get("ContactData", {}).get("Attributes", {})
    lob   = attributes.get("LOB", "").strip()
    phone = attributes.get("PHONE", "").strip()

    print(f"Received from Connect → LOB: {lob}, PHONE: {phone}")

    # --- 2. validate inputs ---
    if not lob or not phone:
        return {"isVIP": False, "error": "Missing LOB or PHONE in attributes"}

    # --- 3. build DynamoDB key ---
    key = {
        "LOB":   {"S": lob},
        "PHONE": {"S": phone}
    }

    # --- 4. check DynamoDB ---
    try:
        resp = dynamodb.get_item(TableName=TABLE_NAME, Key=key)
        found = "Item" in resp
        return {"isVIP": found}
    except Exception as e:
        print(f"Error checking DynamoDB: {e}")
        return {"isVIP": False, "error": str(e)}
