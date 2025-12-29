import json

def lambda_handler(event, context):
    # Log the incoming event (check CloudWatch once to confirm where the value is)
    print("Incoming event:", json.dumps(event))

    contact_data = event.get("Details", {}).get("ContactData", {})

    # 1) Preferred: Parameters (from Invoke Lambda block mapping)
    params = contact_data.get("Parameters", {}) or {}
    raw = params.get("queue_wait_time_seconds")

    # 2) Fallback: Attributes (if you stored it as a contact attribute)
    if raw is None:
        attrs = contact_data.get("Attributes", {}) or {}
        raw = attrs.get("queue_wait_time_seconds")  # your attribute name

    # Parse to int safely
    try:
        seconds = int(float(raw)) if raw is not None else 0
    except Exception:
        seconds = 0

    # Convert to speech
    if seconds < 60:
        wait_time_speech = f"{seconds} seconds"
    else:
        minutes = max(1, round(seconds / 60))
        wait_time_speech = "1 minute" if minutes == 1 else f"{minutes} minutes"

    return {"wait_time_speech": wait_time_speech}
