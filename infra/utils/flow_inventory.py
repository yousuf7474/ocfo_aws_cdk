import json
import os
import re
from typing import Dict, Iterable, Set, Tuple


def _iter_json_files(base_dir: str) -> Iterable[str]:
    for root, _dirs, files in os.walk(base_dir):
        for f in files:
            if f.lower().endswith(".json"):
                yield os.path.join(root, f)


def _load_json(path: str) -> dict:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _extract_lambda_names_from_actions(doc: dict) -> Set[str]:
    names: Set[str] = set()
    actions = doc.get("Actions")
    if not isinstance(actions, list):
        return names
    for action in actions:
        if not isinstance(action, dict):
            continue
        params = action.get("Parameters")
        if not isinstance(params, dict):
            continue
        arn_val = params.get("LambdaFunctionARN")
        if isinstance(arn_val, str):
            # arn:aws:lambda:region:acct:function:<name>
            m = re.search(r"arn:aws:lambda:[^:]+:\d+:function:([A-Za-z0-9-_]+)", arn_val)
            if m:
                names.add(m.group(1))
        # Some flows may place an attribute reference here; ignore non-ARNs
    return names


def normalize_function_name(raw_name: str, project: str, environment: str) -> str:
    """
    Normalize a Lambda function name down to the logical base name we deploy.
    Strips standard {project}-{environment}- prefixes when present.
    """
    prefix = f"{project}-{environment}-"
    if raw_name.startswith(prefix):
        return raw_name[len(prefix) :]
    return raw_name


def find_lambda_function_names_in_flows(
    base_dir: str, project: str, environment: str
) -> Tuple[Set[str], Dict[str, str]]:
    """
    Scan all JSON under base_dir (including modules) and return:
      - a set of normalized function names referenced by flows/modules
      - a mapping from original referenced name -> normalized name
    """
    referenced: Set[str] = set()
    name_map: Dict[str, str] = {}
    for path in _iter_json_files(base_dir):
        try:
            doc = _load_json(path)
        except Exception:
            continue
        for raw in _extract_lambda_names_from_actions(doc):
            norm = normalize_function_name(raw, project=project, environment=environment)
            referenced.add(norm)
            name_map[raw] = norm
    return referenced, name_map



