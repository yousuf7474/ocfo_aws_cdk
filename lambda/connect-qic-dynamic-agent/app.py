def lambda_handler(event, context):
    # Echo back basic prompt keys for demonstration
    alias = event.get("ALIAS", "default")
    flow_name = event.get("ContactFlowName", "unknown")
    return {
        "promptGreetingEnglish": f"Welcome to {flow_name} (alias {alias}).",
        "promptGreetingSpanish": f"Bienvenido a {flow_name} (alias {alias}).",
    }


