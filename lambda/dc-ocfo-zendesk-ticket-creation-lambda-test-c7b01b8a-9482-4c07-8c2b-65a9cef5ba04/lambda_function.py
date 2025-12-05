import os
import json
import base64
import urllib3
from urllib.parse import urlparse

# Single, reusable HTTP client with sane timeouts
http = urllib3.PoolManager(
    timeout=urllib3.Timeout(connect=5.0, read=20.0),
    retries=False
)

# ===== Helpers =====
def _sanitize_domain(raw: str) -> str:
    """Accepts 'https://x.zendesk.com/' or 'x.zendesk.com' and returns 'x.zendesk.com'."""
    if not raw:
        return ""
    if "://" in raw:
        parsed = urlparse(raw)
        host = parsed.netloc or parsed.path
    else:
        host = raw
    return host.strip().strip("/")

def _basic_auth_header(username: str, secret: str) -> str:
    """Return Basic auth header from username:secret."""
    blob = f"{username}:{secret}".encode("utf-8")
    return "Basic " + base64.b64encode(blob).decode("utf-8")

def _get_attr(attrs: dict, key: str, default: str) -> str:
    val = attrs.get(key)
    return val if isinstance(val, str) and val.strip() else default

# ===== Lambda Handler =====
def lambda_handler(event, context):
    try:
        # --- Log the incoming event so we know Lambda was invoked ---
        print("=== Incoming event ===")
        print(json.dumps(event))

        # --- Config from env ---
        domain_raw = os.environ.get("ZENDESK_DOMAIN", "")
        username   = os.environ.get("ZENDESK_USERNAME", "")   
        secret     = os.environ.get("ZENDESK_SECRET", "")     # token if username endswith('/token'), else password
        brand_id   = os.environ.get("ZENDESK_BRAND_ID", "")   # optional numeric string
        brand_name = os.environ.get("ZENDESK_BRAND_NAME", "OCIO Service Desk SANDBOX")  # fallback label

        domain = _sanitize_domain(domain_raw)

        # Quick validation of required env
        missing = []
        if not domain:   missing.append("ZENDESK_DOMAIN")
        if not username: missing.append("ZENDESK_USERNAME")
        if not secret:   missing.append("ZENDESK_SECRET")
        if missing:
            print(f"Missing env vars: {missing}")
            return {
                "statusCode": 400,
                "error": (
                    f"Missing env vars: {', '.join(missing)}. "
                    f"ZENDESK_DOMAIN should be like 'yourcompany.zendesk.com' (no https://)."
                )
            }

        # --- Pull attributes from Amazon Connect event ---
        details = event.get("Details", {})
        contact = details.get("ContactData", {}) or {}
        attrs   = contact.get("Attributes", {}) or {}

        print("Connect attributes:", json.dumps(attrs))

        # Names from Connect: firstName, lastName
        first_name  = _get_attr(attrs, "firstName", "").strip()
        last_name   = _get_attr(attrs, "lastName", "").strip()

        # requester_name: fall back only if BOTH first & last are empty
        if first_name or last_name:
            requester_name = (first_name + " " + last_name).strip()
        else:
            requester_name = "Unknown Requester"

        # Email REQUIRED — attribute name is "email"
        raw_email = attrs.get("email")
        if not raw_email or not isinstance(raw_email, str) or not raw_email.strip():
            print("ERROR: Missing required email attribute from Connect")
            return {
                "statusCode": 400,
                "error": "Missing required attribute: email"
            }
        requester_email = raw_email.strip()

        # Subject: from attribute if provided, else default
        subject = _get_attr(attrs, "subject", "Support request from Amazon Connect")

        # Description: from issueDescription attribute
        description = _get_attr(attrs, "issueDescription", "No Description Provided")

        # Priority: map Connect 'priority' to Zendesk-allowed values
        raw_priority = _get_attr(attrs, "priority", "normal").lower()
        if raw_priority not in ("low", "normal", "high", "urgent"):
            raw_priority = "normal"

        # --- Build ticket payload ---
        ticket = {
            "subject": subject,
            "comment": {"body": description},
            "requester": {
                "name": requester_name,
                "email": requester_email
            },
            "priority": raw_priority,
            "tags": ["aws_connect", "ocio_service_desk"]
        }

        # Prefer numeric brand_id if provided (Zendesk-native)
        if brand_id.isdigit():
            ticket["brand_id"] = int(brand_id)
        else:
            # Fallback – some tenants accept 'brand' string, but numeric brand_id is strongly preferred
            ticket["brand"] = brand_name

        url = f"https://{domain}/api/v2/tickets.json"
        headers = {
            "Content-Type": "application/json",
            "Authorization": _basic_auth_header(username, secret)
        }

        print(f"Calling Zendesk: {url}")
        print("Ticket payload:", json.dumps(ticket))

        resp = http.request("POST", url, body=json.dumps({"ticket": ticket}), headers=headers)
        body_txt = resp.data.decode("utf-8", errors="replace")

        # Always log Zendesk response
        print(f"Zendesk response status={resp.status}")
        print(f"Zendesk response body={body_txt}")

        if 200 <= resp.status < 300:
            # Expected 201 Created – flatten for Amazon Connect
            parsed = json.loads(body_txt) if body_txt else {}
            ticket_data = parsed.get("ticket", {})

            ticket_id = ticket_data.get("id")
            ticket_url = ticket_data.get("url")

            print(f"Zendesk Ticket Created: ID={ticket_id}, URL={ticket_url}")

            return {
                "statusCode": 200,  # For Connect success handling
                "ticketId": str(ticket_id) if ticket_id is not None else "",
                "ticketUrl": ticket_url or "",
                "zendeskStatus": resp.status
            }

        # Helpful hints for common failures
        hint = None
        if resp.status == 401:
            if username.endswith("/token"):
                hint = (
                    "401 Unauthorized. Verify API token and username. "
                    "Username must include '/token' and secret must be the API token. "
                    "Also check the subdomain and that API/token access is enabled."
                )
            else:
                hint = (
                    "401 Unauthorized. If your org enforces SSO/2FA, password-based API auth may be blocked. "
                    "Use an API token (username must end with '/token')."
                )
        elif resp.status == 404:
            hint = "404 Not Found. Verify ZENDESK_DOMAIN and API path."
        elif resp.status == 422:
            hint = "422 Unprocessable Entity. Check required fields or use numeric ZENDESK_BRAND_ID."
        elif resp.status == 429:
            hint = "429 Rate limited. Implement retries with backoff."

        return {
            "statusCode": resp.status,
            "error": body_txt,
            "hint": hint
        }

    except Exception as e:
        print(f"Exception in lambda_handler: {type(e).__name__}: {e}")
        return {
            "statusCode": 500,
            "error": f"{type(e).__name__}: {e}"
        }
