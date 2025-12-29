"""
Flow dependency analysis and ordering for Connect contact flows.

This module analyzes flow JSON files to determine which flows reference other flows,
and provides a topologically sorted order for deployment to ensure dependencies are met.
"""
from __future__ import annotations

import json
import os
import re
from typing import Any, Dict, List, Set, Tuple
from collections import defaultdict


# Static dependency map based on analysis of flow JSONs
# Format: { "flow_name": ["dependent_flow_1", "dependent_flow_2", ...] }
FLOW_DEPENDENCIES: Dict[str, List[str]] = {
    # OCIO (ocio-aws) flows
    "OCIO-SD-Main-Flow": [
        "OCIO-SD-Customer-Queue-Flow",
        "OCIO-SD-SelfService-StatusCheck-Flow",
        "OCIO-SD-Survey-Flow",
        "OCIO-SD-Agent-Whisper-Flow",
        "OCIO-SD-TicketDetails-Popup-Flow",
    ],
    "OCIO-SD-SelfService-StatusCheck-Flow": [
        "OCIO-SD-Customer-Queue-Flow",
    ],
    
    # OFOS (ofos-aws) flows
    "OFOS-DIFS-Main-Flow": [
        "OFOS-DIFS-Survey-Flow",
        "OFOS-DIFS-Agent-Whisper-Flow",
        "OFOS-DIFS-Customer-Queue-Flow",
    ],
    
    # OFT (oft-aws) flows
    "OFT-CCU-Main-Flow": [
        "OFT-CCU-Survey-Flow",
        "OFT-CCU-Agent-Whisper-Flow",
        "OFT-CCU-ReferenceNumber-Popup-Flow",
        "OFT-CCU-Dispostion-Popup-Flow",
        "OFT-CCU-Customer-Queue-Flow",
    ],
    "OFT-UProperty-Main-Flow": [
        "OFT-UProperty-Survey-Flow",
        "OFT-UProperty-Agent-Whisper-Flow",
        "OFT-UProperty-Customer-Queue-Flow",
        "OFT-UProperty-Letter-ID-Popup-Flow",
    ],
}


def get_flow_priority(flow_name: str) -> int:
    """
    Get the deployment priority for a flow.
    Lower numbers deploy first.
    
    Priority levels:
    0 - Agent whisper flows (no dependencies)
    1 - Survey flows (no dependencies)
    2 - Popup flows (no dependencies)
    3 - Outbound flows (no dependencies)
    4 - Customer queue flows (may depend on whisper)
    5 - Status check flows (depend on customer queue)
    6 - Main flows (depend on everything)
    """
    flow_lower = flow_name.lower()
    
    if "whisper" in flow_lower:
        return 0
    if "survey" in flow_lower:
        return 1
    if "popup" in flow_lower:
        return 2
    if "outbound" in flow_lower:
        return 3
    if "customer" in flow_lower and "queue" in flow_lower:
        return 4
    if "status" in flow_lower and "check" in flow_lower:
        return 5
    if "main" in flow_lower:
        return 6
    
    # Default priority for unknown flows
    return 3


def sort_flows_by_priority(flow_names: List[str]) -> List[str]:
    """
    Sort flows by deployment priority (lower priority numbers first).
    """
    return sorted(flow_names, key=get_flow_priority)


def get_flow_dependencies(flow_name: str) -> List[str]:
    """
    Get the list of flows that the given flow depends on.
    """
    return FLOW_DEPENDENCIES.get(flow_name, [])


def discover_flow_dependencies_from_json(flow_path: str) -> Set[str]:
    """
    Analyze a flow JSON file to discover which other flows it references.
    
    Returns a set of flow names that this flow depends on.
    """
    dependencies = set()
    
    try:
        with open(flow_path, "r", encoding="utf-8") as f:
            flow_data = json.load(f)
    except Exception:
        return dependencies
    
    content = flow_data.get("content", flow_data)
    
    def walk(obj: Any) -> None:
        if isinstance(obj, dict):
            # Check for Ref to ConnectFlowId
            if obj.get("Ref") == "ConnectFlowId" and "name" in obj:
                dependencies.add(obj["name"])
            
            # Check for hardcoded contact-flow ARNs
            for key, value in obj.items():
                if isinstance(value, str) and "contact-flow/" in value:
                    # Try to find the flow name from the context
                    pass  # This would require matching against known flow ARNs
                
                walk(value)
        
        elif isinstance(obj, list):
            for item in obj:
                walk(item)
    
    walk(content)
    return dependencies


def build_dependency_graph(flow_paths: Dict[str, str]) -> Dict[str, Set[str]]:
    """
    Build a dependency graph from a dict of {flow_name: flow_path}.
    
    Returns a dict where each key is a flow name and the value is a set of
    flow names that flow depends on.
    """
    graph: Dict[str, Set[str]] = defaultdict(set)
    
    for flow_name, flow_path in flow_paths.items():
        # Add from static dependencies
        static_deps = FLOW_DEPENDENCIES.get(flow_name, [])
        graph[flow_name].update(static_deps)
        
        # Add from dynamic analysis if file exists
        if flow_path and os.path.exists(flow_path):
            dynamic_deps = discover_flow_dependencies_from_json(flow_path)
            graph[flow_name].update(dynamic_deps)
    
    return dict(graph)


def topological_sort_flows(flow_names: List[str], dependencies: Dict[str, Set[str]]) -> List[str]:
    """
    Perform a topological sort on flows to determine deployment order.
    
    Flows with no dependencies are deployed first, then flows that depend on them, etc.
    """
    # Build in-degree map (how many dependencies each flow has)
    in_degree: Dict[str, int] = {flow: 0 for flow in flow_names}
    
    # Only count dependencies on flows we're actually deploying
    flow_set = set(flow_names)
    for flow in flow_names:
        deps = dependencies.get(flow, set())
        for dep in deps:
            if dep in flow_set:
                in_degree[flow] += 1
    
    # Start with flows that have no dependencies
    queue = [flow for flow in flow_names if in_degree[flow] == 0]
    
    # Sort queue by priority for consistent ordering
    queue = sort_flows_by_priority(queue)
    
    result = []
    while queue:
        # Take the flow with lowest priority from the queue
        current = queue.pop(0)
        result.append(current)
        
        # Reduce in-degree for flows that depend on this one
        for flow in flow_names:
            deps = dependencies.get(flow, set())
            if current in deps:
                in_degree[flow] -= 1
                if in_degree[flow] == 0:
                    # Insert in priority order
                    inserted = False
                    for i, q_flow in enumerate(queue):
                        if get_flow_priority(flow) < get_flow_priority(q_flow):
                            queue.insert(i, flow)
                            inserted = True
                            break
                    if not inserted:
                        queue.append(flow)
    
    # Check for cycles (remaining flows have dependencies that weren't resolved)
    remaining = [flow for flow in flow_names if flow not in result]
    if remaining:
        print(f"[FlowDependencies] Warning: Circular dependencies detected in: {remaining}")
        # Add remaining flows sorted by priority
        result.extend(sort_flows_by_priority(remaining))
    
    return result


def get_deployment_order(flow_names: List[str]) -> List[str]:
    """
    Get the optimal deployment order for a list of flow names.
    
    Flows are ordered so that dependencies are deployed before the flows that need them.
    """
    dependencies = {}
    for flow_name in flow_names:
        deps = FLOW_DEPENDENCIES.get(flow_name, [])
        # Only include dependencies that are in our flow list
        dependencies[flow_name] = set(d for d in deps if d in flow_names)
    
    return topological_sort_flows(flow_names, dependencies)

