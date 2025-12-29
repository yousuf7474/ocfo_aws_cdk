import argparse
import ast
import importlib.util
import sys
from pathlib import Path
from zipfile import ZipFile
from typing import Set


BASE_DIR = Path(__file__).resolve().parent
# Check both old and new locations
OLD_LAMBDA_EXPORTS_DIR = BASE_DIR / "lambda_exports"
NEW_LAMBDA_EXPORTS_DIR = BASE_DIR / "resources" / "lambdas"
LAMBDA_EXPORTS_DIR = NEW_LAMBDA_EXPORTS_DIR if NEW_LAMBDA_EXPORTS_DIR.exists() else OLD_LAMBDA_EXPORTS_DIR

# Packages that are already included in the default AWS Lambda Python runtime
# and therefore should NOT be added to per-lambda requirements.txt files.
AWS_LAMBDA_DEFAULT_PACKAGES = {
    # AWS SDK for Python and its common dependencies shipped in the runtime
    "boto3",
    "botocore",
    "s3transfer",
    "jmespath",
    "urllib3",
    "six",
    # Distributed as python-dateutil, imported as dateutil
    "dateutil",
}


def extract_all_zips() -> None:
    """
    Extract all .zip files under lambda_exports into src/ subdirectories.
    
    For new structure (resources/lambdas/<function_name>/):
    - Skip if src/ already exists (already extracted during export)
    - Extract zip to src/ if zip exists but src/ doesn't
    
    For old structure (lambda_exports/):
    - Extract zip to folder named after zip stem
    """
    if not LAMBDA_EXPORTS_DIR.exists():
        raise SystemExit(f"Lambda exports directory not found: {LAMBDA_EXPORTS_DIR}")

    # Check if this is the new structure (has function directories with src/)
    is_new_structure = any(
        (LAMBDA_EXPORTS_DIR / d / "src").exists() 
        for d in LAMBDA_EXPORTS_DIR.iterdir() 
        if d.is_dir()
    ) or LAMBDA_EXPORTS_DIR.name == "lambdas"

    if is_new_structure:
        # New structure: extract zips to src/ if needed
        for function_dir in sorted(LAMBDA_EXPORTS_DIR.iterdir()):
            if not function_dir.is_dir():
                continue
            
            src_dir = function_dir / "src"
            zip_files = list(function_dir.glob("*.zip"))
            
            # If src/ doesn't exist but zip does, extract it
            if not src_dir.exists() and zip_files:
                zip_path = zip_files[0]  # Use first zip found
                src_dir.mkdir(parents=True, exist_ok=True)
                print(f"Extracting {zip_path.name} -> {src_dir}")
                with ZipFile(zip_path, "r") as zf:
                    zf.extractall(src_dir)
    else:
        # Old structure: extract zips to folders named after zip stem
        for zip_path in sorted(LAMBDA_EXPORTS_DIR.glob("*.zip")):
            extract_dir = LAMBDA_EXPORTS_DIR / zip_path.stem
            if extract_dir.exists():
                # Remove previous extraction to ensure a clean re-run.
                import shutil
                shutil.rmtree(extract_dir, ignore_errors=True)
            extract_dir.mkdir(exist_ok=True)
            print(f"Extracting {zip_path.name} -> {extract_dir}")
            with ZipFile(zip_path, "r") as zf:
                zf.extractall(extract_dir)


def is_third_party_module(module_name: str) -> bool:
    """Best-effort check to decide if a module is likely third-party.

    Strategy:
    - If import spec cannot be found: keep it (could be vendored or missing locally).
    - If origin contains site-packages/dist-packages: treat as third-party.
    - Otherwise (built-in / stdlib): treat as not third-party.
    """
    if not module_name:
        return False

    try:
        spec = importlib.util.find_spec(module_name)
    except (ImportError, AttributeError, ValueError):
        # If Python can't reason about it, keep it as a candidate
        return True

    if spec is None or spec.origin is None:
        # Could be local to the lambda bundle or simply not installed
        return True

    origin = str(spec.origin).lower()
    if "site-packages" in origin or "dist-packages" in origin:
        return True

    # Anything else (built-in / stdlib) we skip
    return False


def collect_requirements_from_dir(code_root: Path) -> Set[str]:
    """Walk a directory, parse .py files, and collect imported top-level modules."""
    modules: Set[str] = set()

    for py_path in code_root.rglob("*.py"):
        try:
            source = py_path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            # Skip files that can't be decoded cleanly
            continue

        try:
            tree = ast.parse(source, filename=str(py_path))
        except SyntaxError:
            # Skip non-parseable Python files
            continue

        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".")[0]
                    # Skip modules that are part of the default Lambda runtime
                    if top in AWS_LAMBDA_DEFAULT_PACKAGES:
                        continue
                    if is_third_party_module(top):
                        modules.add(top)
            elif isinstance(node, ast.ImportFrom):
                # Skip relative imports (from .foo import bar)
                if node.level and node.level > 0:
                    continue
                if node.module:
                    top = node.module.split(".")[0]
                    # Skip modules that are part of the default Lambda runtime
                    if top in AWS_LAMBDA_DEFAULT_PACKAGES:
                        continue
                    if is_third_party_module(top):
                        modules.add(top)

    return modules


def generate_requirements_for_all() -> None:
    """
    For each lambda function, create a requirements.txt based on imports.
    
    Works with both old and new directory structures:
    - New: resources/lambdas/<function_name>/src/ -> requirements.txt at function root
    - Old: lambda_exports/<extracted_folder>/ -> requirements.txt in folder
    """
    if not LAMBDA_EXPORTS_DIR.exists():
        raise SystemExit(f"Lambda exports directory not found: {LAMBDA_EXPORTS_DIR}")

    # Check if this is the new structure
    is_new_structure = any(
        (LAMBDA_EXPORTS_DIR / d / "src").exists() 
        for d in LAMBDA_EXPORTS_DIR.iterdir() 
        if d.is_dir()
    ) or LAMBDA_EXPORTS_DIR.name == "lambdas"

    for function_dir in sorted(LAMBDA_EXPORTS_DIR.iterdir()):
        if not function_dir.is_dir():
            continue
        
        if is_new_structure:
            # New structure: analyze src/ subdirectory, write requirements.txt at function root
            src_dir = function_dir / "src"
            if not src_dir.exists():
                continue
            
            code_root = src_dir
            req_path = function_dir / "requirements.txt"
        else:
            # Old structure: analyze the directory itself
            # Skip if no corresponding zip file exists
            if not (LAMBDA_EXPORTS_DIR / f"{function_dir.name}.zip").exists():
                continue
            
            code_root = function_dir
            req_path = function_dir / "requirements.txt"

        print(f"Analyzing Python imports in {code_root}")
        modules = collect_requirements_from_dir(code_root)

        if not modules:
            print(f"  No third-party imports detected; writing empty requirements.txt at {req_path}")
            req_path.write_text("", encoding="utf-8")
            continue

        lines = sorted(modules)
        print(f"  Writing {len(lines)} requirement(s) to {req_path}")
        req_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Extract Lambda zips and generate per-function requirements.txt"
    )
    parser.add_argument(
        "--profile",
        default="ocfo_test",
        help="AWS profile (not used directly; kept for consistency across scripts)",
    )
    parser.add_argument(
        "--region",
        default="us-east-1",
        help="AWS region (not used directly; kept for consistency across scripts)",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    parse_args(argv)  # Parsed for consistency/logging; currently unused.
    extract_all_zips()
    generate_requirements_for_all()


if __name__ == "__main__":
    main()
