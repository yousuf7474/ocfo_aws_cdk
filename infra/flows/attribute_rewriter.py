"""Attribute-specific rewrites (queues, modules, Lex bots)."""

from __future__ import annotations

from typing import Any, Mapping

from .config import AttributeRewriteConfig
from .module_rewriter import (
    replace_attribute_modules,
    replace_flow_module_reference,
)
from .utils import as_ssm_ref, normalize_lookup_keys


def rewrite_attributes(
    obj: Any,
    *,
    queue_params: Mapping[str, str],
    module_params: Mapping[str, str],
    lex_attribute_params: Mapping[str, str] | None,
    default_customer_queue_param: str,
    attribute_config: AttributeRewriteConfig,
) -> Any:
    """Rewrite Parameters.Attributes blocks with environment-specific references."""

    effective_lex_params = attribute_config.lex_attribute_params_override or lex_attribute_params

    def _walk(value: Any) -> Any:
        if isinstance(value, dict):
            updated = {k: _walk(v) for k, v in value.items()}
            params = updated.get("Parameters")
            if isinstance(params, dict):
                attrs = params.get("Attributes")
                if isinstance(attrs, dict):
                    _rewrite_attribute_map(
                        attrs=attrs,
                        queue_params=queue_params,
                        module_params=module_params,
                        lex_params=effective_lex_params,
                        default_customer_queue_param=default_customer_queue_param,
                        attribute_config=attribute_config,
                    )
            if "FlowModuleId" in updated and isinstance(updated["FlowModuleId"], str):
                updated["FlowModuleId"] = replace_flow_module_reference(updated["FlowModuleId"], module_params)
            return updated
        if isinstance(value, list):
            return [_walk(item) for item in value]
        return value

    return _walk(obj)


def _rewrite_attribute_map(
    *,
    attrs: dict[str, Any],
    queue_params: Mapping[str, str],
    module_params: Mapping[str, str],
    lex_params: Mapping[str, str] | None,
    default_customer_queue_param: str,
    attribute_config: AttributeRewriteConfig,
) -> None:
    for attr_key, attr_value in list(attrs.items()):
        if attr_key == "OCFOCustomerQueue":
            preferred = attribute_config.customer_queue_param_name or default_customer_queue_param
            ref = as_ssm_ref(preferred)
            if ref:
                attrs[attr_key] = ref
            continue
        if attr_key == "OCFOSDCustomerQueue":
            ref = as_ssm_ref(attribute_config.service_desk_queue_param_name or default_customer_queue_param)
            if ref:
                attrs[attr_key] = ref
            continue

        queue_param = queue_params.get(attr_key)
        if queue_param:
            ref = as_ssm_ref(queue_param)
            if ref:
                attrs[attr_key] = ref
            continue

        if isinstance(attr_value, str):
            _rewrite_attribute_value(
                attrs,
                attr_key,
                attr_value,
                queue_params=queue_params,
                lex_params=lex_params,
            )

    replace_attribute_modules(attrs, module_params)


def _rewrite_attribute_value(
    attrs: dict[str, Any],
    attr_key: str,
    attr_value: str,
    *,
    queue_params: Mapping[str, str],
    lex_params: Mapping[str, str] | None,
) -> None:
    for variant in normalize_lookup_keys(attr_value):
        queue_param = queue_params.get(variant)
        if queue_param:
            ref = as_ssm_ref(queue_param)
            if ref:
                attrs[attr_key] = ref
            return

    if lex_params and attr_key in lex_params and attr_value.startswith("arn:aws:lex:"):
        ref = as_ssm_ref(lex_params[attr_key])
        if ref:
            attrs[attr_key] = ref

