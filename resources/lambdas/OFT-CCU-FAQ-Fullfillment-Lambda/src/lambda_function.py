def lambda_handler(event, context):
    # 1. Get QnA answer from requestAttributes
    req_attrs = event.get("requestAttributes") or {}
    answer = req_attrs.get("x-amz-lex:qnA-search-response", "")

    # Fallback: sometimes it may also appear in sessionAttributes
    sess_attrs = event.get("sessionState", {}).get("sessionAttributes", {}) or {}
    if not answer:
        answer = sess_attrs.get("x-amz-lex:qnA-search-response", "")

    # 2. Copy into a clean session attribute that Connect can use
    sess_attrs["FAQ_Answer"] = answer

    # 3. Return to Lex (Lex will speak this answer)
    return {
        "sessionState": {
            "intent": {
                "name": event["sessionState"]["intent"]["name"],
                "state": "Fulfilled",
                "confirmationState": event["sessionState"]["intent"].get("confirmationState", "None"),
                "slots": event["sessionState"]["intent"].get("slots", {})
            },
            "dialogAction": {"type": "Close"},
            "sessionAttributes": sess_attrs,
        },
        "messages": [
            {
                "contentType": "PlainText",
                "content": answer or "Lo siento, no pude encontrar una respuesta a su pregunta."
            }
        ]
    }
