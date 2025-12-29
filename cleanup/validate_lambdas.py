#!/usr/bin/env python3
"""
AWS Lambda Functions Validation Script
Validates deployed Lambda functions against local resource definitions.
Checks: function existence, name, runtime, handler, timeout, memory, environment variables

Uses multiprocessing for faster execution.
"""

import argparse
import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Any, Set


@dataclass
class LambdaValidation:
    """Stores validation results for a Lambda function."""
    function_name: str
    status: str  # 'OK', 'MISSING', 'NAME_CHANGED', 'CONFIG_DIFF', 'ENV_MISSING'
    local_config: Optional[Dict] = None
    deployed_config: Optional[Dict] = None
    differences: List[str] = field(default_factory=list)
    missing_env_vars: List[str] = field(default_factory=list)
    env_var_mismatches: List[str] = field(default_factory=list)


class LambdaValidator:
    """Validates AWS Lambda functions against local definitions."""
    
    def __init__(self, resources_path: str, region: str = "us-east-1", 
                 aws_profile: Optional[str] = None, account_id: Optional[str] = None):
        self.resources_path = Path(resources_path)
        self.region = region
        self.lambdas_path = self.resources_path / "lambdas"
        self.validation_results: List[LambdaValidation] = []
        self._deployed_functions_cache: Dict[str, Dict] = {}
        self.aws_profile = aws_profile
        self.account_id = account_id
        
    def run_aws_cli(self, command: List[str]) -> Optional[Dict]:
        """Execute AWS CLI command and return JSON result."""
        try:
            full_cmd = ["aws"] + command + ["--region", self.region, "--output", "json"]
            if self.aws_profile:
                full_cmd.extend(["--profile", self.aws_profile])
            result = subprocess.run(full_cmd, capture_output=True, text=True, timeout=30)
            if result.returncode == 0 and result.stdout.strip():
                return json.loads(result.stdout)
            return None
        except (subprocess.TimeoutExpired, json.JSONDecodeError, Exception) as e:
            return None

    def list_deployed_functions(self) -> Dict[str, Dict]:
        """List all deployed Lambda functions."""
        if self._deployed_functions_cache:
            return self._deployed_functions_cache
            
        functions = {}
        next_marker = None
        
        while True:
            cmd = ["lambda", "list-functions"]
            if next_marker:
                cmd.extend(["--marker", next_marker])
            
            result = self.run_aws_cli(cmd)
            if result and "Functions" in result:
                for func in result["Functions"]:
                    functions[func["FunctionName"]] = func
                next_marker = result.get("NextMarker")
                if not next_marker:
                    break
            else:
                break
        
        self._deployed_functions_cache = functions
        return functions

    def get_function_details(self, function_name: str) -> Optional[Dict]:
        """Get detailed Lambda function configuration."""
        cmd = ["lambda", "get-function", "--function-name", function_name]
        return self.run_aws_cli(cmd)

    def get_function_configuration(self, function_name: str) -> Optional[Dict]:
        """Get Lambda function configuration (runtime, handler, etc.)."""
        cmd = ["lambda", "get-function-configuration", "--function-name", function_name]
        return self.run_aws_cli(cmd)

    def load_local_lambda_config(self, lambda_dir: Path) -> Dict:
        """Load local Lambda function configuration."""
        config = {
            "function": None,
            "get_function": None,
            "source_files": []
        }
        
        # Load function.json
        function_json = lambda_dir / "function.json"
        if function_json.exists():
            with open(function_json, 'r') as f:
                config["function"] = json.load(f)
        
        # Load get-function.json (contains full AWS response)
        get_function_json = lambda_dir / "get-function.json"
        if get_function_json.exists():
            with open(get_function_json, 'r') as f:
                config["get_function"] = json.load(f)
        
        # List source files
        src_dir = lambda_dir / "src"
        if src_dir.exists():
            config["source_files"] = [f.name for f in src_dir.iterdir() if f.is_file()]
        
        return config

    def compare_configuration(self, local_config: Dict, deployed_config: Dict) -> List[str]:
        """Compare local and deployed Lambda configurations."""
        differences = []
        
        local_func = local_config.get("function", {})
        local_get_func = local_config.get("get_function", {})
        deployed_configuration = deployed_config.get("Configuration", {})
        
        # Use get-function.json Configuration if available, otherwise use function.json
        if local_get_func and "Configuration" in local_get_func:
            local_cfg = local_get_func["Configuration"]
        else:
            local_cfg = local_func
        
        # Compare runtime
        local_runtime = local_cfg.get("runtime") or local_cfg.get("Runtime", "")
        deployed_runtime = deployed_configuration.get("Runtime", "")
        if local_runtime and local_runtime != deployed_runtime:
            differences.append(f"Runtime mismatch: local='{local_runtime}' vs deployed='{deployed_runtime}'")
        
        # Compare handler
        local_handler = local_cfg.get("handler") or local_cfg.get("Handler", "")
        deployed_handler = deployed_configuration.get("Handler", "")
        if local_handler and local_handler != deployed_handler:
            differences.append(f"Handler mismatch: local='{local_handler}' vs deployed='{deployed_handler}'")
        
        # Compare timeout
        local_timeout = local_cfg.get("timeout") or local_cfg.get("Timeout")
        deployed_timeout = deployed_configuration.get("Timeout")
        if local_timeout is not None and local_timeout != deployed_timeout:
            differences.append(f"Timeout mismatch: local={local_timeout} vs deployed={deployed_timeout}")
        
        # Compare memory size
        local_memory = local_cfg.get("memorySize") or local_cfg.get("MemorySize")
        deployed_memory = deployed_configuration.get("MemorySize")
        if local_memory is not None and local_memory != deployed_memory:
            differences.append(f"MemorySize mismatch: local={local_memory} vs deployed={deployed_memory}")
        
        # Compare description
        local_desc = local_cfg.get("description") or local_cfg.get("Description", "")
        deployed_desc = deployed_configuration.get("Description", "")
        if local_desc and local_desc != deployed_desc:
            differences.append(f"Description mismatch")
        
        return differences

    def compare_environment_variables(self, local_config: Dict, deployed_config: Dict) -> tuple:
        """Compare environment variables between local and deployed."""
        missing_vars = []
        mismatched_vars = []
        
        local_get_func = local_config.get("get_function", {})
        deployed_configuration = deployed_config.get("Configuration", {})
        
        # Get local environment variables
        local_env = {}
        if local_get_func and "Configuration" in local_get_func:
            local_env = local_get_func["Configuration"].get("Environment", {}).get("Variables", {})
        
        # Get deployed environment variables
        deployed_env = deployed_configuration.get("Environment", {}).get("Variables", {})
        
        # Find missing and mismatched variables
        for var_name, var_value in local_env.items():
            if var_name not in deployed_env:
                missing_vars.append(var_name)
            elif deployed_env[var_name] != var_value:
                mismatched_vars.append(f"{var_name}: local='{var_value}' vs deployed='{deployed_env[var_name]}'")
        
        return missing_vars, mismatched_vars

    def check_vpc_config(self, local_config: Dict, deployed_config: Dict) -> List[str]:
        """Check VPC configuration differences."""
        differences = []
        
        local_func = local_config.get("function", {})
        local_get_func = local_config.get("get_function", {})
        deployed_configuration = deployed_config.get("Configuration", {})
        
        # Check if VPC is expected
        local_vpc_enabled = local_func.get("vpcEnabled", False)
        
        if local_get_func and "Configuration" in local_get_func:
            local_vpc_config = local_get_func["Configuration"].get("VpcConfig", {})
        else:
            local_vpc_config = {}
        
        deployed_vpc_config = deployed_configuration.get("VpcConfig", {})
        
        local_has_vpc = bool(local_vpc_config.get("SubnetIds") or local_vpc_config.get("SecurityGroupIds"))
        deployed_has_vpc = bool(deployed_vpc_config.get("SubnetIds") or deployed_vpc_config.get("SecurityGroupIds"))
        
        if local_vpc_enabled and not deployed_has_vpc:
            differences.append("VPC expected but not configured in deployed function")
        elif local_has_vpc and not deployed_has_vpc:
            differences.append("VPC configuration missing in deployed function")
        elif local_has_vpc and deployed_has_vpc:
            # Compare subnets
            local_subnets = set(local_vpc_config.get("SubnetIds", []))
            deployed_subnets = set(deployed_vpc_config.get("SubnetIds", []))
            if local_subnets != deployed_subnets:
                differences.append(f"VPC subnets mismatch")
            
            # Compare security groups
            local_sgs = set(local_vpc_config.get("SecurityGroupIds", []))
            deployed_sgs = set(deployed_vpc_config.get("SecurityGroupIds", []))
            if local_sgs != deployed_sgs:
                differences.append(f"VPC security groups mismatch")
        
        return differences

    def check_layers(self, local_config: Dict, deployed_config: Dict) -> List[str]:
        """Check Lambda layers configuration."""
        differences = []
        
        local_get_func = local_config.get("get_function", {})
        deployed_configuration = deployed_config.get("Configuration", {})
        
        if local_get_func and "Configuration" in local_get_func:
            local_layers = local_get_func["Configuration"].get("Layers", [])
        else:
            local_layers = []
        
        deployed_layers = deployed_configuration.get("Layers", [])
        
        # Compare layer ARNs (without version)
        local_layer_arns = set()
        for layer in local_layers:
            arn = layer.get("Arn", "")
            # Remove version suffix for comparison
            base_arn = ":".join(arn.split(":")[:-1]) if ":" in arn else arn
            local_layer_arns.add(base_arn)
        
        deployed_layer_arns = set()
        for layer in deployed_layers:
            arn = layer.get("Arn", "")
            base_arn = ":".join(arn.split(":")[:-1]) if ":" in arn else arn
            deployed_layer_arns.add(base_arn)
        
        missing_layers = local_layer_arns - deployed_layer_arns
        if missing_layers:
            differences.append(f"Missing layers: {missing_layers}")
        
        return differences

    def validate_lambda(self, lambda_dir: Path) -> LambdaValidation:
        """Validate a single Lambda function."""
        function_name = lambda_dir.name
        
        # Load local configuration
        local_config = self.load_local_lambda_config(lambda_dir)
        
        if not local_config["function"] and not local_config["get_function"]:
            return LambdaValidation(
                function_name=function_name,
                status="ERROR",
                differences=["Could not load local Lambda configuration"]
            )
        
        # Get function name from config
        if local_config["function"]:
            actual_function_name = local_config["function"].get("functionName", function_name)
        elif local_config["get_function"]:
            actual_function_name = local_config["get_function"].get("Configuration", {}).get("FunctionName", function_name)
        else:
            actual_function_name = function_name
        
        # Get deployed functions
        deployed_functions = self.list_deployed_functions()
        
        if actual_function_name not in deployed_functions:
            # Try finding by partial name match
            matching_functions = [f for f in deployed_functions.keys() 
                                if actual_function_name in f or function_name in f]
            
            if matching_functions:
                return LambdaValidation(
                    function_name=function_name,
                    status="NAME_CHANGED",
                    local_config=local_config,
                    differences=[f"Function '{actual_function_name}' not found. Similar functions: {matching_functions}"]
                )
            else:
                return LambdaValidation(
                    function_name=function_name,
                    status="MISSING",
                    local_config=local_config,
                    differences=[f"Lambda function '{actual_function_name}' not found in AWS"]
                )
        
        # Get deployed function details
        deployed_config = self.get_function_details(actual_function_name)
        
        if not deployed_config:
            return LambdaValidation(
                function_name=function_name,
                status="ERROR",
                local_config=local_config,
                differences=["Could not fetch deployed function details"]
            )
        
        validation = LambdaValidation(
            function_name=function_name,
            status="OK",
            local_config=local_config,
            deployed_config=deployed_config
        )
        
        # Compare configuration
        config_diffs = self.compare_configuration(local_config, deployed_config)
        validation.differences.extend(config_diffs)
        
        # Compare environment variables
        missing_env, mismatched_env = self.compare_environment_variables(local_config, deployed_config)
        validation.missing_env_vars = missing_env
        validation.env_var_mismatches = mismatched_env
        
        if missing_env:
            validation.differences.append(f"Missing environment variables: {missing_env}")
        if mismatched_env:
            validation.differences.append(f"Mismatched environment variables: {len(mismatched_env)}")
        
        # Check VPC configuration
        vpc_diffs = self.check_vpc_config(local_config, deployed_config)
        validation.differences.extend(vpc_diffs)
        
        # Check layers
        layer_diffs = self.check_layers(local_config, deployed_config)
        validation.differences.extend(layer_diffs)
        
        # Set status
        if validation.differences:
            validation.status = "CONFIG_DIFF"
        
        return validation

    def validate_all(self) -> List[LambdaValidation]:
        """Validate all Lambda functions."""
        if not self.lambdas_path.exists():
            print(f"[ERROR] Lambdas path not found: {self.lambdas_path}")
            return []
        
        lambda_dirs = [d for d in self.lambdas_path.iterdir() if d.is_dir()]
        
        print(f"\nFound {len(lambda_dirs)} Lambda functions to validate")
        print("="*60)
        
        # Pre-fetch deployed functions list
        print("\nFetching deployed Lambda functions...")
        deployed_functions = self.list_deployed_functions()
        print(f"Found {len(deployed_functions)} deployed Lambda functions")
        
        # Process Lambda functions in parallel
        print("\nValidating Lambda functions...")
        with ThreadPoolExecutor(max_workers=5) as executor:
            futures = {executor.submit(self.validate_lambda, lambda_dir): lambda_dir 
                      for lambda_dir in lambda_dirs}
            
            for future in as_completed(futures):
                try:
                    result = future.result()
                    self.validation_results.append(result)
                    
                    if result.status == "OK":
                        print(f"  ✓ {result.function_name} - OK")
                    elif result.status == "MISSING":
                        print(f"  ✗ {result.function_name} - MISSING")
                    elif result.status == "NAME_CHANGED":
                        print(f"  ⚠ {result.function_name} - NAME CHANGED")
                    else:
                        print(f"  ⚠ {result.function_name} - {len(result.differences)} differences")
                        
                except Exception as e:
                    lambda_dir = futures[future]
                    print(f"  ✗ {lambda_dir.name} - ERROR: {e}")
                    self.validation_results.append(LambdaValidation(
                        function_name=lambda_dir.name,
                        status="ERROR",
                        differences=[str(e)]
                    ))
        
        return self.validation_results

    def generate_report(self) -> Dict:
        """Generate a validation report."""
        report = {
            "generated_at": datetime.now().isoformat(),
            "summary": {
                "total_functions": len(self.validation_results),
                "ok": 0,
                "missing": 0,
                "name_changed": 0,
                "config_diff": 0,
                "errors": 0,
                "total_env_var_issues": 0
            },
            "functions": {
                "ok": [],
                "missing": [],
                "name_changed": [],
                "config_diff": [],
                "errors": []
            }
        }
        
        for validation in self.validation_results:
            func_info = {
                "name": validation.function_name,
                "status": validation.status,
                "differences": validation.differences,
                "missing_env_vars": validation.missing_env_vars,
                "env_var_mismatches": validation.env_var_mismatches
            }
            
            if validation.status == "OK":
                report["summary"]["ok"] += 1
                report["functions"]["ok"].append(func_info)
            elif validation.status == "MISSING":
                report["summary"]["missing"] += 1
                report["functions"]["missing"].append(func_info)
            elif validation.status == "NAME_CHANGED":
                report["summary"]["name_changed"] += 1
                report["functions"]["name_changed"].append(func_info)
            elif validation.status == "CONFIG_DIFF":
                report["summary"]["config_diff"] += 1
                report["functions"]["config_diff"].append(func_info)
            else:
                report["summary"]["errors"] += 1
                report["functions"]["errors"].append(func_info)
            
            report["summary"]["total_env_var_issues"] += len(validation.missing_env_vars) + len(validation.env_var_mismatches)
        
        return report

    def print_summary(self):
        """Print validation summary."""
        report = self.generate_report()
        
        print("\n" + "="*80)
        print("LAMBDA FUNCTIONS VALIDATION SUMMARY")
        print("="*80)
        print(f"\nGenerated: {report['generated_at']}")
        print(f"\nTotal Functions: {report['summary']['total_functions']}")
        print(f"  ✓ OK: {report['summary']['ok']}")
        print(f"  ✗ Missing: {report['summary']['missing']}")
        print(f"  ⚠ Name Changed: {report['summary']['name_changed']}")
        print(f"  ⚠ Config Differences: {report['summary']['config_diff']}")
        print(f"  ✗ Errors: {report['summary']['errors']}")
        print(f"\nTotal Environment Variable Issues: {report['summary']['total_env_var_issues']}")
        
        # Print details for problematic functions
        if report["functions"]["missing"]:
            print("\n--- MISSING FUNCTIONS ---")
            for func in report["functions"]["missing"]:
                print(f"  ✗ {func['name']}")
                for diff in func["differences"]:
                    print(f"      {diff}")
        
        if report["functions"]["name_changed"]:
            print("\n--- NAME CHANGED FUNCTIONS ---")
            for func in report["functions"]["name_changed"]:
                print(f"  ⚠ {func['name']}")
                for diff in func["differences"]:
                    print(f"      {diff}")
        
        if report["functions"]["config_diff"]:
            print("\n--- FUNCTIONS WITH CONFIG DIFFERENCES ---")
            for func in report["functions"]["config_diff"]:
                print(f"  ⚠ {func['name']}")
                for diff in func["differences"][:5]:  # Show first 5 differences
                    print(f"      • {diff}")
                if func["missing_env_vars"]:
                    print(f"      Missing env vars: {func['missing_env_vars']}")
                if func["env_var_mismatches"]:
                    print(f"      Mismatched env vars: {len(func['env_var_mismatches'])}")
        
        if report["functions"]["errors"]:
            print("\n--- FUNCTIONS WITH ERRORS ---")
            for func in report["functions"]["errors"]:
                print(f"  ✗ {func['name']}")
                for diff in func["differences"]:
                    print(f"      {diff}")
        
        return report


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Validate AWS Lambda functions against local definitions",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Validate with custom region
  python validate_lambdas.py --region us-west-2
  
  # Validate with custom resources path
  python validate_lambdas.py --resources-path /path/to/resources
        """
    )
    parser.add_argument(
        "--region",
        type=str,
        default="us-east-1",
        help="AWS region (default: us-east-1)"
    )
    parser.add_argument(
        "--aws-profile",
        type=str,
        help="AWS profile to use for CLI commands"
    )
    parser.add_argument(
        "--account-id",
        type=str,
        help="AWS account ID (for validation/display purposes)"
    )
    parser.add_argument(
        "--resources-path",
        type=str,
        help="Path to resources directory (default: ../resources)"
    )
    
    args = parser.parse_args()
    
    # Get resources path
    script_dir = Path(__file__).parent
    if args.resources_path:
        resources_path = Path(args.resources_path)
    else:
        resources_path = script_dir.parent / "resources"
    
    if not resources_path.exists():
        print(f"[ERROR] Resources path not found: {resources_path}")
        sys.exit(1)
    
    print("="*80)
    print("AWS LAMBDA FUNCTIONS VALIDATION")
    print("="*80)
    print(f"\nResources Path: {resources_path}")
    print(f"Region: {args.region}")
    if args.aws_profile:
        print(f"AWS Profile: {args.aws_profile}")
    if args.account_id:
        print(f"Account ID: {args.account_id}")
    
    validator = LambdaValidator(
        str(resources_path),
        region=args.region,
        aws_profile=args.aws_profile,
        account_id=args.account_id
    )
    validator.validate_all()
    report = validator.print_summary()
    
    # Save report to file
    report_path = script_dir / "lambdas_validation_report.json"
    with open(report_path, 'w') as f:
        json.dump(report, f, indent=2, default=str)
    print(f"\n\nDetailed report saved to: {report_path}")


if __name__ == "__main__":
    main()

