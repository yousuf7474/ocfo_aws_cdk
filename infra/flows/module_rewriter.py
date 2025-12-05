"""Helpers for rewriting flow module references."""

from __future__ import annotations

from typing import Mapping

from .utils import as_ssm_ref, normalize_lookup_keys


ATTRIBUTE_TO_KEY = {
    "BroadcastModule": "broadcast",
    "Emergency-Weather Module": "emergency",
    "EmergencyWeatherModule": "emergency",
    "SMSModule": "sms",
    "GetReferenceNumberModule": "reference",
    "GetLetterId_Module": "letter",
}

MODULE_ARN_TO_KEY = {
    # Broadcast variants
    "arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/flow-module/41a60df2-de61-4413-a2b8-cac624966270": "broadcast",
    "arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/flow-module/1ea73546-93d1-4781-a603-ccd2e660633b": "broadcast_oft",
    # Emergency / SMS modules
    "arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/flow-module/7dab7330-21c1-4e20-994f-bb48bbdd3316": "emergency",
    "arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/flow-module/add9614d-2b07-433c-85bf-cdd79807e288": "sms",
    # Helper modules
    "arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/flow-module/57a215e2-8083-409e-b2a1-eae4c91e9ef8": "reference",
    "arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/flow-module/e8254080-f49e-4dab-83d6-0351512fbf14": "letter",
}


def replace_attribute_modules(attrs: dict[str, object], module_params: Mapping[str, str]) -> None:
    for attr_name in list(attrs.keys()):
        module_key = ATTRIBUTE_TO_KEY.get(attr_name)
        if not module_key:
            continue
        param_name = module_params.get(module_key)
        ref = as_ssm_ref(param_name)
        if ref:
            attrs[attr_name] = ref


def replace_flow_module_reference(value: str, module_params: Mapping[str, str]) -> str:
    for variant in normalize_lookup_keys(value):
        module_key = ATTRIBUTE_TO_KEY.get(variant) or MODULE_ARN_TO_KEY.get(variant)
        if not module_key:
            continue
        param_name = module_params.get(module_key)
        if param_name:
            module_id_param = f"{param_name}/id" if not param_name.endswith("/id") else param_name
            ref = as_ssm_ref(module_id_param)
            if ref:
                return ref
    return value

