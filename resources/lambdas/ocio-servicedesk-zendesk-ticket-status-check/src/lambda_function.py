import os
import json
import base64
import urllib.request
import urllib.error

# --- Zendesk Config ---
ZENDESK_DOMAIN = os.getenv("ZENDESK_DOMAIN")  # e.g., "mycompany.zendesk.com"
ZENDESK_EMAIL  = os.getenv("ZENDESK_EMAIL")
ZENDESK_TOKEN  = os.getenv("ZENDESK_TOKEN")

HTTP_TIMEOUT_SECS = 6


# ---------- Helper functions ----------

def extract_ticket_id(event: dict) -> str | None:
    """Extract ticket_id from Connect event."""
    details = event.get("Details", {})
    attrs = details.get("ContactData", {}).get("Attributes", {}) or {}
    params = details.get("Parameters", {}) or {}
    return (attrs.get("ticket_id") or params.get("ticket_id") or "").strip() or None


def get_ticket_status(ticket_id: str):
    """Call Zendesk API and return tuple: (isTicket, status, http_code, error_msg)."""
    if not all([ZENDESK_DOMAIN, ZENDESK_EMAIL, ZENDESK_TOKEN]):
        return (False, "unknown", None, "Missing Zendesk environment variables")

    url = f"https://{ZENDESK_DOMAIN}/api/v2/tickets/{ticket_id}.json"

    # Basic auth header: email/token:apitoken
    auth_str = f"{ZENDESK_EMAIL}/token:{ZENDESK_TOKEN}"
    basic_auth = base64.b64encode(auth_str.encode("utf-8")).decode("utf-8")

    req = urllib.request.Request(
        url,
        method="GET",
        headers={
            "Authorization": f"Basic {basic_auth}",
            "Content-Type": "application/json",
        },
    )

    try:
        with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT_SECS) as resp:
            http_code = resp.getcode()
            body = resp.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        # HTTP error from Zendesk
        http_code = e.code
        error_text = e.read().decode("utf-8") if e.fp else str(e)
        return (False, "unknown", http_code, error_text)
    except urllib.error.URLError as e:
        # Network error / timeout
        return (False, "unknown", None, f"URLError: {e}")

    if http_code == 200:
        data = json.loads(body)
        status = (data.get("ticket") or {}).get("status", "unknown")
        return (True, status, http_code, None)
    else:
        return (False, "unknown", http_code, body)


def build_response(ticket_id: str, is_ticket: bool, status: str, http_code: int | None, error: str | None):
    """Format output for Amazon Connect."""
    resp = {
        "ticket_id": ticket_id,
        "status": status,
        "isTicket": is_ticket
    }
    if http_code is not None:
        resp["http"] = http_code
    if error:
        resp["error"] = error
    return resp


# ---------- Lambda Entrypoint ----------

def lambda_handler(event, context):
    ticket_id = extract_ticket_id(event)
    if not ticket_id:
        return build_response("", False, "unknown", None, "missing ticket_id")

    is_ticket, status, http_code, error_msg = get_ticket_status(ticket_id)

    print(f"[Zendesk Lookup] ticket_id={ticket_id}, status={status}, http={http_code}, error={error_msg}")

    return build_response(ticket_id, is_ticket, status, http_code, error_msg)
