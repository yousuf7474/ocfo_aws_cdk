"""Composable pipeline for transforming Connect contact flow templates."""

from __future__ import annotations

import copy
from typing import Any

from . import arn_replacer, attribute_rewriter, hours_rewriter, metadata_cleaner, prompt_rewriter
from .action_normalizer import normalize_actions
from .action_stripper import strip_unsupported_actions
from .config import FlowBuildConfig, FlowContext


def build_flow_content(
    template: dict[str, Any],
    *,
    context: FlowContext,
    config: FlowBuildConfig,
) -> Any:
    if template is None:
        raise ValueError("Flow template is None - check that the flow file exists and was loaded properly")
    
    data = copy.deepcopy(template)

    for transform in config.pre_transforms:
        data = transform(data)

    data = arn_replacer.replace_identifiers(
        data,
        context.normalized_arn_map,
        context.token_registry,
    )

    data = attribute_rewriter.rewrite_attributes(
        data,
        queue_params=context.queue_params,
        module_params=context.module_params,
        lex_attribute_params=context.lex_attribute_params,
        default_customer_queue_param=context.default_customer_queue_param,
        attribute_config=config.attribute_config,
    )

    data = prompt_rewriter.rewrite_prompts(data, config.prompt_param_name)
    data = hours_rewriter.rewrite_hours(data, config.hours_param_name)

    if config.pipeline_options.normalize_actions:
        data = normalize_actions(
            data,
            allow_input_timeout_error=config.pipeline_options.allow_input_timeout_error,
        )

    # Strip unsupported action types that the CreateContactFlow API rejects
    # These need to be added manually via the Connect Console after deployment
    data = strip_unsupported_actions(data)

    data = metadata_cleaner.strip_editor_artifacts(data)

    for transform in config.post_transforms:
        data = transform(data)

    return context.token_registry.stringify(data)

