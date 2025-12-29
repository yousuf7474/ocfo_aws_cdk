import os
import json
import base64
import logging
from datetime import datetime, timezone
import urllib.request
import urllib.error

logger = logging.getLogger()
logger.setLevel(logging.INFO)

# Environment variables
ZENDESK_BRAND_ID = os.environ.get("ZENDESK_BRAND_ID")
ZENDESK_BRAND_NAME = os.environ.get("ZENDESK_BRAND_NAME")
ZENDESK_DOMAIN = os.environ.get("ZENDESK_DOMAIN")  # e.g. "mycompany.zendesk.com"
ZENDESK_SECRET = os.environ.get("ZENDESK_SECRET")  # API token
ZENDESK_USERNAME = os.environ.get("ZENDESK_USERNAME")  # Zendesk email


def _build_auth_header():
    """Build Basic Auth header for Zendesk."""
    if not (ZENDESK_DOMAIN and ZENDESK_USERNAME and ZENDESK_SECRET):
        raise RuntimeError("Zendesk environment variables are missing.")

    auth_str = f"{ZENDESK_USERNAME}/token:{ZENDESK_SECRET}"
    b64 = base64.b64encode(auth_str.encode("utf-8")).decode("utf-8")
    return f"Basic {b64}"


def _update_zendesk_ticket(ticket_id: str, comment_text: str) -> None:
    """Adds a private note to a Zendesk ticket."""
    url = f"https://{ZENDESK_DOMAIN}/api/v2/tickets/{ticket_id}.json"
    headers = {
        "Content-Type": "application/json",
        "Authorization": _build_auth_header()
    }

    ticket_payload = {
        "comment": {
            "body": comment_text,
            "public": False
        }
    }

    # Optional: Include brand_id if configured
    if ZENDESK_BRAND_ID:
        try:
            ticket_payload["brand_id"] = int(ZENDESK_BRAND_ID)
        except ValueError:
            logger.warning("Invalid ZENDESK_BRAND_ID; ignoring it.")

    payload = {"ticket": ticket_payload}
    data = json.dumps(payload).encode("utf-8")

    req = urllib.request.Request(url, data=data, headers=headers, method="PUT")

    try:
        with urllib.request.urlopen(req) as resp:
            logger.info(f"Zendesk update response: {resp.status} {resp.read().decode('utf-8')}")
    except urllib.error.HTTPError as e:
        logger.error(f"HTTPError {e.code}: {e.read().decode('utf-8', errors='ignore')}")
        raise
    except urllib.error.URLError as e:
        logger.error(f"URLError: {e.reason}")
        raise


def lambda_handler(event, context):
    """
    Expects ticket id in ANY of these locations:

      - Details.ContactData.Attributes.ticketId
      - Details.ContactData.Attributes.ticket_id
      - Details.Parameters.ticketId        (Function input parameters in Connect)
      - event.ticketId                     (manual test events)

    Adds an internal note:
      "Status was checked by caller through self service."
      + metadata (timestamp, ANI, ContactId, brand)
    """

    logger.info(f"Incoming event: {json.dumps(event)}")

    details = event.get("Details", {}) or {}
    contact_data = details.get("ContactData", {}) or {}
    attributes = contact_data.get("Attributes", {}) or {}
    parameters = details.get("Parameters", {}) or {}

    # Try all possible locations for ticket id
    ticket_id = (
        attributes.get("ticketId")      # if you ever map it to this
        or attributes.get("ticket_id")  # your existing contact attribute
        or parameters.get("ticketId")   # from Function input parameters
        or event.get("ticketId")        # manual testing
    )

    if not ticket_id:
        logger.error("ticketId missing.")
        return {"updateStatus": "FAILED", "reason": "NO_TICKET_ID"}

    contact_id = contact_data.get("ContactId", "UNKNOWN")
    ani = contact_data.get("CustomerEndpoint", {}).get("Address", "UNKNOWN")
    now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S %Z")

    # ALWAYS use the same message
    comment_lines = [
        "Status was checked by caller through self service.",
        f"- Time (UTC): {now_utc}",
        f"- ContactId: {contact_id}",
        f"- Caller: {ani}"
    ]

    if ZENDESK_BRAND_NAME:
        comment_lines.append(f"- Brand: {ZENDESK_BRAND_NAME}")

    comment_text = "\n".join(comment_lines)

    try:
        _update_zendesk_ticket(ticket_id, comment_text)
        return {"updateStatus": "SUCCESS", "ticketId": ticket_id}
    except Exception as e:
        logger.exception("Failed to update Zendesk ticket")
        return {"updateStatus": "FAILED", "ticketId": ticket_id, "reason": str(e)}

