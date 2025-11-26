"""Dataclasses used to configure contact flow processing pipelines."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Mapping, MutableMapping, Sequence

from .tokens import TokenRegistry
from .utils import normalize_lookup_keys


Transform = Callable[[Any], Any]


@dataclass(frozen=True)
class AttributeRewriteConfig:
    """Per-flow overrides that influence attribute rewriting."""

    customer_queue_param_name: str | None = None
    service_desk_queue_param_name: str | None = None
    lex_attribute_params_override: Mapping[str, str] | None = None


@dataclass(frozen=True)
class PipelineOptions:
    """Flags that control optional pipeline stages."""

    normalize_actions: bool = True
    allow_input_timeout_error: bool = True


@dataclass
class FlowBuildConfig:
    """Describes the desired output for a template-processing run."""

    logical_name: str
    flow_type: str
    description: str
    hours_param_name: str | None = None
    prompt_param_name: str | None = None
    attribute_config: AttributeRewriteConfig = field(default_factory=AttributeRewriteConfig)
    pipeline_options: PipelineOptions = field(default_factory=PipelineOptions)
    pre_transforms: Sequence[Transform] = field(default_factory=tuple)
    post_transforms: Sequence[Transform] = field(default_factory=tuple)


@dataclass
class FlowContext:
    """Shared resources used across multiple flow builds."""

    arn_mapping: MutableMapping[str, str]
    queue_params: Mapping[str, str]
    module_params: Mapping[str, str]
    lex_attribute_params: Mapping[str, str] | None
    default_customer_queue_param: str
    oft_customer_queue_param: str | None
    ccu_customer_queue_param: str | None
    token_registry: TokenRegistry
    wisdom_assistant_param: str | None = None
    queue_name_aliases: MutableMapping[str, str] | None = None

    _normalized_arn_map: Dict[str, str] = field(init=False)

    def __post_init__(self) -> None:
        normalized: Dict[str, str] = {}
        for key, param in self.arn_mapping.items():
            if not param:
                continue
            for variant in normalize_lookup_keys(key):
                normalized[variant] = param
        if self.queue_name_aliases:
            for key, param in self.queue_name_aliases.items():
                if not param:
                    continue
                for variant in normalize_lookup_keys(key):
                    normalized.setdefault(variant, param)
        self._normalized_arn_map = normalized

    @property
    def normalized_arn_map(self) -> Mapping[str, str]:
        return self._normalized_arn_map

    def add_mapping(self, key: str, param_name: str) -> None:
        if not param_name:
            return
        self.arn_mapping[key] = param_name
        for variant in normalize_lookup_keys(key):
            self._normalized_arn_map[variant] = param_name

    def add_queue_alias(self, key: str, param_name: str) -> None:
        if not param_name or not key:
            return
        if self.queue_name_aliases is None:
            self.queue_name_aliases = {}
        self.queue_name_aliases[key] = param_name
        for variant in normalize_lookup_keys(key):
            self._normalized_arn_map[variant] = param_name

