import logging

logger = logging.getLogger()
logger.setLevel(logging.INFO)

LETTER_SLOT_NAME = "LetterID"

# Map of spoken number words to digits
WORD_TO_DIGIT = {
    "zero": "0",
    "oh": "0",
    "o": "0",
    "one": "1",
    "two": "2",
    "to": "2",
    "too": "2",
    "three": "3",
    "four": "4",
    "for": "4",
    "five": "5",
    "six": "6",
    "seven": "7",
    "eight": "8",
    "nine": "9",
}

# Tokens we intentionally ignore when parsing (DTMF control words)
IGNORE_TOKENS = {
    "pound",
    "hash",
    "star",
    "asterisk",
    "pounds",
    "#",
    "*",
}

MIN_LENGTH = 4
MAX_LENGTH = 7


def lambda_handler(event, context):
    """
    Lex V2 Lambda code hook for validating and normalizing Letter ID.

    Supported inputs:
    - Pure DTMF: "695851#"
    - Mixed speech: "six nine five eight five one"
    - Speech + pound: "six nine five eight pound"
    """
    logger.info("Received event: %s", event)

    invocation = event.get("invocationSource")
    intent = event["sessionState"]["intent"]
    slots = intent.get("slots") or {}

    logger.info("InvocationSource: %s", invocation)
    logger.info("Intent: %s", intent["name"])
    logger.info("Slots at start: %s", slots)

    # Only validate during DialogCodeHook
    if invocation != "DialogCodeHook":
        return delegate(intent, slots)

    raw_value = extract_raw_value(event, LETTER_SLOT_NAME)
    logger.info("Raw value extracted for %s: %r", LETTER_SLOT_NAME, raw_value)

    if raw_value:
        clean_digits = normalize_to_digits(str(raw_value))
        length = len(clean_digits)
        logger.info("Normalized digits: %s (length=%d)", clean_digits, length)

        # Length validation
        if length < MIN_LENGTH:
            message = (
                f"You entered {length} digits. "
                f"Your Letter ID must be at least {MIN_LENGTH} digits. "
                "Please say or enter your Letter ID again."
            )
            return elicit_slot(intent, slots, LETTER_SLOT_NAME, message)

        if length > MAX_LENGTH:
            message = (
                f"You entered {length} digits. "
                f"The maximum allowed is {MAX_LENGTH} digits. "
                "Please re-enter your Letter ID."
            )
            return elicit_slot(intent, slots, LETTER_SLOT_NAME, message)

        # Valid → write normalized value back into the slot structure
        slots = update_slot_with_digits(slots, LETTER_SLOT_NAME, clean_digits)
        logger.info("Slots after update: %s", slots)
        return delegate(intent, slots)

    # No usable value yet → let Lex continue its normal elicitation
    logger.info("No raw value available yet, delegating back to Lex.")
    return delegate(intent, slots)


# ---------- Extraction & Normalization Helpers ----------


def extract_raw_value(event: dict, slot_name: str) -> str | None:
    """
    Try multiple sources in order of reliability to get the raw slot value:
    1) sessionState.intent.slots[slot_name].value.*
    2) transcriptions[0].resolvedSlots[slot_name].value.*
    3) inputTranscript (last resort)
    """
    intent = event["sessionState"]["intent"]
    slots = intent.get("slots") or {}

    # 1️⃣ From sessionState.intent.slots
    slot_obj = slots.get(slot_name)
    if isinstance(slot_obj, dict):
        val = slot_obj.get("value") or {}
        raw = (
            val.get("interpretedValue")
            or first_or_none(val.get("resolvedValues"))
            or val.get("originalValue")
        )
        if raw:
            logger.info("Raw value from intent.slots[%s]: %r", slot_name, raw)
            return raw

    # 2️⃣ From transcriptions[0].resolvedSlots
    transcriptions = event.get("transcriptions") or []
    if transcriptions:
        t0 = transcriptions[0]
        resolved_slots = t0.get("resolvedSlots") or {}
        slot_val = resolved_slots.get(slot_name)
        if isinstance(slot_val, dict):
            v = slot_val.get("value") or {}
            raw = (
                v.get("interpretedValue")
                or first_or_none(v.get("resolvedValues"))
                or v.get("originalValue")
            )
            if raw:
                logger.info(
                    "Raw value from transcriptions[0].resolvedSlots[%s]: %r",
                    slot_name,
                    raw,
                )
                return raw

    # 3️⃣ Fallback: inputTranscript
    transcript = event.get("inputTranscript")
    if transcript:
        logger.info("Raw value from inputTranscript: %r", transcript)
        return transcript

    return None


def normalize_to_digits(raw: str) -> str:
    """
    Convert any of these into a pure digit string:
    - "6958#"
    - "six nine five eight pound"
    - "oh three six nine"
    Strategy:
      1) If string already has digits → strip non-digits and return.
      2) Otherwise, treat as word sequence and map number words → digits.
    """
    # 1️⃣ If digits already present, just strip down to digits
    digits = "".join(ch for ch in raw if ch.isdigit())
    if digits:
        return digits

    # 2️⃣ Convert spoken words → digits
    tokens = raw.lower().split()
    word_digits: list[str] = []

    for token in tokens:
        if token in IGNORE_TOKENS:
            continue

        mapped = WORD_TO_DIGIT.get(token)
        if mapped is not None:
            word_digits.append(mapped)

    return "".join(word_digits)


def update_slot_with_digits(slots: dict, slot_name: str, digits: str) -> dict:
    """
    Ensure the slot structure exists and write the normalized digits into
    interpretedValue, originalValue, and resolvedValues for consistency.
    """
    slot_obj = slots.get(slot_name)

    if not isinstance(slot_obj, dict):
        slot_obj = {}
        slots[slot_name] = slot_obj

    value_obj = slot_obj.get("value")
    if not isinstance(value_obj, dict):
        value_obj = {}
        slot_obj["value"] = value_obj

    value_obj["interpretedValue"] = digits
    value_obj["originalValue"] = digits
    value_obj["resolvedValues"] = [digits]

    return slots


def first_or_none(seq):
    if not seq:
        return None
    return seq[0]


# ---------- Lex Response Builders ----------


def elicit_slot(intent: dict, slots: dict, slot_to_elicit: str, message: str) -> dict:
    """
    Ask Lex to re-ask for a specific slot with a custom message.
    We also clear the slot value so Lex doesn't think it's already filled.
    """
    slots[slot_to_elicit] = None

    response = {
        "sessionState": {
            "dialogAction": {
                "type": "ElicitSlot",
                "slotToElicit": slot_to_elicit,
            },
            "intent": {
                "name": intent["name"],
                "slots": slots,
                "state": "InProgress",
            },
        },
        "messages": [
            {
                "contentType": "PlainText",
                "content": message,
            }
        ],
    }

    logger.info("ElicitSlot response: %s", response)
    return response


def delegate(intent: dict, slots: dict) -> dict:
    """
    Let Lex continue the dialog with the (possibly updated) slots.
    """
    response = {
        "sessionState": {
            "dialogAction": {"type": "Delegate"},
            "intent": {
                "name": intent["name"],
                "slots": slots,
                "state": "InProgress",
            },
        }
    }

    logger.info("Delegate response: %s", response)
    return response
