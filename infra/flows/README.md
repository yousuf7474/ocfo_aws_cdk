# Contact Flow Processing Pipeline

> **See also**: [Infrastructure README](../README.md) for overview of the entire infrastructure module.

This directory contains the composable pipeline for transforming Amazon Connect contact flow templates from JSON files into CloudFormation-ready content.

## Overview

The flow processing pipeline transforms static Connect flow templates (exported from the Connect UI) into environment-aware flows that use SSM Parameter Store dynamic references instead of hardcoded ARNs. This enables:

- **Multi-environment deployments**: Same templates work across dev/staging/prod
- **Resource abstraction**: Flows reference logical names, not concrete ARNs
- **Dynamic resolution**: ARNs resolved at runtime via SSM Parameter Store
- **Template normalization**: Consistent formatting and validation

## Architecture

The pipeline follows a **transform chain** pattern where each stage applies specific transformations:

```
Template JSON
    ↓
[Pre-transforms] (optional custom transforms)
    ↓
[ARN Replacement] (hardcoded ARNs → SSM dynamic refs)
    ↓
[Attribute Rewriting] (queues, modules, Lex bots)
    ↓
[Prompt Rewriting] (prompt parameters)
    ↓
[Hours Rewriting] (hours of operation parameters)
    ↓
[Action Normalization] (sanitize identifiers, normalize actions)
    ↓
[Metadata Cleaning] (strip editor artifacts)
    ↓
[Post-transforms] (optional custom transforms)
    ↓
Final JSON String (ready for CloudFormation)
```

## Files

### `pipeline.py`

**Purpose**: Main pipeline orchestrator that applies all transformations in sequence.

**Key Function**:

- `build_flow_content(template, context, config) -> str`: Main entry point that processes a flow template through the entire pipeline

**Pipeline Stages**:

1. **Pre-transforms**: Custom transformations applied before standard processing
2. **ARN Replacement**: Replaces hardcoded ARNs with SSM dynamic references
3. **Attribute Rewriting**: Updates queue, module, and Lex bot references in Attributes blocks
4. **Prompt Rewriting**: Replaces prompt text with SSM parameter references
5. **Hours Rewriting**: Replaces hours of operation ARNs with SSM parameter references
6. **Action Normalization**: Sanitizes action identifiers and normalizes action parameters
7. **Metadata Cleaning**: Strips editor-specific metadata not accepted by Connect API
8. **Post-transforms**: Custom transformations applied after standard processing

**Usage Example**:
```python
from flows.pipeline import build_flow_content
from flows.config import FlowBuildConfig, FlowContext

config = FlowBuildConfig(
    logical_name="MainFlow",
    flow_type="CONTACT_FLOW",
    description="Main contact flow",
    hours_param_name="/connect/project/env/hours/ccu",
    prompt_param_name="/connect/project/env/prompt/shortmusic",
)

content = build_flow_content(
    template=flow_json_dict,
    context=flow_context,
    config=config
)
# Returns JSON string ready for CloudFormation
```

---

### `config.py`

**Purpose**: Dataclasses used to configure contact flow processing pipelines.

**Key Components**:

- **`AttributeRewriteConfig`**: Per-flow overrides for attribute rewriting
  - `customer_queue_param_name`: Override default customer queue parameter
  - `service_desk_queue_param_name`: Override service desk queue parameter
  - `lex_attribute_params_override`: Override Lex attribute parameter mappings

- **`PipelineOptions`**: Flags controlling optional pipeline stages
  - `normalize_actions`: Enable action identifier normalization (default: True)
  - `allow_input_timeout_error`: Allow InputTimeLimitExceeded errors (default: True)

- **`FlowBuildConfig`**: Describes desired output for template processing
  - `logical_name`: Logical name for the flow
  - `flow_type`: Connect flow type (CONTACT_FLOW, CUSTOMER_QUEUE, etc.)
  - `description`: Flow description
  - `hours_param_name`: SSM parameter name for hours of operation
  - `prompt_param_name`: SSM parameter name for prompts
  - `attribute_config`: AttributeRewriteConfig instance
  - `pipeline_options`: PipelineOptions instance
  - `pre_transforms`: Sequence of custom transform functions
  - `post_transforms`: Sequence of custom transform functions

- **`FlowContext`**: Shared resources used across multiple flow builds
  - `arn_mapping`: Mapping of legacy ARNs to SSM parameter names
  - `queue_params`: Mapping of queue names to SSM parameter names
  - `module_params`: Mapping of module names to SSM parameter names
  - `lex_attribute_params`: Mapping of Lex attribute keys to SSM parameter names
  - `default_customer_queue_param`: Default customer queue SSM parameter
  - `oft_customer_queue_param`: OFT-specific customer queue parameter (optional)
  - `ccu_customer_queue_param`: CCU-specific customer queue parameter (optional)
  - `token_registry`: TokenRegistry for flow ARN tokenization
  - `queue_name_aliases`: Additional queue name aliases for ARN mapping

**Key Features**:

- **Normalized ARN Map**: FlowContext automatically normalizes ARN keys (case-insensitive, handles variants) for flexible matching
- **Dynamic Mapping**: Supports adding mappings and queue aliases at runtime
- **Token Registry**: Integrates with token system for flow ARN references

**Usage Example**:
```python
from flows.config import FlowContext, FlowBuildConfig, AttributeRewriteConfig
from flows.tokens import TokenRegistry

context = FlowContext(
    arn_mapping={
        "arn:aws:lambda:us-west-2:123:function:my-function": "/connect/proj/env/lambda/my-fn/arn",
    },
    queue_params={
        "BasicQueue": "/connect/proj/env/queue/basic",
    },
    module_params={
        "BroadcastModule": "/connect/proj/env/module/broadcast",
    },
    lex_attribute_params={
        "MainMenuBot": "/connect/proj/env/lex/main-menu/alias",
    },
    default_customer_queue_param="/connect/proj/env/queue/customer",
    token_registry=TokenRegistry(),
)

config = FlowBuildConfig(
    logical_name="MainFlow",
    flow_type="CONTACT_FLOW",
    description="Main flow",
    attribute_config=AttributeRewriteConfig(
        customer_queue_param_name="/connect/proj/env/queue/ccu-customer",
    ),
)
```

---

### `flow_factory.py`

**Purpose**: Utilities for constructing contact flows from templates using the pipeline.

**Key Class**:

- **`FlowFactory`**: Factory for building Connect flows and publishing SSM parameters
  - `build_flow(template, config, name) -> CfnContactFlow`: Builds a CloudFormation contact flow resource
  - `publish_parameter(logical_id, parameter_name, value) -> StringParameter`: Publishes SSM parameter
  - `register_token(legacy_identifier, token_name, token_value)`: Registers a token for flow ARN references

**Usage Example**:
```python
from flows.flow_factory import FlowFactory
from flows.config import FlowBuildConfig

factory = FlowFactory(
    scope=stack,
    instance_arn=connect_instance_arn,
    context=flow_context,
)

flow = factory.build_flow(
    logical_id="MainFlow",
    template=flow_json_dict,
    config=flow_build_config,
    name="OCFO-CCU-MainFlow",
)

param = factory.publish_parameter(
    logical_id="MainFlowParam",
    parameter_name="/connect/proj/env/flow/main",
    value=flow.attr_contact_flow_arn,
)
```

---

### `arn_replacer.py`

**Purpose**: Replaces hardcoded ARNs in flow templates with SSM dynamic references.

**Key Function**:

- `replace_identifiers(data, normalized_arn_map, token_registry) -> dict`: Walks the flow JSON and replaces ARNs with SSM references or tokens

**Features**:

- **Case-insensitive matching**: Handles ARN variants (different cases, formats)
- **Token support**: Uses TokenRegistry for flow ARN references that need to be inlined
- **Deep traversal**: Recursively processes all nested structures

**ARN Patterns Replaced**:

- Lambda function ARNs: `arn:aws:lambda:region:account:function:name`
- Lex bot/alias ARNs: `arn:aws:lex:region:account:bot-alias/bot-id/alias-id`
- Connect queue ARNs: `arn:aws:connect:region:account:instance/id/queue/queue-id`
- Connect hours ARNs: `arn:aws:connect:region:account:instance/id/operating-hours/hours-id`
- Connect flow ARNs: `arn:aws:connect:region:account:instance/id/contact-flow/flow-id`

**Usage Example**:
```python
from flows.arn_replacer import replace_identifiers

arn_map = {
    "arn:aws:lambda:us-west-2:123:function:my-fn": "/connect/proj/env/lambda/my-fn/arn",
}

result = replace_identifiers(
    data=flow_json_dict,
    normalized_arn_map=arn_map,
    token_registry=token_registry,
)
```

---

### `attribute_rewriter.py`

**Purpose**: Rewrites Parameters.Attributes blocks with environment-specific references.

**Key Function**:

- `rewrite_attributes(obj, queue_params, module_params, lex_attribute_params, default_customer_queue_param, attribute_config) -> Any`: Recursively processes flow JSON and updates Attributes blocks

**Features**:

- **Queue rewriting**: Replaces queue ARNs in Attributes with SSM references
- **Module rewriting**: Updates FlowModuleId references
- **Lex rewriting**: Updates Lex bot ARNs in Attributes
- **Special attributes**: Handles `OCFOCustomerQueue` and `OCFOSDCustomerQueue` specially

**Attribute Keys Handled**:

- `OCFOCustomerQueue`: Uses customer queue parameter (flow-specific override supported)
- `OCFOSDCustomerQueue`: Uses service desk queue parameter
- Queue names: Any key matching a queue name in `queue_params`
- Lex attributes: Keys matching Lex attribute parameters

**Usage Example**:
```python
from flows.attribute_rewriter import rewrite_attributes

result = rewrite_attributes(
    obj=flow_json_dict,
    queue_params={"BasicQueue": "/connect/proj/env/queue/basic"},
    module_params={"BroadcastModule": "/connect/proj/env/module/broadcast"},
    lex_attribute_params={"MainMenuBot": "/connect/proj/env/lex/main-menu/alias"},
    default_customer_queue_param="/connect/proj/env/queue/customer",
    attribute_config=AttributeRewriteConfig(),
)
```

---

### `action_normalizer.py`

**Purpose**: Low-risk action normalization helpers for sanitizing action identifiers and normalizing action parameters.

**Key Function**:

- `normalize_actions(data, allow_input_timeout_error) -> dict`: Normalizes action identifiers and parameters

**Features**:

- **Identifier sanitization**: Ensures action identifiers are valid (alphanumeric, hyphens, underscores)
- **Uniqueness**: Ensures all identifiers are unique within a flow
- **Transition rewriting**: Updates NextAction references in transitions
- **Metadata rewriting**: Updates ActionMetadata children and fragments

**Normalization Rules**:

1. **Identifier sanitization**: Removes invalid characters, ensures uniqueness
2. **StartAction**: Updates to use normalized identifier
3. **Transitions**: Updates NextAction in all transition types (NextAction, Conditions, Errors)
4. **ActionMetadata**: Updates children and fragments arrays with normalized identifiers

**Usage Example**:
```python
from flows.action_normalizer import normalize_actions

result = normalize_actions(
    data=flow_json_dict,
    allow_input_timeout_error=True,
)
```

---

### `module_rewriter.py`

**Purpose**: Handles rewriting of flow module references in contact flows.

**Key Functions**:

- `replace_attribute_modules(attrs, module_params) -> None`: Updates module references in Attributes blocks
- `replace_flow_module_reference(flow_module_id, module_params) -> str`: Replaces FlowModuleId with SSM reference

**Usage Example**:
```python
from flows.module_rewriter import replace_flow_module_reference

module_id = replace_flow_module_reference(
    flow_module_id="arn:aws:connect:.../module/id",
    module_params={"BroadcastModule": "/connect/proj/env/module/broadcast"},
)
```

---

### `prompt_rewriter.py`

**Purpose**: Rewrites prompt text with SSM parameter references.

**Key Function**:

- `rewrite_prompts(data, prompt_param_name) -> dict`: Replaces prompt text with SSM dynamic reference

**Usage Example**:
```python
from flows.prompt_rewriter import rewrite_prompts

result = rewrite_prompts(
    data=flow_json_dict,
    prompt_param_name="/connect/proj/env/prompt/shortmusic",
)
```

---

### `hours_rewriter.py`

**Purpose**: Rewrites hours of operation ARNs with SSM parameter references.

**Key Function**:

- `rewrite_hours(data, hours_param_name) -> dict`: Replaces hours ARNs with SSM dynamic reference

**Usage Example**:
```python
from flows.hours_rewriter import rewrite_hours

result = rewrite_hours(
    data=flow_json_dict,
    hours_param_name="/connect/proj/env/hours/ccu",
)
```

---

### `metadata_cleaner.py`

**Purpose**: Strips editor-specific metadata artifacts not accepted by Connect API.

**Key Function**:

- `strip_editor_artifacts(data) -> dict`: Removes editor-specific metadata

**Artifacts Removed**:

- Editor position/geometry data
- Visual layout information
- Non-standard metadata fields

**Usage Example**:
```python
from flows.metadata_cleaner import strip_editor_artifacts

result = strip_editor_artifacts(data=flow_json_dict)
```

---

### `tokens.py`

**Purpose**: Token registration and serialization helpers for contact flows.

**Key Components**:

- **`TokenRegistry`**: Keeps track of flow tokens that should be inlined in serialized content
  - `register(legacy_identifier, token_name, token_value)`: Registers a token
  - `placeholder_for(value) -> TokenPlaceholder | None`: Gets placeholder for a value
  - `stringify(data) -> str`: Serializes data with token placeholders replaced

**Token System**:

The token system allows flow ARNs to be referenced in other flows. When a flow ARN is registered as a token, it's replaced with a placeholder (`@@TOKEN::TokenName@@`) during serialization, then replaced with the actual ARN value using CloudFormation's `Fn::Join`.

**Usage Example**:
```python
from flows.tokens import TokenRegistry

registry = TokenRegistry()
registry.register(
    legacy_identifier="arn:aws:connect:.../flow/old-id",
    token_name="ReferenceFlowArn",
    token_value=reference_flow.attr_contact_flow_arn,
)

# In flow JSON, the ARN is replaced with @@TOKEN::ReferenceFlowArn@@
# During stringify(), it's replaced with the actual CloudFormation reference
content = registry.stringify(flow_json_dict)
```

---

### `utils.py`

**Purpose**: Utility functions for flow processing.

**Key Functions**:

- `as_ssm_ref(param_name) -> str`: Formats SSM parameter name as Connect dynamic reference
- `normalize_lookup_keys(key) -> list[str]`: Generates lookup key variants (case-insensitive, etc.)

**SSM Reference Format**:

Connect uses the format: `{{resolve:ssm:parameter-name}}`

**Usage Example**:
```python
from flows.utils import as_ssm_ref, normalize_lookup_keys

ref = as_ssm_ref("/connect/proj/env/queue/basic")
# Returns: "{{resolve:ssm:/connect/proj/env/queue/basic}}"

variants = normalize_lookup_keys("BasicQueue")
# Returns: ["BasicQueue", "basicqueue", "BASICQUEUE", "basic-queue", ...]
```

---

## Pipeline Flow Example

Here's a complete example of processing a flow template:

```python
from flows.pipeline import build_flow_content
from flows.config import FlowBuildConfig, FlowContext, AttributeRewriteConfig
from flows.tokens import TokenRegistry

# 1. Set up context with ARN mappings
context = FlowContext(
    arn_mapping={
        "arn:aws:lambda:us-west-2:123:function:faq-fn": "/connect/proj/env/lambda/faq/arn",
        "arn:aws:lex:us-west-2:123:bot-alias/456/789": "/connect/proj/env/lex/main-menu/alias",
    },
    queue_params={
        "BasicQueue": "/connect/proj/env/queue/basic",
    },
    module_params={
        "BroadcastModule": "/connect/proj/env/module/broadcast",
    },
    lex_attribute_params={
        "MainMenuBot": "/connect/proj/env/lex/main-menu/alias",
    },
    default_customer_queue_param="/connect/proj/env/queue/customer",
    token_registry=TokenRegistry(),
)

# 2. Configure build settings
config = FlowBuildConfig(
    logical_name="MainFlow",
    flow_type="CONTACT_FLOW",
    description="Main contact flow",
    hours_param_name="/connect/proj/env/hours/ccu",
    prompt_param_name="/connect/proj/env/prompt/shortmusic",
    attribute_config=AttributeRewriteConfig(
        customer_queue_param_name="/connect/proj/env/queue/ccu-customer",
    ),
)

# 3. Process template
with open("flow_template.json") as f:
    template = json.load(f)

content = build_flow_content(
    template=template,
    context=context,
    config=config,
)

# 4. Use in CloudFormation
flow = connect.CfnContactFlow(
    stack,
    "MainFlow",
    instance_arn=instance_arn,
    name="OCFO-CCU-MainFlow",
    content=content,  # Processed JSON string
)
```

## Custom Transforms

You can add custom transforms using the `pre_transforms` and `post_transforms` parameters:

```python
def custom_transform(data: dict) -> dict:
    # Modify data
    return data

config = FlowBuildConfig(
    # ... other config ...
    pre_transforms=(custom_transform,),  # Applied before standard pipeline
    post_transforms=(another_transform,),  # Applied after standard pipeline
)
```

## Best Practices

1. **Always use FlowContext**: Don't manually build ARN mappings; use FlowContext's normalization
2. **Register tokens early**: Register flow ARN tokens before processing dependent flows
3. **Use AttributeRewriteConfig**: Override customer queue parameters per-flow when needed
4. **Test transforms**: Test custom transforms in isolation before adding to pipeline
5. **Validate output**: Always validate processed JSON before deploying

## Troubleshooting

### ARNs Not Replaced

- Check that ARN is in `context.arn_mapping` or `context.queue_name_aliases`
- Verify ARN format matches exactly (case-insensitive matching helps)
- Check `normalize_lookup_keys()` variants if using queue names

### Invalid JSON Output

- Ensure all transforms return valid dict/list/primitive types
- Check for circular references in token registry
- Validate JSON structure before passing to CloudFormation

### Missing SSM References

- Verify parameter names are correct (no typos)
- Check that `as_ssm_ref()` is being called correctly
- Ensure SSM parameters exist before flow references them

## Related Documentation

- See `../config/README.md` for domain resource configuration
- See `../stacks/contact_flows_stack.py` for usage in CDK stacks
- See AWS Connect documentation for flow JSON schema

