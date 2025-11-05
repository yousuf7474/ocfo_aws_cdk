"""Amazon Connect → Lambda integration for account status and user authentication.

This module is structured with cohesive classes and clear responsibilities:

- OomnitzaApiClient: Minimal REST client for Oomnitza APIs using Authorization2.
- AdIntegrationService: Orchestrates business operations (status, unlock, reset, etc.).
- Lambda entrypoint: Parses Amazon Connect events safely and returns Connect-friendly
  JSON responses.

Notes
- All external endpoints are configurable via environment variables. Consult
  your Oomnitza environment and documentation for the correct paths.
- Authentication: Per Oomnitza REST API docs, API Key auth uses header
  "Authorization2" whose value is the API token.

Environment variables
- OOMNITZA_DOMAIN: Base URL, e.g. https://example.oomnitza.com
- OOMNITZA_API_TOKEN: API token value to send as Authorization2 header
- OOMNITZA_CHECK_STATUS_PATH: Path for status check
- OOMNITZA_UNLOCK_ACCOUNT_PATH: Path for unlock
- OOMNITZA_RESET_PASSWORD_PATH: Path for password reset
- OOMNITZA_LOOKUP_PHONE_PATH: Path for looking up a user phone number
- HTTP_TIMEOUT_SECONDS: Optional; default 8 seconds
- DEFAULT_COUNTRY_CODE: Optional; default +1

This code intentionally avoids test/fake logic. All calls are real.
"""

from __future__ import annotations

import json
import os
import hashlib
from dataclasses import dataclass
from typing import Any, Dict, Tuple, Set, Optional, List

import boto3
import urllib.request
import urllib.error
import urllib.parse


# -------------------- Configuration helpers --------------------


def _get_env(name: str, default: Optional[str] = None) -> str:
    value = os.getenv(name, default)
    if value is None:
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value


DEFAULT_COUNTRY_CODE = os.getenv("DEFAULT_COUNTRY_CODE", "+1")
HTTP_TIMEOUT_SECONDS = float(os.getenv("HTTP_TIMEOUT_SECONDS", "8"))


# -------------------- Data contracts --------------------


@dataclass
class StatusResult:
    enabled: bool
    expired: bool
    locked: bool


# -------------------- REST client --------------------


class OomnitzaApiClient:
    """Tiny JSON client for Oomnitza APIs.

    Authentication per docs: header key Authorization2 with API token as value.
    """

    def __init__(self, base_url: str, api_token: str, timeout_s: float = HTTP_TIMEOUT_SECONDS) -> None:
        self.base_url = base_url.rstrip("/") + "/"
        self.api_token = api_token
        self.timeout_s = timeout_s

    def _headers(self) -> Dict[str, str]:
        # Oomnitza requires Authorization2: <token>
        return {
            "Authorization2": self.api_token,
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "connect-oomnitza-integration/1.0",
        }

    def post_json(self, path: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        url = urllib.parse.urljoin(self.base_url, path.lstrip("/"))
        data = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        req = urllib.request.Request(url, data=data, headers=self._headers(), method="POST")
        try:
            print(json.dumps({"api_call": {"method": "POST", "url": url}}))
            with urllib.request.urlopen(req, timeout=self.timeout_s) as resp:
                body = resp.read().decode("utf-8")
                try:
                    print(json.dumps({
                        "api_result": {
                            "method": "POST",
                            "url": url,
                            "status": resp.getcode(),
                            "body": str(body),
                            "bytes": len(body or "")
                        }
                    }))
                except Exception:
                    pass
                return json.loads(body) if body else {}
        except urllib.error.HTTPError as e:
            err_body = ""
            try:
                err_body = e.read().decode("utf-8")
            except Exception:
                pass
            try:
                print(json.dumps({
                    "api_error": {
                        "method": "POST",
                        "url": url,
                        "status": getattr(e, 'code', None),
                        "reason": getattr(e, 'reason', None),
                        "body": (err_body[:512] if err_body else "")
                    }
                }))
            except Exception:
                pass
            raise RuntimeError(f"HTTP {e.code} {e.reason} at {url}: {err_body}")

    def get_json(self, path: str, query: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        query = query or {}
        base = urllib.parse.urljoin(self.base_url, path.lstrip("/"))
        url = base + ("?" + urllib.parse.urlencode(query) if query else "")
        req = urllib.request.Request(url, headers=self._headers(), method="GET")
        try:
            print(json.dumps({"api_call": {"method": "GET", "url": url}}))
            with urllib.request.urlopen(req, timeout=self.timeout_s) as resp:
                body = resp.read().decode("utf-8")
                try:
                    print(json.dumps({
                        "api_result": {
                            "method": "GET",
                            "url": url,
                            "status": resp.getcode(),
                            "body": str(body),
                            "bytes": len(body or "")
                        }
                    }))
                except Exception:
                    pass
                return json.loads(body) if body else {}
        except urllib.error.HTTPError as e:
            err_body = ""
            try:
                err_body = e.read().decode("utf-8")
            except Exception:
                pass
            try:
                print(json.dumps({
                    "api_error": {
                        "method": "GET",
                        "url": url,
                        "status": getattr(e, 'code', None),
                        "reason": getattr(e, 'reason', None),
                        "body": (err_body[:512] if err_body else "")
                    }
                }))
            except Exception:
                pass
            raise RuntimeError(f"HTTP {e.code} {e.reason} at {url}: {err_body}")


# -------------------- Domain service --------------------


class AdIntegrationService:
    """Implements business operations against Oomnitza backend APIs.

    Endpoint paths are provided via environment variables to decouple code from
    environment-specific routes.
    """

    def __init__(self, client: OomnitzaApiClient) -> None:
        self.client = client
        # Default to Oomnitza v3 endpoints; can be overridden with env vars if needed
        self.users_base = os.getenv("OOMNITZA_USERS_BASE", "api/v3/users")
        self.path_check_status = os.getenv("OOMNITZA_CHECK_STATUS_PATH", self.users_base)
        # Common v3 patterns (can be overridden per-tenant):
        #   POST api/v3/users/{id}/unlock
        #   POST api/v3/users/{id}/reset_password
        self.path_unlock_account_tpl = os.getenv("OOMNITZA_UNLOCK_ACCOUNT_PATH", f"{self.users_base}/{{userId}}/unlock")
        self.path_reset_password_tpl = os.getenv("OOMNITZA_RESET_PASSWORD_PATH", f"{self.users_base}/{{userId}}/reset_password")
        self.path_lookup_phone = os.getenv("OOMNITZA_LOOKUP_PHONE_PATH", self.users_base)

    def check_status(self, user_id: str, checks: Set[str]) -> StatusResult:
        # Fetch user then derive flags from the record using robust mapping
        user = self._find_user_record(user_id)
        enabled, expired, locked = _derive_status(user)
        return StatusResult(enabled=enabled, expired=expired, locked=locked)

    def unlock_account(self, user_id: str) -> Tuple[bool, str]:
        path = self.path_unlock_account_tpl.replace("{userId}", self._find_user_id(user_id))
        resp = self.client.post_json(path, {})
        return _is_success(resp), str(_first_key(resp, ["detail", "message", "result"], default=""))

    def reset_password(self, user_id: str) -> Tuple[str, str]:
        path = self.path_reset_password_tpl.replace("{userId}", self._find_user_id(user_id))
        resp = self.client.post_json(path, {})
        if not _is_success(resp):
            raise RuntimeError(str(_first_key(resp, ["detail", "message", "error"], default="Password reset failed")))
        temp_pwd = str(_first_key(resp, ["tempPassword", "temp_password", "temporary_password", "password"], default=""))
        if not temp_pwd:
            raise RuntimeError("No temporary password returned from Oomnitza API")
        return temp_pwd, str(_first_key(resp, ["detail", "message", "result"], default="reset"))

    def lookup_phone_for_user(self, user_id: str) -> str:
        # Attempt by querying users with likely keys; prefer phone fields
        user = self._find_user_record(user_id)
        phone = str(_first_key(user, [
            "phone", "phone_number", "mobile", "mobile_phone", "phone1", "business_phone"
        ], default=""))
        return _to_e164(phone) if phone else ""

    # ---------- Internal helpers ----------

    def _find_user_record(self, user_key: str) -> Dict[str, Any]:
        """Query the users endpoint using common identifiers, return first match.

        Tries username, email, employee_id, id, and phone. Accepts typical
        Oomnitza list response shapes: {"data": [...]}, {"items": [...]}, or a raw list.
        """
        # Build filter expressions one-by-one until a match is found.
        # Per v3 grammar, operators like eq | like are expected (server error lists allowed ops).
        fields = [
            "id",
            "username",
            "email",
            # Some tenants expose phone-related fields under various names; try common ones last
            "phone_number",
            "mobile",
        ]

        # Normalize a digits-only variant for phone comparisons
        digits_only = "".join(ch for ch in str(user_key) if ch.isdigit())
        candidates_filters = []
        cc_digits = (DEFAULT_COUNTRY_CODE or "+").lstrip("+")
        for field in fields:
            # strict equality for non-phone fields
            if field not in ("phone_number", "mobile"):
                candidates_filters.append(f"{field} eq '{user_key}'")
            # phone field handling
            if field in ("phone_number", "mobile") and digits_only:
                # derive number without country code if present
                trimmed = digits_only[len(cc_digits):] if cc_digits and digits_only.startswith(cc_digits) else digits_only
                if field == "mobile":
                    # Caller preference: when searching for mobile, don't include country code
                    candidates_filters.append(f"{field} eq '{trimmed}'")
                    candidates_filters.append(f"{field} like '%{trimmed}'")
                else:
                    # phone_number: try both full digits and trimmed
                    candidates_filters.append(f"{field} eq '{digits_only}'")
                    candidates_filters.append(f"{field} like '%{digits_only}'")
                    if trimmed != digits_only:
                        candidates_filters.append(f"{field} eq '{trimmed}'")
                        candidates_filters.append(f"{field} like '%{trimmed}'")

        for filt in candidates_filters:
            query = {"filter": filt, "limit": 1}
            try:
                try:
                    print(json.dumps({"lookup_attempt": {"userHash": user_key, "filter": filt}}))
                except Exception:
                    pass
                resp = self.client.get_json(self.path_check_status, query)
            except Exception:
                continue
            data = _extract_list(resp)
            try:
                print(json.dumps({
                    "lookup_result": {
                        "userHash": user_key,
                        "filter": filt,
                        "count": len(data)
                    }
                }))
            except Exception:
                pass
            if data:
                return data[0]
        print(json.dumps({"lookup_not_found": {"userHash": user_key}}))
        raise RuntimeError("User not found")

    def _find_user_id(self, user_key: str) -> str:
        record = self._find_user_record(user_key)
        user_id = str(_first_key(record, ["id", "user_id", "_id"], default="")).strip()
        if not user_id:
            raise RuntimeError("User id missing in Oomnitza record")
        return user_id


# -------------------- Lambda utilities --------------------


sns_client = boto3.client("sns")


def _extract_attributes_and_params(event: Dict[str, Any]) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    details = event.get("Details", {}) or {}
    contact_data = details.get("ContactData", {}) or {}
    attributes = contact_data.get("Attributes", {}) or {}
    params: Dict[str, Any] = dict(details.get("Parameters", {}) or {})
    if "value" in params:
        nested = params.get("value")
        if isinstance(nested, str):
            try:
                nested = json.loads(nested)
            except Exception:
                nested = {}
        if not isinstance(nested, dict):
            nested = {}
        params = {**(nested or {}), **{k: v for k, v in params.items() if k != "value"}}
    return attributes, params


def _to_e164(value: str) -> str:
    if not value:
        return value
    digits = "".join(ch for ch in value if ch.isdigit() or ch == "+")
    if digits.startswith("+"):
        return digits
    if len(digits) == 10:
        return DEFAULT_COUNTRY_CODE + digits
    if not digits.startswith(DEFAULT_COUNTRY_CODE.replace("+", "")):
        return DEFAULT_COUNTRY_CODE + digits
    return "+" + digits


def _parse_checks(checks_raw: Any) -> Set[str]:
    if not checks_raw:
        return set()
    if isinstance(checks_raw, (list, tuple)):
        return {str(c).strip().lower() for c in checks_raw if str(c).strip()}
    if isinstance(checks_raw, str):
        text = checks_raw.strip()
        if text.startswith("[") and text.endswith("]"):
            try:
                arr = json.loads(text)
                if isinstance(arr, list):
                    return {str(c).strip().lower() for c in arr if str(c).strip()}
            except Exception:
                pass
        return {c.strip().lower() for c in text.split(",") if c.strip()}
    return {str(checks_raw).strip().lower()} if str(checks_raw).strip() else set()


def _get_first_nonempty(*values: Any) -> Any:
    for v in values:
        if v is None:
            continue
        if isinstance(v, str) and v.strip() == "":
            continue
        return v
    return None


def _send_sms(phone_e164: str, message: str) -> Tuple[bool, str]:
    try:
        sns_client.publish(PhoneNumber=phone_e164, Message=message)
        return True, ""
    except Exception as exc:
        return False, str(exc)


def _generate_code(length: int = 4) -> str:
    length = max(1, min(8, int(length or 4)))
    # Simple numeric code; consider TOTP/expiry for production if required
    return "".join(str((hashlib.sha256(os.urandom(16)).digest()[i] % 10)) for i in range(length))


def _first_key(d: Dict[str, Any], keys: List[str], default: Any = None) -> Any:
    """Return the first present (even if falsy) value for the given keys.

    This avoids coupling to exact field names across tenants by checking a
    series of likely alternatives.
    """
    for k in keys:
        if isinstance(d, dict) and k in d:
            return d.get(k)
    return default


def _extract_list(payload: Any) -> List[Dict[str, Any]]:
    """Extract a list of items from common Oomnitza list shapes."""
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        for key in ("data", "items", "results"):
            val = payload.get(key)
            if isinstance(val, list):
                return val
    return []


def _truthy(value: Any, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    s = str(value).strip().lower()
    if s in {"true", "1", "yes", "y", "enabled", "active"}:
        return True
    if s in {"false", "0", "no", "n", "disabled", "inactive"}:
        return False
    return default


def _derive_status(user: Dict[str, Any]) -> Tuple[bool, bool, bool]:
    """Derive enabled/expired/locked from a user record.

    This function tries multiple common fields and also interprets status strings.
    """
    # Enabled: prefer explicit boolean flags; fall back to negated disabled flags; or status strings
    enabled_candidates = [
        user.get("enabled"), user.get("is_enabled"), user.get("active"), user.get("is_active")
    ]
    disabled_candidates = [user.get("disabled"), user.get("is_disabled")]
    status_str = str(_first_key(user, ["status", "account_status"], default="")).lower()

    enabled = any(_truthy(v, False) for v in enabled_candidates)
    if not enabled and any(_truthy(v, False) for v in disabled_candidates):
        enabled = False
    if not enabled and status_str:
        if any(tok in status_str for tok in ["enabled", "active"]):
            enabled = True
        if any(tok in status_str for tok in ["disabled", "inactive"]):
            enabled = False

    # Expired: password or account expiry flags, or status string hints
    expired = _truthy(_first_key(user, ["expired", "password_expired", "is_expired"], default=False), False)
    if not expired and status_str:
        if "expired" in status_str:
            expired = True

    # Locked: explicit flag or status string hints
    locked = _truthy(_first_key(user, ["locked", "account_locked", "is_locked"], default=False), False)
    if not locked and status_str:
        if "locked" in status_str:
            locked = True

    # If none provided, default conservatively
    if enabled is False and not (expired or locked):
        # Sometimes "disabled" means not enabled but not locked/expired
        pass

    return bool(enabled), bool(expired), bool(locked)


def _is_success(resp: Dict[str, Any]) -> bool:
    """Check typical success shapes from Oomnitza actions."""
    if resp is None:
        return False
    # Explicit success flag
    if isinstance(resp.get("success"), bool):
        return bool(resp.get("success"))
    # status: ok / success
    status_val = str(resp.get("status") or resp.get("result") or resp.get("message") or "").lower()
    if status_val in {"ok", "success", "updated", "unlocked", "reset"}:
        return True
    # Presence of no error key sometimes indicates success
    if "error" not in resp:
        return True
    return False


# -------------------- Lambda handler --------------------


def lambda_handler(event: Dict[str, Any], context) -> Dict[str, Any]:
    attributes, params = _extract_attributes_and_params(event)

    # Oomnitza client + service
    domain = _get_env("OOMNITZA_DOMAIN")
    api_token = _get_env("OOMNITZA_API_TOKEN")
    client = OomnitzaApiClient(domain, api_token, timeout_s=HTTP_TIMEOUT_SECONDS)
    service = AdIntegrationService(client)

    operation = _get_first_nonempty(
        attributes.get("operation"), params.get("operation"), "checkStatus"
    )

    user_id = _get_first_nonempty(
        attributes.get("customerUserId"), params.get("customerUserId"), _get_caller_phone(event)
    )

    checks_raw = _get_first_nonempty(attributes.get("checks"), params.get("checks"), "")
    checks = _parse_checks(checks_raw)

    phone_number = _get_first_nonempty(
        attributes.get("sms.phoneNumber"), attributes.get("phoneNumber"), params.get("phoneNumber")
    )
    if phone_number:
        phone_number = _to_e164(str(phone_number))

    print(
        json.dumps(
            {
                "op": operation,
                "userHash": phone_number,
                "checks": sorted(list(checks)),
                "hasPhone": bool(phone_number),
            }
        )
    )

    try:
        if operation == "checkStatus":
            status = service.check_status(str(user_id or ""), checks)
            print(json.dumps({
                "op": "checkStatus",
                "enabled": status.enabled,
                "expired": status.expired,
                "locked": status.locked
            }))
            return {
                "success": True,
                "enabled": status.enabled,
                "expired": status.expired,
                "locked": status.locked,
                "detail": "status_checked",
            }

        if operation == "unlockAccount":
            success, detail = service.unlock_account(str(user_id or ""))
            print(json.dumps({
                "op": "unlockAccount",
                "success": bool(success),
                "detail": detail
            }))
            return {"success": bool(success), "detail": detail or ("unlocked" if success else "not_unlocked")}

        if operation == "resetPassword":
            if not phone_number:
                return {"success": False, "errorCode": "MISSING_PHONE", "errorMessage": "Missing phoneNumber for SMS delivery"}
            temp_pwd, detail = service.reset_password(str(user_id or ""))
            sms_ok, sms_err = _send_sms(str(phone_number), f"Your temporary password is: {temp_pwd}")
            print(json.dumps({
                "op": "resetPassword",
                "smsOk": bool(sms_ok),
                "detail": detail,
                "smsErr": sms_err if not sms_ok else ""
            }))
            return {"success": bool(temp_pwd and sms_ok), "detail": detail if sms_ok else f"sms_failed:{sms_err}"}

        if operation == "lookupPhone":
            phone = service.lookup_phone_for_user(str(user_id or ""))
            print(json.dumps({
                "op": "lookupPhone",
                "found": bool(phone)
            }))
            return {"success": bool(phone), "phoneNumber": phone or "", "detail": "phone_found" if phone else "not_found"}

        if operation == "sendVerificationCode":
            phone = _get_first_nonempty(attributes.get("phoneNumber"), params.get("phoneNumber"))
            if not phone:
                return {"success": False, "errorCode": "MISSING_PHONE", "errorMessage": "Missing phoneNumber"}
            phone = _to_e164(str(phone))
            length_raw = _get_first_nonempty(attributes.get("length"), params.get("length"), 4)
            try:
                code_length = int(length_raw)
            except Exception:
                code_length = 4
            code = _generate_code(code_length)
            sms_ok, sms_err = _send_sms(phone, f"Your verification code is: {code}")
            print(json.dumps({
                "op": "sendVerificationCode",
                "smsOk": bool(sms_ok),
                "codeLength": len(code),
                "smsErr": sms_err if not sms_ok else ""
            }))
            return {"success": bool(sms_ok), "code": code if sms_ok else "", "detail": "sent" if sms_ok else f"sms_failed:{sms_err}"}

        if operation == "verifyCode":
            provided = _get_first_nonempty(attributes.get("code"), params.get("code"), "")
            expected = _get_first_nonempty(attributes.get("expectedCode"), params.get("expectedCode"), "")
            ok = str(provided).strip() == str(expected).strip() and len(str(provided).strip()) > 0
            print(json.dumps({
                "op": "verifyCode",
                "match": bool(ok),
                "providedLen": len(str(provided))
            }))
            return {"success": bool(ok), "detail": "verified" if ok else "mismatch"}

        return {"success": False, "errorCode": "BAD_OPERATION", "errorMessage": str(operation)}

    except Exception as exc:
        print(json.dumps({"op": "error", "message": str(exc)}))
        return {"success": False, "errorCode": "UNEXPECTED_ERROR", "errorMessage": str(exc)}


def _get_caller_phone(event: Dict[str, Any]) -> str:
    try:
        addr = event["Details"]["ContactData"]["CustomerEndpoint"]["Address"]
        return _to_e164(str(addr))
    except Exception:
        return ""
