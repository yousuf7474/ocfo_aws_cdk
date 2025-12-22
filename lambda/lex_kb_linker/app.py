import json
from typing import Dict, List

import boto3

lex = boto3.client("lexv2-models")


def _list_intent_ids(bot_id: str, locale_id: str) -> Dict[str, str]:
    intent_map: Dict[str, str] = {}
    next_token = None
    while True:
        args = {
            "botId": bot_id,
            "botVersion": "DRAFT",
            "localeId": locale_id,
        }
        if next_token:
            args["nextToken"] = next_token
        page = lex.list_intents(**args)
        for summary in page.get("intentSummaries", []):
            name = summary.get("intentName")
            intent_id = summary.get("intentId")
            if name and intent_id:
                intent_map[name] = intent_id
        next_token = page.get("nextToken")
        if not next_token:
            break
    return intent_map


def _update_intent(bot_id: str, intent_id: str, locale_id: str, intent_name: str, kb_arn: str, model_arn: str | None) -> None:
    current = lex.describe_intent(
        botId=bot_id,
        botVersion="DRAFT",
        intentId=intent_id,
        localeId=locale_id,
    )
    qna_config = current.get("qnAIntentConfiguration") or {}
    data_config = qna_config.get("dataSourceConfiguration") or {}
    kb_store = data_config.get("bedrockKnowledgeStoreConfiguration") or {}
    kb_store["bedrockKnowledgeBaseArn"] = kb_arn
    data_config["bedrockKnowledgeStoreConfiguration"] = kb_store
    qna_config["dataSourceConfiguration"] = data_config
    if model_arn:
        model_config = qna_config.get("bedrockModelConfiguration") or {}
        model_config["modelArn"] = model_arn
        qna_config["bedrockModelConfiguration"] = model_config

    # Build update params, only including optional fields if they have values
    update_params = {
        "botId": bot_id,
        "botVersion": "DRAFT",
        "intentId": intent_id,
        "intentName": intent_name,
        "localeId": locale_id,
        "qnAIntentConfiguration": qna_config,
    }
    # Optional fields - only include if present (boto3 rejects None values)
    optional_fields = [
        "description",
        "dialogCodeHook",
        "fulfillmentCodeHook",
        "intentClosingSetting",
        "intentConfirmationSetting",
        "parentIntentSignature",
        "sampleUtterances",
        "slotPriorities",
    ]
    for field in optional_fields:
        value = current.get(field)
        if value is not None:
            update_params[field] = value

    lex.update_intent(**update_params)


def handler(event, _context):
    request_type = event.get("RequestType", "Create")
    props = event.get("ResourceProperties") or {}
    physical_id = props.get("PhysicalResourceId") or f"{props.get('BotId', 'unknown')}-kb-link"

    if request_type == "Delete":
        return {"PhysicalResourceId": physical_id}

    bot_id = props.get("BotId")
    locale_updates: List[dict] = props.get("LocaleUpdates") or []

    if not bot_id or not locale_updates:
        return {"PhysicalResourceId": physical_id}

    for locale in locale_updates:
        locale_id = locale.get("LocaleId")
        intent_updates = locale.get("Intents") or []
        if not locale_id or not intent_updates:
            continue

        intent_ids = _list_intent_ids(bot_id, locale_id)
        for intent in intent_updates:
            intent_name = intent.get("IntentName")
            if not intent_name:
                continue
            intent_id = intent_ids.get(intent_name)
            if not intent_id:
                raise ValueError(f"Unable to locate intent '{intent_name}' in locale '{locale_id}'.")
            kb_arn = intent.get("KnowledgeBaseArn")
            if not kb_arn:
                raise ValueError(f"No KnowledgeBaseArn provided for intent '{intent_name}'.")
            model_arn = intent.get("ModelArn")
            _update_intent(bot_id, intent_id, locale_id, intent_name, kb_arn, model_arn)

    return {"PhysicalResourceId": physical_id}

