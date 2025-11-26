"""Utilities for constructing contact flows from templates."""

from __future__ import annotations

from typing import Any, Tuple

from aws_cdk import Stack, aws_connect as connect, aws_ssm as ssm

from .config import FlowBuildConfig, FlowContext
from .pipeline import build_flow_content


class FlowFactory:
    def __init__(
        self,
        *,
        scope: Stack,
        instance_arn: str,
        context: FlowContext,
    ) -> None:
        self._scope = scope
        self._instance_arn = instance_arn
        self._context = context

    @property
    def context(self) -> FlowContext:
        return self._context

    def build_flow(
        self,
        *,
        logical_id: str,
        template: dict[str, Any],
        config: FlowBuildConfig,
        name: str,
    ) -> connect.CfnContactFlow:
        content = build_flow_content(template, context=self._context, config=config)
        return connect.CfnContactFlow(
            self._scope,
            logical_id,
            instance_arn=self._instance_arn,
            name=name,
            description=config.description,
            state="ACTIVE",
            type=config.flow_type,
            content=content,
        )

    def publish_parameter(
        self,
        *,
        logical_id: str,
        parameter_name: str,
        value: str,
    ) -> ssm.StringParameter:
        return ssm.StringParameter(
            self._scope,
            logical_id,
            parameter_name=parameter_name,
            string_value=value,
        )

    def register_token(self, legacy_identifier: str, token_name: str, token_value: Any) -> None:
        self._context.token_registry.register(legacy_identifier, token_name, token_value)

