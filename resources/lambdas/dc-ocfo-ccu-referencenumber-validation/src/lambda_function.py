import logging

logger = logging.getLogger()
logger.setLevel(logging.INFO)

REF_SLOT_NAME = "ReferenceNumber"

# English + Spanish number words → digits
WORD_TO_DIGIT = {
    # English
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

    # Spanish
    "cero": "0",
    "uno": "1",
    "una": "1",
    "dos": "2",
    "tres": "3",
    "cuatro": "4",
    "cinco": "5",
    "seis": "6",
    "siete": "7",
    "ocho": "8",
    "nueve": "9",
}

# Tokens to ignore when parsing (control keys etc.)
IGNORE_TOKENS = {
    "pound",
    "hash",
    "gato",
    "numeral",
    "asterisk",
    "star",
    "pounds",
    "#",
    "*",
}

MIN_LENGTH = 5
MAX_LENGTH = 8


def lambda_handler(event, context):
    logger.info("Received event: %s", event)

    invocation = event.get("invocationSource")
    intent = event["sessionState"]["intent"]
    slots = intent.get("slots") or {}

    bot_info = event.get("bot") or {}
    locale = bot_info.get("localeId", "en_US")
    is_spanish = str(locale).lower().startswith("es")

    logger.info("InvocationSource: %s", invocation)
    logger.info("LocaleId: %s (is_spanish=%s)", locale, is_spanish)
    logger.info("Intent: %s", intent.get("name"))
    logger.info("Slots at start: %s", slots)

    # Only validate during DialogCodeHook
    if invocation != "DialogCodeHook":
        return delegate(intent, slots)

    raw_value = extract_raw_value(event, REF_SLOT_NAME)
    logger.info("Raw value extracted for %s: %r", REF_SLOT_NAME, raw_value)

    if raw_value:
        digits = normalize_to_digits(str(raw_value))
        length = len(digits)
        logger.info("Normalized digits: %s (length=%d)", digits, length)

        # Too short
        if length < MIN_LENGTH:
            if is_spanish:
                message = (
                    f"Ingresó {length} dígito(s). "
                    f"Su número de referencia debe tener al menos {MIN_LENGTH} dígitos. "
                    "Por favor, diga o ingrese nuevamente su número de referencia."
                )
            else:
                message = (
                    f"You entered {length} digit(s). "
                    f"Your reference number should be at least {MIN_LENGTH} digits. "
                    "Please say or enter your reference number again."
                )
            return elicit_slot(intent, slots, REF_SLOT_NAME, message)

        # Too long
        if length > MAX_LENGTH:
            if is_spanish:
                message = (
                    f"Ingresó {length} dígitos. "
                    f"El máximo permitido es {MAX_LENGTH} dígitos. "
                    "Por favor, vuelva a ingresar su número de referencia."
                )
            else:
                message = (
                    f"You entered {length} digits. "
                    f"The maximum allowed is {MAX_LENGTH} digits. "
                    "Please re-enter your reference number."
                )
            return elicit_slot(intent, slots, REF_SLOT_NAME, message)

        # Valid → write normalized value back and delegate
        slots = update_slot_with_digits(slots, REF_SLOT_NAME, digits)
        logger.info("Slots after update: %s", slots)
        return delegate(intent, slots)

    # No usable value yet → let Lex continue prompting
    logger.info("No raw value available yet; delegating back to Lex.")
    return delegate(intent, slots)


# ---------- Extraction & Normalization Helpers ----------


def extract_raw_value(event: dict, slot_name: str) -> str | None:
    """
    Source priority:
    1) sessionState.intent.slots[slot_name].value.*
    2) transcriptions[0].resolvedSlots[slot_name].value.*
    3) inputTranscript
    """
    intent = event["sessionState"]["intent"]
    slots = intent.get("slots") or {}

    # 1️⃣ From intent.slots
    slot_obj = slots.get(slot_name)
    if isinstance(slot_obj, dict):
        val = slot_obj.get("value") or {}
        raw = (
            val.get("interpretedValue")
            or first_or_none(val.get("resolvedValues"))
            or val.get("originalValue")
        )
        if raw:
            logger.info("Raw from intent.slots[%s]: %r", slot_name, raw)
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
                    "Raw from transcriptions[0].resolvedSlots[%s]: %r",
                    slot_name,
                    raw,
                )
                return raw

    # 3️⃣ Fallback: inputTranscript
    transcript = event.get("inputTranscript")
    if transcript:
        logger.info("Raw from inputTranscript: %r", transcript)
        return transcript

    return None


def normalize_to_digits(raw: str) -> str:
    """
    Normalize various forms into a pure digit string:
    - "695851#"
    - "six nine five eight five one pound"
    - "seis nueve cinco ocho cinco uno numeral"
    """
    # If raw contains digits, just strip to digits
    digits = "".join(ch for ch in raw if ch.isdigit())
    if digits:
        return digits

    # Otherwise treat as spoken words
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
    Ensure the slot structure exists and update interpreted/original/resolvedValues.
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
    # Clear the slot so Lex asks again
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
