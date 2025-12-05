# Utility Modules

> **See also**: [Infrastructure README](../README.md) for overview of the entire infrastructure module.

This directory contains utility functions and helpers used across the infrastructure codebase.

## Overview

The `utils` module provides shared functionality for:
- **Flow Inventory**: Scanning contact flow JSON files to discover Lambda function dependencies
- **Jinja Templating**: Rendering template strings with SSM parameter references

## Files

### `flow_inventory.py`

**Purpose**: Scans contact flow JSON files to discover Lambda function names referenced in flows.

**Key Functions**:

- **`find_lambda_function_names_in_flows(base_dir, project, environment) -> Tuple[Set[str], Dict[str, str]]`**
  - Scans all JSON files under `base_dir` (including modules)
  - Returns:
    - Set of normalized function names referenced by flows/modules
    - Mapping from original referenced name → normalized name

- **`normalize_function_name(raw_name, project, environment) -> str`**
  - Normalizes a Lambda function name down to the logical base name
  - Strips standard `{project}-{environment}-` prefixes when present
  - Example: `dc-ocfo-dev-faq-content-retrieval-function` → `faq-content-retrieval-function`

**Lambda ARN Extraction**:

The module extracts Lambda function names from flow JSON by:
1. Walking all actions in the flow
2. Looking for `Parameters.LambdaFunctionARN` fields
3. Parsing ARN format: `arn:aws:lambda:region:account:function:name`
4. Extracting the function name from the ARN

**Usage Example**:
```python
from utils.flow_inventory import find_lambda_function_names_in_flows

# Scan all flows in connect_flows directory
referenced_functions, name_map = find_lambda_function_names_in_flows(
    base_dir="connect_flows/oft",
    project="dc-ocfo",
    environment="dev",
)

print(referenced_functions)
# {'faq-content-retrieval-function', 'ocfo-prompts-lambda', 'connect-qic-dynamic-agent'}

print(name_map)
# {
#     'dc-ocfo-dev-faq-content-retrieval-function': 'faq-content-retrieval-function',
#     'ocfo-prompts-lambda': 'ocfo-prompts-lambda',
# }
```

**Use Cases**:

1. **Lambda Stack Deployment**: Discover which Lambda functions need to be deployed based on flow references
2. **Dependency Analysis**: Understand which flows depend on which Lambda functions
3. **Migration**: Map legacy function names to new normalized names

**Implementation Details**:

- **Recursive Scanning**: Uses `os.walk()` to scan all subdirectories
- **JSON Parsing**: Handles malformed JSON gracefully (continues on error)
- **ARN Pattern Matching**: Uses regex to extract function names from ARNs
- **Name Normalization**: Strips project/environment prefixes for consistency

---

### `jinja.py`

**Purpose**: Renders template strings with SSM parameter references while preserving Connect placeholders.

**Key Functions**:

- **`render_string(template_str, context) -> str`**
  - Renders a template string, but only evaluates `ssm(...)` occurrences
  - Preserves all other `{{ ... }}` constructs (e.g., Connect placeholders like `{{ $.Attributes.X }}`)
  - Returns rendered string with SSM dynamic references

- **`create_env() -> Environment`**
  - Creates a Jinja2 environment with `ssm()` global function
  - Configured with `StrictUndefined` for safety

- **`_ssm(param_name) -> str`**
  - Formats SSM parameter name as Connect dynamic reference
  - Returns: `{{resolve:ssm:parameter-name}}`

- **`_eval_path(expr, ctx) -> Any`**
  - Evaluates simple dotted/bracket paths like `lambda_params['name']` or `queue_params["Key"]`
  - Returns None if path cannot be resolved
  - Supports quoted literals and nested lookups

**Template Syntax**:

The module supports a limited template syntax for SSM parameter references:

```python
# Simple SSM reference
template = "{{ ssm('/connect/proj/env/lambda/my-fn/arn') }}"
# Renders to: {{resolve:ssm:/connect/proj/env/lambda/my-fn/arn}}

# Context-based reference
template = "{{ ssm(lambda_params['my-function']) }}"
context = {"lambda_params": {"my-function": "/connect/proj/env/lambda/my-fn/arn"}}
# Renders to: {{resolve:ssm:/connect/proj/env/lambda/my-fn/arn}}

# Connect placeholders are preserved
template = "{{ $.Attributes.QueueName }}"
# Renders to: {{ $.Attributes.QueueName }} (unchanged)
```

**Key Features**:

1. **Selective Evaluation**: Only evaluates `{{ ssm(...) }}` patterns, leaving other `{{ ... }}` untouched
2. **Context Support**: Supports context dictionaries for dynamic parameter resolution
3. **Path Evaluation**: Supports simple path expressions for nested context lookups
4. **Fallback Handling**: Falls back to Jinja2 evaluation if path evaluation fails
5. **Error Handling**: Leaves tokens unchanged if resolution fails

**Usage Example**:
```python
from utils.jinja import render_string

# Simple SSM reference
template = "Lambda ARN: {{ ssm('/connect/proj/env/lambda/my-fn/arn') }}"
result = render_string(template)
# Returns: "Lambda ARN: {{resolve:ssm:/connect/proj/env/lambda/my-fn/arn}}"

# Context-based reference
template = "{{ ssm(lambda_params['faq-function']) }}"
context = {
    "lambda_params": {
        "faq-function": "/connect/proj/env/lambda/faq/arn",
    }
}
result = render_string(template, context)
# Returns: "{{resolve:ssm:/connect/proj/env/lambda/faq/arn}}"

# Mixed with Connect placeholders
template = """
Queue: {{ ssm(queue_params['BasicQueue']) }}
Attribute: {{ $.Attributes.CustomerName }}
"""
context = {
    "queue_params": {
        "BasicQueue": "/connect/proj/env/queue/basic",
    }
}
result = render_string(template, context)
# Returns:
# Queue: {{resolve:ssm:/connect/proj/env/queue/basic}}
# Attribute: {{ $.Attributes.CustomerName }}
```

**Implementation Details**:

- **Regex Pattern Matching**: Uses regex to find `{{ ssm(...) }}` patterns
- **Path Parsing**: Parses simple dotted/bracket paths (not full Python expressions)
- **Jinja2 Fallback**: Falls back to Jinja2 if path evaluation fails
- **Preservation**: All non-ssm `{{ ... }}` patterns are preserved verbatim

**Why Not Full Jinja2**:

The module uses a hybrid approach instead of full Jinja2 because:
1. **Connect Placeholders**: Connect uses `{{ ... }}` for its own placeholders (e.g., `{{ $.Attributes.X }}`)
2. **Conflict Avoidance**: Full Jinja2 would try to evaluate Connect placeholders, causing errors
3. **Selective Processing**: Only processes `ssm(...)` calls, leaving everything else untouched

---

## Common Patterns

### Discovering Lambda Dependencies

```python
from utils.flow_inventory import find_lambda_function_names_in_flows

# Scan flows for Lambda references
functions, name_map = find_lambda_function_names_in_flows(
    base_dir="connect_flows/oft",
    project="dc-ocfo",
    environment="dev",
)

# Use discovered functions in Lambda stack
lambda_stack = LambdaStack(
    ...,
    enabled_lambda_names=functions,
    additional_function_names=list(functions),
)
```

### Rendering Templates with SSM References

```python
from utils.jinja import render_string

# Template with SSM references
template = """
{
    "LambdaFunctionARN": "{{ ssm(lambda_params['my-function']) }}",
    "QueueId": "{{ ssm(queue_params['BasicQueue']) }}",
    "CustomerName": "{{ $.Attributes.CustomerName }}"
}
"""

# Context with parameter mappings
context = {
    "lambda_params": {
        "my-function": "/connect/proj/env/lambda/my-fn/arn",
    },
    "queue_params": {
        "BasicQueue": "/connect/proj/env/queue/basic",
    },
}

# Render template
rendered = render_string(template, context)
# Returns JSON with SSM dynamic references and preserved Connect placeholders
```

## Best Practices

1. **Flow Inventory**: Run flow inventory before deploying Lambda stack to ensure all required functions are included
2. **Template Rendering**: Use `render_string()` for any templates that need SSM parameter injection
3. **Context Management**: Keep context dictionaries organized by resource type (lambda_params, queue_params, etc.)
4. **Error Handling**: Handle cases where flows reference non-existent Lambda functions gracefully

## Troubleshooting

### Lambda Function Not Found

- Check that flow inventory scanned the correct directory
- Verify function name normalization (project/environment prefix stripping)
- Ensure function is included in `enabled_lambda_names` for Lambda stack

### Template Rendering Issues

- Verify SSM parameter paths exist in context
- Check that `ssm(...)` syntax is correct (parentheses, quotes)
- Ensure Connect placeholders are not being evaluated (they should be preserved)

### Path Evaluation Failures

- Use simple paths: `lambda_params['key']` or `queue_params["key"]`
- Avoid complex expressions (not supported)
- Use quoted literals for direct parameter names: `ssm('/connect/proj/env/param')`

## Related Documentation

- See `../flows/README.md` for flow processing pipeline
- See `../stacks/lambda_stack.py` for Lambda stack deployment
- See AWS SSM Parameter Store documentation for parameter naming conventions

