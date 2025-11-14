from typing import Any, Dict
import re

from jinja2 import Environment, StrictUndefined, Undefined


def _ssm(param_name: str) -> str:
    """
    Render an AWS dynamic reference to SSM Parameter Store for use in Connect flow JSON.
    """
    return f"{{{{resolve:ssm:{param_name}}}}}"


def create_env() -> Environment:
    # Keep a standard environment available for future use,
    # but our renderer below avoids interpreting non-ssm {{ ... }} tokens
    env = Environment(undefined=StrictUndefined, autoescape=False, trim_blocks=True, lstrip_blocks=True)
    env.globals["ssm"] = _ssm
    return env


def _eval_path(expr: str, ctx: Dict[str, Any]) -> Any:
    """
    Evaluate a simple dotted/bracket path like:
    - lambda_params['name']
    - queue_params["Key"]
    Returns None if the path cannot be resolved.
    """
    # Strip surrounding whitespace
    expr = expr.strip()
    # If this is a quoted literal, just return it without quotes
    if (expr.startswith("'") and expr.endswith("'")) or (expr.startswith('"') and expr.endswith('"')):
        return expr[1:-1]

    # Root name
    m = re.match(r"^([A-Za-z_]\w*)(.*)$", expr)
    if not m:
        return None
    root_name, rest = m.group(1), m.group(2)
    cur = ctx.get(root_name)
    if cur is None:
        return None

    # Parse successive bracket lookups: ['key'] or ["key"]
    while rest:
        bm = re.match(r"^\[\s*('|\")([^'\"]+)\1\s*\](.*)$", rest)
        if not bm:
            # Unsupported/unsafe expression – bail
            return None
        key = bm.group(2)
        rest = bm.group(3)
        if not isinstance(cur, dict):
            return None
        cur = cur.get(key)
        if cur is None:
            return None

    return cur


def render_string(template_str: str, context: Dict[str, Any] | None = None) -> str:
    """
    Render a template string, but only evaluate ssm(...) occurrences.
    All other {{ ... }} constructs (e.g., native Amazon Connect placeholders like
    {{ $.Attributes.X }}) are preserved verbatim to avoid Jinja conflicts.
    """
    ctx = context or {}

    # Regex to find {{ ssm(<expr>) }} where <expr> can be a quoted literal
    # or a simple nested-lookup path like lambda_params['foo'].
    pattern = re.compile(r"\{\{\s*ssm\((.*?)\)\s*\}\}")

    def _replace(match: re.Match) -> str:
        raw_expr = match.group(1)
        resolved = _eval_path(raw_expr, ctx)
        if resolved is None:
            # Fall back to attempting a minimal Jinja evaluation of just this token
            try:
                env = Environment(undefined=Undefined, autoescape=False)
                env.globals["ssm"] = _ssm
                tmpl = env.from_string("{{ ssm(" + raw_expr + ") }}")
                return tmpl.render(**ctx)
            except Exception:
                # Leave token unchanged if we cannot resolve
                return match.group(0)
        return _ssm(str(resolved))

    # Replace all ssm(...) occurrences
    rendered = pattern.sub(_replace, template_str)
    return rendered


