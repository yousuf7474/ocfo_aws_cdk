# DC OCFO Amazon Connect CDK

A production-ready AWS CDK (Python 3.11+) application that deploys a complete Amazon Connect contact center infrastructure following infrastructure-as-code principles. The solution organizes resources into modular stacks with clear separation of concerns, dynamically injects resource references into contact flow JSONs at deployment time, and eliminates hard-coded ARNs to enable environment-specific configurations.

## Table of Contents

- [Overview](#overview)
- [Architecture](#architecture)
- [CDK Code Architecture & Best Practices](#cdk-code-architecture--best-practices)
- [Documentation](#documentation)
- [Repository Structure](#repository-structure)
- [Infrastructure Stacks](#infrastructure-stacks)
- [Getting Started](#getting-started)
- [Configuration](#configuration)
- [Deployment](#deployment)
- [Updating Resources](#updating-resources)
- [Best Practices](#best-practices)

## Overview

This repository provides a comprehensive, production-ready solution for deploying Amazon Connect contact centers using AWS CDK. The infrastructure supports multiple domains (OFT, OFOS, OCIO, OTR) and environments (dev, staging, prod) with automated CI/CD pipelines, secure resource management, and dynamic configuration through CDK tokens and stack dependencies.

### Key Features

- **Multi-Domain Support**: Deploys four Connect instances (OTR, OFOS, OFT, OCIO) with domain-specific configurations
- **Multi-Environment Support**: Supports dev, staging, and production environments with environment-specific resource isolation
- **Automated CI/CD**: CodePipeline-based deployment with automated rollback capabilities
- **Infrastructure as Code**: All resources defined in CDK with version control and code review
- **Dynamic Configuration**: CDK tokens and stack dependencies eliminate hard-coded ARNs and enable environment-agnostic deployments
- **Resource Discovery**: Automatic discovery of resources from exported files
- **Security**: Customer-managed KMS encryption, least-privilege IAM roles, VPC support
- **Comprehensive Documentation**: Detailed guides for export processes and CDK updates

## Architecture

### Deployment Architecture

The solution uses a two-stage deployment model:

1. **Pipeline Stack Deployment**: Manually deploy the pipeline stack, which creates the CI/CD infrastructure
2. **Application Stack Deployment**: The pipeline automatically deploys all application stacks whenever code is pushed to the configured branch

This approach separates infrastructure (pipeline) from application code, allowing independent updates while maintaining a fully automated deployment process.

### Infrastructure Overview

The infrastructure is deployed through a CI/CD pipeline using AWS CodePipeline, which orchestrates the synthesis and deployment of multiple interdependent stacks. Resources are encrypted at rest using customer-managed KMS keys, and cross-stack dependencies are managed through CDK tokens and explicit stack dependencies, ensuring secure and maintainable infrastructure.

### Multi-Instance Architecture

The CDK application (`infra/app.py`) deploys four Connect instances:

- **`otr-aws-{ENVIRONMENT}`**: OTR (Office of Technology Resources) - Shared resources
- **`ofos-aws-{ENVIRONMENT}`**: OFOS (Office of Finance and Operations Support) - DIFS workload
- **`oft-aws-{ENVIRONMENT}`**: OFT (Office of Finance and Treasury) - CCU and Unclaimed Property
- **`ocio-aws-{ENVIRONMENT}`**: OCIO (Office of the Chief Information Officer) - Service Desk

Where `{ENVIRONMENT}` is set via the `ENVIRONMENT` environment variable (e.g., `dev`, `staging`, `prod`).

Each instance:
- Has its own KMS keys (configured via instance-specific environment variables)
- Uses a project profile to control what resources are deployed
- Maps to a domain configuration for flows, modules, and Lex bots
- Maintains isolated resource namespaces through consistent naming conventions

### Stack Dependency Architecture

The infrastructure uses a hierarchical stack dependency model:

```
PipelineStack
    ↓
DeployStage (orchestrates all stacks)
    ↓
InstanceParamsStack (ensures Connect instance parameters exist)
    ↓
DynamoDBStack (no dependencies)
    ↓
LambdaStack (depends on DynamoDBStack, InstanceParamsStack)
HoursStack (depends on InstanceParamsStack)
    ↓
LexBotsStack (depends on LambdaStack, InstanceParamsStack)
    ↓
ExternalRefsStack (depends on LambdaStack, HoursStack, LexBotsStack)
QueuesStack (depends on HoursStack, InstanceParamsStack)
    ↓
RoutingProfilesStack (depends on QueuesStack, InstanceParamsStack)
InQueueFlowStack (depends on InstanceParamsStack)
    ↓
ModulesStack (depends on ExternalRefsStack, LambdaStack, QueuesStack)
    ↓
ContactFlowsStack (depends on ALL above stacks - deploys LAST)
```

**Deployment Order** (as defined in `deploy_stage.py`):
1. Instance Parameters (ensures Connect instance ID/ARN exist)
2. DynamoDB (no dependencies)
3. Lambda (depends on DynamoDB, InstanceParams)
4. Hours of Operation (depends on InstanceParams)
5. Lex Bots (depends on Lambda, InstanceParams)
6. External References (depends on Lambda, Hours, LexBots)
7. Queues (depends on Hours, InstanceParams)
8. Routing Profiles (depends on Queues, InstanceParams)
9. InQueue Flow (depends on InstanceParams)
10. Modules (depends on ExternalRefs, Lambda, Queues)
11. **Contact Flows** - **Deploys LAST** (depends on ALL infrastructure stacks: Hours, Queues, Modules, InQueue, Lambda, ExternalRefs). Additionally handles intra-flow dependencies automatically: flows that reference other flows are deployed in topological order using dependency analysis, ensuring referenced flows are created before flows that depend on them.

## CDK Code Architecture & Best Practices

### Code Organization Principles

The CDK codebase follows several key architectural principles:

#### 1. **Modular Stack Design**

Each stack is self-contained and responsible for a specific domain:
- **Single Responsibility**: Each stack manages one type of resource (e.g., `LambdaStack` only manages Lambda functions)
- **Clear Boundaries**: Stacks communicate through well-defined interfaces (ARN tokens, stack dependencies)
- **Dependency Injection**: Stacks receive dependencies via constructor parameters, not direct imports

**Example Pattern:**
```python
class LambdaStack(Stack):
    def __init__(
        self,
        scope: Construct,
        id: str,
        *,
        dynamodb_table_arn: str,  # Dependency injected
        connect_instance_arn: str,  # Dependency injected
        **kwargs
    ):
        super().__init__(scope, id, **kwargs)
        # Stack implementation
```

#### 2. **Configuration-Driven Deployment**

Configuration is separated from code using declarative configuration files:

- **`config/project_profiles.py`**: Defines deployment profiles with feature flags
  - Uses immutable dataclasses (`@dataclass(frozen=True)`)
  - Whitelists control which resources are deployed per project
  - Feature flags enable/disable flow families

- **`config/domain_resources.py`**: Maps domains to their resources
  - Centralized mapping of domains to flow templates, modules, and Lex bots
  - Enables domain-specific resource discovery

- **`config/lex_specs.py`**: Central catalog of Lex bot specifications
  - Single source of truth for bot configurations
  - Supports multiple aliases and attribute key mappings

**Best Practice**: Configuration changes don't require code changes, enabling rapid deployment adjustments.

#### 3. **Resource Discovery Pattern**

Resources are automatically discovered from exported files rather than hard-coded:

```python
# Pattern: Discover resources from filesystem
discovered_lambdas = discover_lambdas()  # Scans resources/lambdas/
discovered_lexbots = discover_lexbots()  # Scans resources/lexbots/

# Pattern: Discover from Connect exports
flows_dir = f"resources/connect/instances/{instance}/flows"
discovered_flows = load_flows_from_directory(flows_dir)
```

**Benefits**:
- New resources are automatically included without code changes
- Reduces maintenance overhead
- Supports multi-environment deployments

#### 4. **Cross-Stack Communication**

Stacks communicate through multiple mechanisms:

**A. CDK Tokens (Primary Method)**
```python
# Stack A exports ARN token
self.lambda_arn = lambda_function.function_arn

# Stack B receives ARN token
lambda_stack = LambdaStack(...)
flows_stack = FlowsStack(
    ...,
    lambda_arns_by_name=lambda_stack.lambda_arns_by_name  # Token passed directly
)
```

**B. Stack Dependencies**
```python
# Explicit dependency declaration
flows_stack.add_dependency(lambda_stack)  # Ensures LambdaStack deploys first
```

**Best Practice**: Use CDK tokens for compile-time references and explicit dependencies for deployment ordering.

#### 5. **Type Safety & Error Prevention**

The codebase uses Python type hints extensively:

```python
from typing import Dict, List, Optional
from aws_cdk import Stack, Construct

def create_lambda(
    self,
    function_name: str,
    handler: str,
    timeout: int = 30,
    memory_size: int = 128,
) -> _lambda.Function:
    # Type hints prevent errors and improve IDE support
    ...
```

**Benefits**:
- Catches errors at development time
- Improves IDE autocomplete and documentation
- Makes code self-documenting

#### 6. **Error Handling & Validation**

Input validation and error handling are implemented at key boundaries:

```python
def require_env(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise ValueError(f"Required environment variable '{name}' is not set.")
    return value

# Usage
account_id = require_env("AWS_ACCOUNT_ID")  # Fails fast with clear error
```

**Best Practice**: Validate inputs early and fail fast with descriptive error messages.

#### 7. **Separation of Concerns**

The codebase separates different concerns into distinct modules:

- **`stacks/`**: CDK stack definitions (infrastructure)
- **`config/`**: Configuration and feature flags (business logic)
- **`flows/`**: Flow processing pipeline (transformation logic)
- **`utils/`**: Utility functions (shared logic)

**Best Practice**: Each module has a single, well-defined responsibility.

#### 8. **Composable Transformation Pipeline**

The flow processing pipeline uses a composable, extensible design:

```python
# Pattern: Composable transformations
pipeline = FlowPipeline()
pipeline.add_transform(ArnReplacer(mappings))
pipeline.add_transform(AttributeRewriter(params))
pipeline.add_transform(ActionNormalizer())
pipeline.add_transform(MetadataCleaner())

# Process flow
processed_flow = pipeline.process(flow_template)
```

**Benefits**:
- Easy to add new transformations
- Testable in isolation
- Clear processing order

#### 9. **Immutability & Functional Patterns**

Configuration uses immutable dataclasses:

```python
@dataclass(frozen=True)
class ProjectProfile:
    project_name: str
    flow_features: FlowFeatureSet
    lambda_whitelist: FrozenSet[str]  # Immutable set
    
# Prevents accidental modification
profile.lambda_whitelist.add("new-lambda")  # Raises AttributeError
```

**Best Practice**: Use immutable data structures for configuration to prevent accidental modifications.

#### 10. **Environment-Agnostic Design**

The codebase avoids hard-coding environment-specific values:

```python
# Good: Environment-agnostic
parameter_name = f"/connect/{project}/{environment}/lambda/{name}/arn"

# Bad: Environment-specific
parameter_name = f"/connect/dc-ocfo/{ENVIRONMENT}/lambda/my-function/arn"  # Hard-coded environment value
```

**Best Practice**: All environment-specific values come from configuration or environment variables.

### CDK Best Practices Implemented

1. **Stack Naming**: Consistent naming convention `{project}-{environment}-connect-resources-{type}`
2. **Resource Naming**: Logical IDs use safe naming functions to ensure CloudFormation compatibility
3. **Tagging**: Resources are tagged with project and environment for cost tracking
4. **Deletion Policies**: Critical resources use `RETAIN` policy to prevent accidental deletion
5. **Outputs**: Stacks export ARNs and identifiers via CDK tokens and CloudFormation outputs
6. **Construct Reuse**: Common patterns extracted into reusable functions
7. **Documentation**: All stacks include comprehensive docstrings
8. **Testing**: Code structure supports unit testing (stacks can be instantiated in tests)

### Code Quality Standards

- **Type Hints**: All functions include type hints
- **Docstrings**: All classes and public methods have docstrings
- **Error Messages**: Descriptive error messages for all failure cases
- **Code Organization**: Logical grouping of related functionality
- **Naming Conventions**: Consistent naming across the codebase
- **Import Organization**: Standard library → third-party → local imports

## Documentation

Comprehensive documentation is available in the [`docs/`](docs/) directory:

### Core Documentation

- **[Export Process Documentation](docs/EXPORT_PROCESS_DOCUMENTATION.md)** - Complete guide to exporting resources from AWS accounts and organizing them for CDK deployment
- **[CDK Update Guides Index](docs/CDK_UPDATE_GUIDES_INDEX.md)** - Quick reference for updating CDK code when resources change

### Resource-Specific Update Guides

- **[Lex Bot Update Guide](docs/CDK_UPDATE_GUIDE_LEX_BOTS.md)** - Step-by-step guide for updating Lex bots and their dependencies
- **[Lambda Update Guide](docs/CDK_UPDATE_GUIDE_LAMBDAS.md)** - Step-by-step guide for updating Lambda functions and their dependencies
- **[DynamoDB Update Guide](docs/CDK_UPDATE_GUIDE_DYNAMODB.md)** - Step-by-step guide for updating DynamoDB tables and schemas
- **[Flows, Modules, Queues Update Guide](docs/CDK_UPDATE_GUIDE_FLOWS_MODULES_QUEUES.md)** - Comprehensive guide for updating Connect resources and maintaining dependencies

### Cursor AI Prompts

- **[Cursor Prompts](docs/cursor_prompts/)** - AI prompts for automating CDK code updates when new exports are available
  - See [`docs/cursor_prompts/README.md`](docs/cursor_prompts/README.md) for usage instructions

### Infrastructure Documentation

- **[Infra README](infra/README.md)** - Detailed CDK infrastructure documentation
- **[Resources README](resources/README.md)** - Resource directory structure and file formats

### Validation & Testing

- **[Validation Scripts Documentation](docs/VALIDATION_SCRIPTS_DOCUMENTATION.md)** - Post-deployment validation scripts for verifying CDK deployments match exported resources

## Repository Structure
- `infra/`: CDK application and stack definitions
  - `app.py`: Main CDK application entry point that instantiates PipelineStack for multiple Connect instances
  - `stacks/`: Individual stack modules (InstanceParams, Hours, Queues, Modules, Lambda, DynamoDB, Lex Bots, External Refs, InQueue Flow, Routing Profiles, Contact Flows, Pipeline, Deploy Stage)
    - See [`infra/stacks/README.md`](infra/stacks/README.md) for detailed stack documentation
  - `config/`: Configuration files for project profiles, domain resources, and Lex bot specifications
    - `project_profiles.py`: Defines deployment profiles with feature flags per project
    - `domain_resources.py`: Maps domains to flow/module templates and Lex bots
    - `lex_specs.py`: Central catalog of Lex bot and alias metadata
  - `flows/`: Flow processing pipeline utilities (ARN replacement, attribute rewriting, action normalization, token registry)
    - Composable transformation pipeline for processing Connect flow templates
    - See [`infra/flows/README.md`](infra/flows/README.md) for detailed flow processing documentation
  - `utils/`: Utility functions for resource discovery and flow inventory
    - `resource_discovery.py`: Discovers Lambda functions and Lex bots from exports
    - `flow_inventory.py`: Discovers Lambda functions referenced in flows
  - See [`infra/README.md`](infra/README.md) for comprehensive infrastructure documentation
- `export_scripts/`: Scripts for exporting AWS resources from source accounts
  - `main.py`: Orchestrates the complete export pipeline
  - Individual export scripts for Connect resources, Lex bots, Lambdas, DynamoDB, Bedrock KBs, etc.
  - See [`docs/EXPORT_PROCESS_DOCUMENTATION.md`](docs/EXPORT_PROCESS_DOCUMENTATION.md) for complete export process details
  - See [`docs/CDK_UPDATE_GUIDES_INDEX.md`](docs/CDK_UPDATE_GUIDES_INDEX.md) for update guides after exporting
- `resources/`: Exported AWS resources organized by type (flows, modules, queues, Lex bots, Lambdas, etc.)
  - Resources are exported from source accounts and organized for CDK deployment
  - See [`resources/README.md`](resources/README.md) for resource directory structure
  - See [`docs/EXPORT_PROCESS_DOCUMENTATION.md`](docs/EXPORT_PROCESS_DOCUMENTATION.md) for how to move exports to this folder
- `connect_flows/`: Source JSON contact flow definitions (CCU Main Flow, OFT Unclaimed Property Flow, Service Desk flows, modules)
- `lambda/`: Lambda function source code (FAQ retrieval, AD integration, VIP check, Zendesk integration, QIC dynamic agent, prompts, service-linked role manager)
- `lex_bots/`: Lex V2 bot export definitions (discovered automatically during deployment)
- `helper_scripts/`: PowerShell and Python utility scripts for deployment and cleanup
  - `run-cdk-deploy.ps1`: Main CDK deployment script that sets up environment variables and deploys all stacks
  - `delete_cloudformation_stacks.py`: Deletes CloudFormation stacks in proper dependency order
  - `delete_routing_profiles.py`: Deletes routing profiles from Connect instances
  - `delete_s3_buckets.py`: Deletes S3 buckets and their contents
  - `remove_cdk_resources.py`: Removes CDK-deployed modules and flows from Connect instances
  - `remove_connect_resources.py`: Removes hours of operations, queues, and prompts from Connect instances
  - `fix-cdk-permissions.ps1`: Fixes common CDK/jsii permission issues on Windows
  - See [`helper_scripts/README.md`](helper_scripts/README.md) for complete script documentation
- `docs/`: Comprehensive documentation
  - Export process and CDK update guides
  - Validation scripts documentation
  - Cursor AI prompts for automated updates
  - See [`docs/CDK_UPDATE_GUIDES_INDEX.md`](docs/CDK_UPDATE_GUIDES_INDEX.md) for documentation index
- `cleanup/`: Post-deployment validation scripts
  - `validate_connect_resources.py`: Validates Connect resources (flows, modules, queues, etc.)
  - `validate_lambdas.py`: Validates Lambda functions
  - `validate_lexbots.py`: Validates Lex V2 bots
  - See [`docs/VALIDATION_SCRIPTS_DOCUMENTATION.md`](docs/VALIDATION_SCRIPTS_DOCUMENTATION.md) for complete validation guide

### Infrastructure Stacks

#### InstanceParamsStack
Ensures Connect instance parameters exist in SSM Parameter Store:
- **Connect Instance Parameters**: Creates/updates SSM parameters for Connect instance ID and ARN
- **Required Before Deployment**: Connect instances must exist before deploying other stacks
- Instance ID and ARN are retrieved from SSM parameters or environment variables

#### DynamoDbStack
Provides data persistence layer:
- **FAQ Content Table**: DynamoDB table with customer-managed KMS encryption, point-in-time recovery enabled, and pay-per-request billing
- Table name and ARN accessible via CDK tokens for Lambda function configuration
- See [`docs/CDK_UPDATE_GUIDE_DYNAMODB.md`](docs/CDK_UPDATE_GUIDE_DYNAMODB.md) for updating DynamoDB tables and schemas

#### LambdaStack
Deploys serverless compute functions with VPC integration:
- **FAQ Content Retrieval** (`faq_content_retrieval`): Retrieves FAQ content from DynamoDB and S3. Used by CCU Main Flow before invoking Lex FAQ bot. Synchronous invocation pattern.
- **AD Integration API** (`ad_integration_api`): Integrates with Oomnitza/Active Directory for user authentication, account status checks, password resets, and account unlocking. Used by Service Desk Self-Service and User Authentication flows. Supports operations: `checkStatus`, `unlockAccount`, `resetPassword`, `lookupPhone`, `sendVerificationCode`, `verifyCode`. Sends SMS via SNS for password resets and verification codes.
- **VIP Check Lambda** (`vip-check-lambda`): Validates VIP status for call routing by checking caller phone number against DynamoDB. Used by Service Desk Main Flow for routing decisions. Synchronous invocation pattern.
- **Zendesk Ticket Status Check** (`zendesk-ticket-status-check-lambda`): Queries Zendesk API for ticket status. Used by Service Desk Status Check Flow for self-service ticket inquiries. Synchronous invocation with ticket ID parameter.
- **Connect QIC Dynamic Agent** (`connect-qic-dynamic-agent`): Classifies customer intent for routing (Query Intent Classification). Used by Service Desk Main Flow, DIFS Flow, and CCU Main Flow for dynamic intent classification. Synchronous invocation pattern.
- **OCFO Prompts Lambda** (`ocfo-prompts-lambda`): Retrieves dynamic greeting prompts based on ALIAS and ContactFlowName attributes. Used by GreetingModule to provide context-aware greetings. Returns `promptGreetingEnglish` and `promptGreetingSpanish` attributes.
- **Service Linked Role Manager** (`service_linked_role_manager`): Custom resource Lambda for managing AWS service-linked roles (used by PipelineStack for CodeBuild and Lex V2 SLRs).
- All functions include:
  - Environment variable encryption using KMS (when enabled)
  - CloudWatch Logs with 1-year retention policies
  - IAM roles with least-privilege permissions
  - VPC deployment support for private network access (optional, configurable via `VPC_ID` environment variable)
  - Connect invocation permissions scoped to the instance
  - Python 3.11 runtime
  - Configurable timeout values (15-30 seconds depending on function)
- **Dependencies**: Depends on DynamoDbStack and InstanceParamsStack
- See [`docs/CDK_UPDATE_GUIDE_LAMBDAS.md`](docs/CDK_UPDATE_GUIDE_LAMBDAS.md) for updating Lambda functions, their dependencies, and configuration

#### HoursStack
Defines business hours of operation for different departments:
- **CCU Hours**: Central Collection Unit operating hours (Monday-Friday, 8:15 AM - 4:30 PM ET, America/New_York timezone)
- **CCU Callback Hours**: CCU callback scheduling hours (Monday-Friday, 8:15 AM - 4:30 PM ET) - mirrors CCU business hours
- **OFT Hours**: Office of Finance and Treasury hours (Monday-Friday, 8:00 AM - 4:30 PM ET, America/New_York timezone)
- **OFT Callback Hours**: OFT callback scheduling hours (Monday-Friday, 8:00 AM - 4:30 PM ET) - used by OFT Customer Queue flow
- **OCIO Hours**: Office of the Chief Information Officer Service Desk hours (Monday-Friday, 8:00 AM - 5:00 PM ET, America/New_York timezone)
- **OCIO Callback Hours**: Service Desk callback scheduling hours (Monday-Friday, 8:00 AM - 5:00 PM ET) - used by Service Desk Customer Queue flow
- Each hours configuration is accessible via CDK tokens for flexible flow referencing
- See [`docs/CDK_UPDATE_GUIDE_FLOWS_MODULES_QUEUES.md`](docs/CDK_UPDATE_GUIDE_FLOWS_MODULES_QUEUES.md) for updating hours of operation

#### QueuesStack
Creates contact queues and routing profiles based on business requirements:
- **OFT Queues** (using OFT hours):
  - Search Queue (`OCFO_UP_SearchQueue`)
  - Claims Property Queue (`OCFO_UP_ClaimsPropertyQueue`)
  - Holder Report Queue (`OCFO_UP_HolderReportQueue`)
  - Audit Letter Queue (`OCFO_UP_AuditLetterQueue`)
  - Other Letters Queue (`OCFO_UP_OtherLettersQueue`)
  - OFT Unclaimed Property Callback Queue (`OFT_UnclaimedProperty_CallbackQueue`) - uses OFT callback hours
- **CCU Queues** (using CCU hours):
  - Car Boot Queue (`CarBootQueue`)
  - DMV Queue (`DMVQueue`)
  - Harris Queue (`HarrisQueue`)
  - Other Queue (`OtherQueue`)
- **Service Desk Queues** (using OCIO hours):
  - Application Request Queue (`OCFO_SD_ApplicationRequest`)
  - Equipment Request Queue (`OCFO_SD_EquipmentRequest`)
  - Other Requests Queue (`OCFO_SD_OtherRequests`)
  - VIP Queue (`OCFO_SD_VIPQueue`)
  - VPN Query Queue (`OCFO_SD_VPNQuery`)
  - Status Check Queue (`OCFO_SD_StatusCheck`)
  - Default Queue (`OCFO_SD_DefaultQueue`)
- **DIFS Queues** (using CCU hours):
  - DIFS General Queue (`OCFO_DIFS_GeneralQueue`)
  - DIFS Callback Queue (`OCFO_DIFS_CallbackQueue`)
- **Basic Queue** (using OCIO hours): Used by User Authentication module (`BasicQueue`)
- **Default Routing Profile**: Configures media concurrency (1 voice channel) and default outbound queue (Search Queue). Deletion policy: RETAIN (must be manually deleted before queues)
- All queue ARNs are accessible via CDK tokens for dynamic flow composition. Queue names support aliases (e.g., `ServiceDeskDefaultQueue` → `Service Desk Default Queue`)
- See [`docs/CDK_UPDATE_GUIDE_FLOWS_MODULES_QUEUES.md`](docs/CDK_UPDATE_GUIDE_FLOWS_MODULES_QUEUES.md) for updating queues, routing profiles, and hours of operation with proper dependency management

#### ModulesStack
Deploys reusable contact flow modules with dynamic parameter injection:
- **BroadcastModule**: Announcement module for system-wide messages. Injects Lambda ARNs, queue parameters, and Lex attribute parameters via CDK tokens.
- **Emergency/Weather Module**: Emergency and weather-related announcements. Injects Lambda ARNs and queue parameters.
- **Extra Modules**: Automatically discovers and deploys additional modules from `connect_flows/modules/` directory (excluding BroadcastModule and Emergency-Weather Module). Examples:
  - SMS Module (`SMS-Module`) - published as `/module/sms` and `/module/sms/id`
  - Reference Number Module (`OFT-CCU-ReferenceNumberModule`)
  - Letter ID Module (`OFT-Unclaimed-Property-GetLetterID-Module`)
- **Module Processing Pipeline**:
  - Injects Lambda function ARNs from `lambda_params_by_name` mapping
  - Replaces hard-coded queue ARNs with CDK token references using `queue_params` mapping
  - Injects Lex bot alias ARNs into Attributes maps using `lex_attribute_params`
  - Strips editor metadata (audio arrays) not accepted by Connect API
  - Normalizes action transitions (ensures timeout error branches for `GetParticipantInput` actions)
  - Deduplicates error transitions by ErrorType
- Module ARNs and IDs are accessible via CDK tokens for reference by main contact flows.
- **Dependencies**: Depends on ExternalRefsStack, LambdaStack, and QueuesStack
- See [`docs/CDK_UPDATE_GUIDE_FLOWS_MODULES_QUEUES.md`](docs/CDK_UPDATE_GUIDE_FLOWS_MODULES_QUEUES.md) for updating modules and maintaining dependencies on queues, Lambdas, Lex bots, and hours of operation

#### InQueueFlowStack
Creates a minimal customer queue flow used for event hooks:
- Simple `CUSTOMER_QUEUE` type flow that handles in-queue events
- Accessible via CDK tokens for reference by main flows' event hook configurations

#### ExternalRefsStack
Manages external service integrations and shared resources:
- **Amazon Lex V2 Bots**: Creates and configures Lex bots based on `lex_specs.py` configuration
  - See [`docs/CDK_UPDATE_GUIDE_LEX_BOTS.md`](docs/CDK_UPDATE_GUIDE_LEX_BOTS.md) for updating Lex bots and their dependencies:
  - **CCU Main Menu Bot** (`CcuMainMenu`): English alias (`ccu-mainmenu-en`), bot ID `00XJ0SQDIM`, attribute key `MainMenuBotEnglish`
  - **CCU Main Menu Spanish Bot** (`CcuMainMenuEs`): Spanish locale (`es_US`), alias (`ccu-mainmenu-es`), attribute key `MainMenuBotSpanish`
  - **CCU FAQ Bot** (`CcuFaq`): English and Spanish aliases, bot ID `47RGPFICWG`, attribute keys `FAQBotEnglish`, `FAQBotSpanish`
  - **CCU Reference Number Bot** (`CcuReferenceNumber`): English and Spanish aliases, bot ID `EQE9XDVGCZ`, attribute keys `GetReferenceBotEnglish`, `GetReferenceBotSpanish`
  - **OFT Menu Bot** (`OftMenu`): English alias (`oft-menu-en`), bot ID `GMDZOTMTJI`, attribute keys `MenuSelectionLexBot`, `OFT_LexBot`
  - **OFT Get Letter ID Bot** (`GetLetterId`): English alias (`oft-get-letter-id`), bot ID `LGMWUQBUQ3`, attribute key `GetLetterID_LexBot`
  - **Language Selection Bot** (`LanguageSelection`): English alias (`language-selection`), bot ID `J0UZRSYJYF`, attribute key `LanguageCheckBotARN`
  - **Service Desk Main Menu Bot** (`SdMainMenu`): English alias (`sd-mainmenu-en`), bot ID `FVQ3ZTNMMO`, attribute key `MainMenuBot`
  - **Service Desk Other Help Bot** (`SdOtherHelp`): English alias (`sd-other-help`), bot ID `SOVM3TGXHB`
  - **Service Desk Ticket Details Bot** (`SdTicketDetails`): English alias (`sd-ticket-details`), bot ID `WDO1IM5KLI`
  - **QiC Service Desk Bot** (`QicServiceDesk`): English alias (`qic-service-desk`), bot ID `WONQ6G3M35`
  - **QiC DIFS Bot** (`QicDifs`): English alias (`qic-difs`), bot ID `TENC0GAVYV`, attribute key `DIFS_LexBot`
  - **Callback Bot** (`CallbackBot`): Global callback bot, English alias (`callback`), bot ID `T2IBMPC1MG`, attribute key `CallbackLexBot`
  - **SMS Bot** (`SmsBot`): Future use, English alias (`sms-bot`), bot ID `PJ9IGDOXOY`
  - Bot discovery: Automatically discovers Lex bot exports from `lex_bots/` directory by scanning for `Bot.json` files
  - Locale discovery: Reads `BotLocales/{locale}/BotLocale.json` to determine supported locales
  - Fallback locales: Creates fallback intents (`AMAZON.FallbackIntent`, `DefaultMenuIntent`) if locale files missing
  - Service-linked role: Ensures Lex V2 service-linked role exists (deletion policy: RETAIN)
  - Alias ARNs accessible via CDK tokens with legacy ARN mappings for flow compatibility
  - Attribute key mappings: Each alias can map to multiple attribute keys for flexible flow injection
- **Connect Prompts**: 
  - Deploys audio prompt files from `prompts/` directory to S3 artifacts bucket
  - Creates Connect prompt resource (`shortmusic`) for hold music
  - Prompt ARN accessible via CDK tokens
- **Survey Flow**: Post-contact survey flow for customer feedback. Loads from `OCFO-Survey-Flow.json` if available, otherwise creates minimal default survey flow. Flow ARN accessible via CDK tokens.
- All external resource ARNs are accessible via CDK tokens for use by contact flows. Lex aliases support attribute key mappings (e.g., `MainMenuBotEnglish`, `FAQBotEnglish`) for dynamic flow injection.
- **Dependencies**: Depends on LambdaStack, HoursStack, and LexBotsStack

#### ContactFlowsStack
**Deploys LAST** - Orchestrates contact flow deployment with dynamic parameter injection using a sophisticated flow processing pipeline. This stack depends on ALL other infrastructure stacks and must be deployed after all resources (queues, hours, modules, Lambdas, Lex bots, etc.) are available. Additionally handles intra-flow dependencies automatically: flows that reference other flows are analyzed and deployed in topological order, ensuring referenced flows are created before flows that depend on them. The dependency analysis uses both static dependency maps and dynamic JSON analysis to determine the correct deployment sequence:
- **CCU Main Flow** (`OCFO-CCU-MainFlow`): Main contact flow for Central Collection Unit. Uses OCIO hours (per requirement). Type: `CONTACT_FLOW`.
- **OFT Unclaimed Property Flow** (`OCFO-OFT-Unclaimed-Property-Flow`): Flow for unclaimed property inquiries. Uses OFT hours. Type: `CONTACT_FLOW`.
- **CCU Customer Queue Flow** (`OCFO-CCU-Customer-Queue`): Customer queue handling for CCU. Type: `CUSTOMER_QUEUE`. Accessible via CDK tokens.
- **OFT Customer Queue Flow** (`OCFO-OFT-Unclaimed-Property-Customer-Queue`): Customer queue handling for OFT. Type: `CUSTOMER_QUEUE`. Accessible via CDK tokens.
- **Service Desk Main Flow** (`OCFO-OCIO-Service-Desk-Flow`): Service Desk main contact flow. Uses OCIO hours. Type: `CONTACT_FLOW`.
- **Service Desk Status Check Flow** (`OCFO-OCIO-SD-SelfService-StatusCheck`): Self-service status check flow for ticket inquiries. Type: `CONTACT_FLOW`. Accessible via CDK tokens.
- **Service Desk Customer Queue Flow** (`OCFO-Service-Desk-Customer-Queue`): Customer queue handling for Service Desk. Uses OCIO callback hours. Type: `CUSTOMER_QUEUE`. Accessible via CDK tokens.
- **Extra Flows**: Automatically discovers and deploys additional flows from `connect_flows/` directory (excluding explicitly handled flows). Flow type inferred from filename (`CUSTOMER_QUEUE` if contains "customer-queue" or "inqueue", otherwise `CONTACT_FLOW`). Hours key inferred from flow name (OFT → `oft`, SD/SERVICE → `sd_callback`, DIFS/CCU → `ccu`).
- See [`docs/CDK_UPDATE_GUIDE_FLOWS_MODULES_QUEUES.md`](docs/CDK_UPDATE_GUIDE_FLOWS_MODULES_QUEUES.md) for updating flows and maintaining dependencies on modules, queues, Lambdas, Lex bots, and other flows
- **Flow Processing Pipeline** (`infra/flows/`):
  - **ARN Replacement** (`arn_replacer.py`): Replaces hard-coded ARNs with CDK token references using comprehensive ARN mapping
  - **Attribute Rewriting** (`attribute_rewriter.py`): Injects customer queue parameters, service desk queue parameters, and Lex attribute parameters into contact attributes
  - **Action Normalization** (`action_normalizer.py`): Normalizes action identifiers, ensures proper error transitions, handles input timeout errors
  - **Hours Rewriting** (`hours_rewriter.py`): Injects hours of operation IDs from CDK tokens
  - **Module Rewriting** (`module_rewriter.py`): Replaces module ARNs with CDK token references
  - **Prompt Rewriting** (`prompt_rewriter.py`): Injects prompt ARNs from CDK tokens
  - **Metadata Cleaning** (`metadata_cleaner.py`): Strips editor metadata not accepted by Connect API
  - **Token Registry** (`tokens.py`): Tracks legacy identifiers for backward compatibility
- **Flow Context** (`config.py`): Maintains shared state including ARN mappings, queue parameters, module parameters, Lex attribute parameters, and token registry
- **Service Desk Flow Transformations**: Special handling for Service Desk flows:
  - VIP check Lambda injection in main flow
  - Zendesk Lambda injection in status check flow
  - Queue redirects based on action identifiers
  - Event hooks configuration for customer queue flows
  - Callback Lex bot attribute injection
- **Lambda Function Discovery**: Automatically discovers Lambda function names referenced in flows and creates placeholder functions if not already provisioned

#### PipelineStack
Implements CI/CD automation with comprehensive rollback capabilities:
- **CodePipeline**: Automated deployment pipeline with GitHub integration via CodeStar Connections
  - Source: CodeStar Connections (GitHub repository)
  - Branch: Configurable via `REPOSITORY_BRANCH` environment variable
- **Synthesis Stage** (`Synth`):
  - Builds Python virtual environment
  - Installs CDK dependencies (`requirements.txt` and `infra/requirements.txt`)
  - Installs CDK CLI globally (`aws-cdk@2`)
  - Synthesizes CloudFormation templates with context parameters
  - Propagates environment variables (KMS ARNs, VPC config, etc.) to synth environment
  - Grants EC2 permissions for VPC/subnet lookups
- **Deploy Stage** (`DeployStage`):
  - Instantiates all application stacks in dependency order:
    1. InstanceParamsStack (ensures Connect instance parameters exist)
    2. DynamoDbStack (no dependencies)
    3. LambdaStack (depends on DynamoDbStack, InstanceParamsStack)
    4. HoursStack (depends on InstanceParamsStack)
    5. LexBotsStack (depends on LambdaStack, InstanceParamsStack)
    6. ExternalRefsStack (depends on LambdaStack, HoursStack, LexBotsStack)
    7. QueuesStack (depends on HoursStack, InstanceParamsStack)
    8. RoutingProfilesStack (depends on QueuesStack, InstanceParamsStack)
    9. InQueueFlowStack (depends on InstanceParamsStack)
    10. ModulesStack (depends on ExternalRefsStack, LambdaStack, QueuesStack)
    11. **ContactFlowsStack** - **Deploys LAST** (depends on ALL infrastructure stacks: HoursStack, QueuesStack, ModulesStack, InQueueFlowStack, LambdaStack, ExternalRefsStack). Additionally handles intra-flow dependencies: flows that reference other flows are automatically analyzed and deployed in topological order using `flow_dependencies.py`, ensuring referenced flows are created before flows that depend on them.
  - Handles flow/module discovery and Lambda function name discovery
  - Loads flow templates from `connect_flows/` directory
  - Configures stack dependencies automatically
- **Rollback Automation**:
  - EventBridge rule monitors CodePipeline execution state changes
  - Triggers Lambda function on pipeline failure
  - Rollback Lambda deletes stacks in reverse dependency order:
    1. Contact Flows (most dependent)
    2. Modules
    3. InQueue Flow
    4. Routing Profiles
    5. Queues
    6. External Refs
    7. Lex Bots
    8. Hours
    9. Lambda
    10. DynamoDB
    11. Instance Params
  - Cleans up orphaned resources (S3 buckets, CloudWatch Log Groups)
  - Filters by project/environment pattern to avoid affecting other pipelines
- **Service-Linked Roles**: 
  - Ensures CodeBuild service-linked role exists (creates if missing, tolerates AccessDenied if already exists)
  - Lex V2 service-linked role managed by ExternalRefsStack
- **Pipeline Artifacts Bucket**: 
  - Configures deletion policy (requires manual emptying before deletion)

### Deployment Architecture

The solution uses a two-stage deployment model:

1. **Pipeline Stack Deployment**: Manually deploy the pipeline stack, which creates the CI/CD infrastructure
2. **Application Stack Deployment**: The pipeline automatically deploys all application stacks whenever code is pushed to the configured branch

This approach separates infrastructure (pipeline) from application code, allowing independent updates while maintaining a fully automated deployment process.

## Getting Started

### Prerequisites
- **Python 3.11+**: Required for CDK application and Lambda functions
- **Node.js 18+**: Required for CDK v2 CLI
- **AWS CLI**: Configured with appropriate credentials for target account/region
- **CDK v2**: Installed globally (`npm i -g aws-cdk@2`)
- **Docker** (optional): Required for Lambda bundling unless `SKIP_DOCKER_BUNDLING=1` is set
- **Access to cross-account KMS keys**: Required when `USE_KMS=true` (default) for cross-account key management
- **CodeStar Connection**: GitHub connection ARN for CodePipeline source integration

**Before First Deployment**: Review [`docs/EXPORT_PROCESS_DOCUMENTATION.md`](docs/EXPORT_PROCESS_DOCUMENTATION.md) to understand the export process and resource organization.

### Quick Start

```powershell
# Deploy all CDK stacks using the deployment script
# The script sets up all required environment variables and deploys via CDK
.\run-cdk-deploy.ps1
```

**Note**: The `run-cdk-deploy.ps1` script handles:
- Setting AWS profile, account, and region
- Configuring KMS keys for all Connect instances (OTR, OFT, OFOS, OCIO)
- Setting Connect instance IDs and ARNs
- Configuring Bedrock Knowledge Base IDs
- Creating Python virtual environment
- Running CDK bootstrap, synth, and deploy

See [`helper_scripts/README.md`](helper_scripts/README.md) for detailed script documentation.

## Configuration

### Pipeline Configuration

For GitHub integration via CodeStar Connections, set these environment variables before deploying:

```powershell
$env:CODESTAR_CONNECTION_ARN = 'arn:aws:codeconnections:us-east-1:ACCOUNT_ID:connection/CONNECTION_ID'
$env:REPOSITORY_FULL_NAME    = 'org/repo'  # e.g. 'my-org/my-repo'
$env:REPOSITORY_BRANCH       = 'main'      # or your branch name
```

### Environment Variables

**Required for deployment** (when `USE_KMS=true`, which is the default):
```powershell
$env:S3_KMS_KEY_ARN = 'arn:aws:kms:region:account:key/key-id'      # KMS key for S3 bucket encryption
$env:DEFAULT_KMS_KEY_ARN = 'arn:aws:kms:region:account:key/key-id'  # KMS key for other services
```

**Note**: KMS keys are only required when `USE_KMS=true` (default). If `USE_KMS=false`, resources use AWS-managed encryption instead.

**Required for CodePipeline source**:
```powershell
$env:CODESTAR_CONNECTION_ARN = 'arn:aws:codeconnections:region:account:connection/connection-id'
$env:REPOSITORY_FULL_NAME    = 'org/repo'     # GitHub organization/repository
$env:REPOSITORY_BRANCH       = 'main'         # Branch name for pipeline to monitor
```

**Optional configuration**:
```powershell
$env:AWS_PROFILE = 'profile-name'            # AWS named profile for local development
$env:JSII_SILENCE_WARNING_DEPRECATED_NODE_VERSION = 'true'  # Suppress Node.js version warnings
$env:VPC_ID = 'vpc-xxxxx'                    # VPC ID for Lambda deployment in private subnets
$env:VpcId = 'vpc-xxxxx'                     # Alternative parameter name for VPC ID
$env:DDB_ENDPOINT = 'https://dynamodb.region.amazonaws.com'  # DynamoDB VPC endpoint (if using VPC)
$env:S3_ENDPOINT = 'https://s3.region.amazonaws.com'        # S3 VPC endpoint (if using VPC)
$env:SubnetType = 'PRIVATE_WITH_EGRESS'      # Subnet type for Lambda VPC deployment (PRIVATE_WITH_EGRESS, PRIVATE_ISOLATED, ISOLATED)
```

**CDK context** (set automatically by scripts, or manually for direct CDK commands):
```powershell
$env:CDK_DEFAULT_ACCOUNT = 'YOUR_ACCOUNT_ID'
$env:CDK_DEFAULT_REGION  = 'us-east-1'
```

**KMS Configuration** (optional):
```powershell
$env:USE_KMS = 'true'  # Enable customer-managed KMS encryption (default: true)
```

**Docker Bundling** (optional):
```powershell
$env:SKIP_DOCKER_BUNDLING = '0'  # Use Docker for Lambda bundling (default: 0/false)
```

### CDK Context Parameters

The app (`infra/app.py`) uses CDK context for configuration with the following precedence:

**Required Parameters** (must be set via environment variable or context):
- `PROJECT` or `-c project=dc-ocfo` - Project identifier used for resource naming
- `ENVIRONMENT` or `-c environment=<value>` - Environment name (e.g., `dev`, `staging`, `prod`)
- `AWS_ACCOUNT_ID` or `CDK_DEFAULT_ACCOUNT` - AWS account ID for deployment
- `AWS_REGION` or `CDK_DEFAULT_REGION` - AWS region for deployment
- `CODESTAR_CONNECTION_ARN` - CodeStar Connections ARN for GitHub integration
- `REPOSITORY_FULL_NAME` - GitHub repository full name (e.g., `org/repo`)
- `REPOSITORY_BRANCH` - GitHub branch name for pipeline to monitor

**Optional Parameters** (with defaults):
- `USE_KMS` or `-c use_kms=true|false` - Enable customer-managed KMS encryption (default: `true`)

**Conditional Requirements**:
- `S3_KMS_KEY_ARN` and `DEFAULT_KMS_KEY_ARN` - Required only when `USE_KMS=true` (default)

**Context Parameter Precedence**:
1. Environment variables (highest priority)
2. CDK context parameters (`-c key=value`)
3. Default values (if applicable)

**Validation**:
- `app.py` validates that required environment variables are set and raises `ValueError` if missing
- KMS key ARNs are validated to ensure they start with `arn:` when `USE_KMS=true`

## Deployment

## Best Practices

### AWS Well-Architected Framework

The implementation follows AWS Well-Architected Framework principles:

#### Security
- **Encryption**: All resources encrypted at rest using customer-managed KMS keys
- **IAM**: Least-privilege IAM roles with scoped permissions
- **Network**: VPC deployment support for Lambda functions in private subnets
- **Compliance**: SSL/TLS enforced for S3 buckets, secure parameter storage

#### Reliability
- **Deployment Order**: Stack dependencies ensure proper resource creation order
- **Rollback**: CloudFormation automatic rollback on failures
- **Data Protection**: Retention policies for log groups, DynamoDB point-in-time recovery
- **Service-Linked Roles**: Retained for reuse across deployments

#### Performance
- **Scaling**: DynamoDB pay-per-request billing scales automatically
- **Optimization**: Lambda functions optimized with appropriate timeouts and memory limits
- **Caching**: CDK tokens provide efficient resource resolution

#### Cost Optimization
- **Serverless**: Pay-per-use Lambda and DynamoDB models
- **Log Retention**: CloudWatch Logs retention policies prevent unbounded storage costs
- **Resource Cleanup**: Automated cleanup scripts for orphaned resources

#### Operational Excellence
- **Infrastructure as Code**: All resources defined in CDK with version control
- **CI/CD**: Automated deployment pipeline with rollback capabilities
- **Monitoring**: Centralized logging and CloudWatch integration
- **Configuration Management**: CDK context and environment variables for environment-specific configuration
- **Validation**: Post-deployment validation scripts verify deployments match expected state
- **Documentation**: Comprehensive documentation for all processes

#### Sustainability
- **Efficient Utilization**: Serverless architectures reduce idle resource consumption
- **Automated Scaling**: Resources scale automatically based on demand
- **Resource Optimization**: Right-sized Lambda functions and DynamoDB tables

### CDK Development Best Practices

1. **Always Run `cdk synth`** before committing changes
2. **Test Stack Dependencies** by verifying `add_dependency()` calls
3. **Validate Configuration** before deployment
4. **Use Type Hints** for all function signatures
5. **Document Complex Logic** with inline comments
6. **Follow Naming Conventions** consistently
7. **Handle Errors Gracefully** with descriptive messages
8. **Keep Stacks Focused** on single responsibilities
9. **Use Configuration Files** for business logic, not code
10. **Review Changes** before merging to main branch
11. **Follow Update Guides** when modifying resources - see [`docs/CDK_UPDATE_GUIDES_INDEX.md`](docs/CDK_UPDATE_GUIDES_INDEX.md)
12. **Verify Exports** before updating CDK code - see [`docs/EXPORT_PROCESS_DOCUMENTATION.md`](docs/EXPORT_PROCESS_DOCUMENTATION.md)
13. **Maintain Dependencies** correctly - each update guide includes dependency verification steps
14. **Use Cursor AI Prompts** for automated updates - see [`docs/cursor_prompts/README.md`](docs/cursor_prompts/README.md)
15. **Validate After Deployment** - run validation scripts after every deployment - see [`docs/VALIDATION_SCRIPTS_DOCUMENTATION.md`](docs/VALIDATION_SCRIPTS_DOCUMENTATION.md)

### Validation Scripts

The `cleanup/` directory contains validation scripts that help developers verify deployed CDK infrastructure matches exported resource definitions. These scripts compare local resource definitions (in `resources/`) with actual deployed AWS resources.

**Purpose**: After deploying CDK stacks, use these validation scripts to ensure:
- All expected resources are deployed correctly
- Resource configurations match exported definitions
- Dependencies are correctly resolved
- No resources are missing or misconfigured

**Available Scripts**:

1. **`validate_connect_resources.py`**: Validates Amazon Connect resources (flows, modules, queues, hours, routing profiles, prompts)
   - Compares exported Connect resources with deployed resources
   - Identifies missing resources and configuration differences
   - Generates `connect_validation_report.json`

2. **`validate_lambdas.py`**: Validates AWS Lambda functions
   - Checks function existence, runtime, handler, timeout, memory
   - Validates environment variables and VPC configuration
   - Generates `lambdas_validation_report.json`

3. **`validate_lexbots.py`**: Validates Amazon Lex V2 bots
   - Validates bot configuration, intents, slots, utterances
   - Checks Bedrock Knowledge Base associations
   - Generates `lexbots_validation_report.json`

**Usage Example**:
```powershell
# After CDK deployment, validate all resources
python cleanup\validate_connect_resources.py --aws-profile ocfo_test --region us-east-1
python cleanup\validate_lambdas.py --aws-profile ocfo_test --region us-east-1
python cleanup\validate_lexbots.py --aws-profile ocfo_test --region us-east-1
```

**See**: [`docs/VALIDATION_SCRIPTS_DOCUMENTATION.md`](docs/VALIDATION_SCRIPTS_DOCUMENTATION.md) for complete validation script documentation, usage instructions, and troubleshooting guide.

### Utility Scripts

The `helper_scripts/` directory contains PowerShell and Python utilities for deployment and cleanup:

**Deployment Scripts**:
- **`run-cdk-deploy.ps1`**: Main CDK deployment script that sets up all required environment variables and deploys all stacks. Handles bootstrap, synth, and deploy operations.

**Cleanup Scripts** (run in order for complete teardown):
- **`remove_connect_resources.py`**: Removes hours of operations, queues, and prompts from Connect instances. Handles resource dependencies automatically.
- **`remove_cdk_resources.py`**: Removes CDK-deployed modules and flows from Connect instances.
- **`delete_routing_profiles.py`**: Deletes routing profiles from Connect instances.
- **`delete_cloudformation_stacks.py`**: Deletes CloudFormation stacks in proper dependency order.
- **`delete_s3_buckets.py`**: Deletes S3 buckets and all their contents (CDK assets, pipeline artifacts, etc.).

**Maintenance Scripts**:
- **`fix-cdk-permissions.ps1`**: Fixes common CDK/jsii permission issues on Windows. Clears Python and jsii caches, reinstalls CDK dependencies, and provides troubleshooting guidance.
- **`deploy-commands.ps1`** and **`deploy-commands-fixed.ps1`**: Alternative deployment scripts with basic environment setup. Useful for quick deployments when environment is already configured.
- **`seed-ssm-parameters.ps1`**: Legacy script (deprecated - SSM parameters are no longer used).

**Maintenance Tasks**:
- **CDK Permission Issues**: Use `fix-cdk-permissions.ps1` to resolve jsii/CDK permission errors on Windows
- **Environment Validation**: Verify environment variables are set correctly before deployment using `run-cdk-deploy.ps1`
- **Resource Cleanup**: Use cleanup scripts (`remove_connect_resources.py`, `delete_cloudformation_stacks.py`, etc.) to remove resources in proper order
- **Stack Troubleshooting**: Check CloudFormation console for stack failures and use `cdk synth` to validate templates before deployment
- **Dependency Management**: Ensure Python dependencies are up to date (`pip install -r requirements.txt` in `infra/` directory)
- **Virtual Environment**: Maintain Python virtual environment in `infra/.venv` for isolated dependency management

See [`helper_scripts/README.md`](helper_scripts/README.md) for complete script documentation, usage instructions, and common workflows.

### Flow Processing Architecture

The contact flow processing pipeline (`infra/flows/pipeline.py`) transforms static JSON templates into dynamic, environment-aware flows using a composable transformation pipeline. See [`docs/CDK_UPDATE_GUIDE_FLOWS_MODULES_QUEUES.md`](docs/CDK_UPDATE_GUIDE_FLOWS_MODULES_QUEUES.md) for how flow processing handles dependencies and ARN replacements:

**Processing Order** (see [`docs/CDK_UPDATE_GUIDE_FLOWS_MODULES_QUEUES.md`](docs/CDK_UPDATE_GUIDE_FLOWS_MODULES_QUEUES.md) for dependency handling):
1. **Pre-Transforms**: Custom transformations applied before standard processing (configured via `FlowBuildConfig.pre_transforms`)
2. **ARN Replacement** (`arn_replacer.py`): 
   - Replaces hard-coded ARNs with CDK token references using normalized ARN mapping from `arn_ssm_mappings.json`
   - Uses token registry for legacy identifier placeholders
   - Normalizes lookup keys (case-insensitive, GUID normalization, path extraction)
   - Skips already-resolved CDK token references
   - See [`docs/EXPORT_PROCESS_DOCUMENTATION.md`](docs/EXPORT_PROCESS_DOCUMENTATION.md) for ARN mapping system details
3. **Attribute Rewriting** (`attribute_rewriter.py`):
   - Rewrites `Parameters.Attributes` blocks with environment-specific references
   - Injects customer queue parameters (`OCFOCustomerQueue`, `OCFOSDCustomerQueue`)
   - Replaces queue ARNs in attribute values
   - Injects Lex bot alias ARNs into attribute keys
   - Replaces `FlowModuleId` references with CDK token references
4. **Prompt Rewriting** (`prompt_rewriter.py`): Injects prompt ARNs from CDK tokens
5. **Hours Rewriting** (`hours_rewriter.py`): Injects hours of operation IDs from CDK tokens
6. **Action Normalization** (`action_normalizer.py`) - if enabled:
   - Sanitizes action identifiers (removes special characters, ensures uniqueness)
   - Normalizes Wisdom assistant ARNs (replaces with CDK token ref or converts to MessageParticipant if not configured)
   - Rewrites transitions to use sanitized identifiers
   - Updates metadata (`ActionMetadata`) to reference sanitized identifiers
   - Preserves action relationships (children, fragments)
7. **Metadata Cleaning** (`metadata_cleaner.py`): Strips editor-specific metadata not accepted by Connect API
8. **Post-Transforms**: Custom transformations applied after standard processing (e.g., Service Desk flow-specific logic)
9. **Token Registry Stringification** (`tokens.py`): Replaces token placeholders with actual values

**Key Features**:
- **Normalized Lookup Keys**: Generates variations (case-insensitive, trimmed, GUID normalized) for reliable ARN matching
- **Token Registry**: Tracks legacy identifiers for backward compatibility and placeholder substitution
- **Queue Aliases**: Supports multiple names for the same queue (e.g., `ServiceDeskDefaultQueue` → `Service Desk Default Queue`)
- **Flow Context**: Maintains shared state (ARN mappings, queue params, module params, Lex params) across flow builds
- **Deep Copy**: Templates are deep-copied before processing to avoid mutating originals

**ARN Mapping**: The pipeline uses `arn_ssm_mappings.json` to replace hard-coded ARNs with CDK token references. See [`docs/EXPORT_PROCESS_DOCUMENTATION.md`](docs/EXPORT_PROCESS_DOCUMENTATION.md) for details on how ARN mappings are generated and used.

### Resource Discovery

The CDK automatically discovers resources from exported files. See [`docs/EXPORT_PROCESS_DOCUMENTATION.md`](docs/EXPORT_PROCESS_DOCUMENTATION.md) for the complete export and discovery process:

- **Lambda Functions**: Discovered from `resources/lambdas/` and referenced in flows
  - Scans `connect_flows/` directory for Lambda function ARNs
  - Normalizes function names by stripping project-environment prefix
  - Creates placeholder functions for discovered names not already provisioned
  - See [`docs/CDK_UPDATE_GUIDE_LAMBDAS.md`](docs/CDK_UPDATE_GUIDE_LAMBDAS.md) for Lambda discovery and update process

- **Lex Bots**: Discovered from `resources/lexbots/` directory
  - Scans for bot export folders
  - Reads `Bot.json` and `BotLocales/{locale}/BotLocale.json` files
  - Creates bots with discovered locales or fallback locales
  - Configures aliases based on `lex_specs.py` specifications
  - See [`docs/CDK_UPDATE_GUIDE_LEX_BOTS.md`](docs/CDK_UPDATE_GUIDE_LEX_BOTS.md) for Lex bot discovery and update process

- **Contact Flows**: Discovered from `resources/connect/instances/{instance}/flows/`
  - See [`docs/CDK_UPDATE_GUIDE_FLOWS_MODULES_QUEUES.md`](docs/CDK_UPDATE_GUIDE_FLOWS_MODULES_QUEUES.md) for flow discovery and update process

- **Modules**: Discovered from `resources/connect/instances/{instance}/contact_flow_modules/`
  - See [`docs/CDK_UPDATE_GUIDE_FLOWS_MODULES_QUEUES.md`](docs/CDK_UPDATE_GUIDE_FLOWS_MODULES_QUEUES.md) for module discovery and update process

- **Queues**: Discovered from `resources/connect/instances/{instance}/queues/`
  - See [`docs/CDK_UPDATE_GUIDE_FLOWS_MODULES_QUEUES.md`](docs/CDK_UPDATE_GUIDE_FLOWS_MODULES_QUEUES.md) for queue discovery and update process

- **DynamoDB Tables**: Discovered from `resources/dynamodb/` or `dynamodb_exports/`
  - See [`docs/CDK_UPDATE_GUIDE_DYNAMODB.md`](docs/CDK_UPDATE_GUIDE_DYNAMODB.md) for DynamoDB discovery and update process

## Updating Resources

When resources are updated in AWS, follow this workflow:

### Step 1: Export Resources

Run the export pipeline to extract updated resources from AWS:

```powershell
python export_scripts/main.py --profile <profile> --region <region>
```

This exports all resources (Lex bots, Lambdas, DynamoDB, flows, modules, queues, etc.) to `export_scripts/resources/`.

**See**: [`docs/EXPORT_PROCESS_DOCUMENTATION.md`](docs/EXPORT_PROCESS_DOCUMENTATION.md) for detailed export process instructions.

### Step 2: Copy to Resources Folder

Move exported resources to the `resources/` folder following the process in [`docs/EXPORT_PROCESS_DOCUMENTATION.md`](docs/EXPORT_PROCESS_DOCUMENTATION.md). The documentation includes PowerShell scripts to automate the copy process and verification steps.

### Step 3: Update CDK Code

Follow the appropriate update guide based on what changed. Each guide provides step-by-step instructions, dependency analysis, and verification checklists:

- **Lex bots** → [`docs/CDK_UPDATE_GUIDE_LEX_BOTS.md`](docs/CDK_UPDATE_GUIDE_LEX_BOTS.md) - Includes Lambda code hook and Bedrock KB dependency handling
- **Lambda functions** → [`docs/CDK_UPDATE_GUIDE_LAMBDAS.md`](docs/CDK_UPDATE_GUIDE_LAMBDAS.md) - Includes IAM role, VPC configuration, and requirements.txt handling
- **DynamoDB tables** → [`docs/CDK_UPDATE_GUIDE_DYNAMODB.md`](docs/CDK_UPDATE_GUIDE_DYNAMODB.md) - Includes schema changes, GSI/LSI handling, and Lambda environment variable updates
- **Flows/Modules/Queues** → [`docs/CDK_UPDATE_GUIDE_FLOWS_MODULES_QUEUES.md`](docs/CDK_UPDATE_GUIDE_FLOWS_MODULES_QUEUES.md) - Comprehensive guide for Connect resources with dependency management

**Quick Reference**: See [`docs/CDK_UPDATE_GUIDES_INDEX.md`](docs/CDK_UPDATE_GUIDES_INDEX.md) for a complete guide index, common workflows, and dependency chain examples.

### Step 4: Verify Changes

Test that CDK can synthesize correctly:

```powershell
cd infra
cdk synth
```

### Step 5: Deploy

Deploy via pipeline (automatic on push) or direct CDK deployment:

```powershell
cdk deploy --all
```

### Step 6: Validate Deployment

After deployment, validate that all resources were deployed correctly:

```powershell
# Validate Connect resources
python cleanup\validate_connect_resources.py --aws-profile ocfo_test --region us-east-1

# Validate Lambda functions
python cleanup\validate_lambdas.py --aws-profile ocfo_test --region us-east-1

# Validate Lex bots
python cleanup\validate_lexbots.py --aws-profile ocfo_test --region us-east-1
```

**See**: [`docs/VALIDATION_SCRIPTS_DOCUMENTATION.md`](docs/VALIDATION_SCRIPTS_DOCUMENTATION.md) for detailed validation instructions and report interpretation.

### Using Cursor AI for Updates

For automated CDK code updates, use the Cursor AI prompt system:

> "I've run `main.py` and copied new exports to the `resources/` folder. Please analyze the changes and update the CDK code to accommodate them. Follow the comprehensive guide in `docs/cursor_prompts/update_cdk_from_exports.md`."

The Cursor prompt system:
- Analyzes exports and identifies changes automatically
- References appropriate documentation guides
- Updates CDK code following best practices
- Maintains dependencies correctly
- Provides verification checklists

See [`docs/cursor_prompts/README.md`](docs/cursor_prompts/README.md) for detailed usage instructions and [`docs/cursor_prompts/update_cdk_from_exports.md`](docs/cursor_prompts/update_cdk_from_exports.md) for the complete prompt guide.

## Important Notes

### Deployment Considerations

- **Flow Processing**: Contact flow JSONs in `connect_flows/` are processed at deployment time to inject CDK token references. Update these files and redeploy to modify IVR logic.
- **Lambda Bundling**: Lambda functions are bundled from source during deployment using CDK's Python bundling feature (Docker-based by default, can be skipped with `SKIP_DOCKER_BUNDLING=1`).
- **Stack Dependencies**: The pipeline automatically handles stack dependencies and deployment order via `DeployStage`.
- **KMS Keys**: Cross-account KMS key usage requires proper key policies and IAM role configurations in both accounts. Ensure key policies allow access from the deployment account.
- **VPC Configuration**: VPC configuration for Lambda functions is optional. If `VPC_ID` is not provided, Lambda functions deploy without VPC attachment.
- **Post-Deployment Validation**: Always run validation scripts after deployment to verify resources match exported definitions. See [`docs/VALIDATION_SCRIPTS_DOCUMENTATION.md`](docs/VALIDATION_SCRIPTS_DOCUMENTATION.md) for validation workflow.

### Resource Management

- **Service-Linked Roles**: Service-linked roles (Lex V2, CodeBuild) are retained on stack deletion for reuse. Use cleanup scripts to remove if needed.
- **Routing Profiles**: Routing profiles must be manually deleted before queues to prevent deletion hangs (deletion policy: RETAIN).
- **Connect Instances**: Connect instances are not deployed by this CDK stack - they must exist before deployment. Instance IDs and ARNs are retrieved from SSM parameters or environment variables.
- **Pipeline Artifacts**: Pipeline artifacts bucket requires manual emptying before deletion (even with DESTROY removal policy).

### Export Process

- **Resource Exports**: Resources exported from AWS accounts should be copied to `resources/` folder after successful export. See [`docs/EXPORT_PROCESS_DOCUMENTATION.md`](docs/EXPORT_PROCESS_DOCUMENTATION.md) for complete details including:
  - Export pipeline execution steps
  - Directory structure explanation
  - PowerShell scripts for copying files
  - Verification procedures
  - Troubleshooting guide
- **Export Verification**: Always verify exports before copying to `resources/` folder. The export process documentation includes verification checklists.
- **Mapping Files**: Mapping files (`flow_module_lex_bedrock_mappings.json`, `arn_ssm_mappings.json`, `lex_code_hook_mappings.json`) must be copied along with resources. See [`docs/EXPORT_PROCESS_DOCUMENTATION.md`](docs/EXPORT_PROCESS_DOCUMENTATION.md) for mapping file locations and purposes.

### Known Limitations

- **User Authentication Flow**: The `UserAuthentication-Flow.json` exists in `connect_flows/` but is not currently deployed by the CDK stack. It may be deployed manually or integrated in future updates.

### Manual Deployment (Without Pipeline)

If deploying directly without the pipeline, use the deployment script:

```powershell
# Deploy all CDK stacks (handles bootstrap, synth, and deploy)
.\run-cdk-deploy.ps1
```

The `run-cdk-deploy.ps1` script:
- Sets up all required environment variables (AWS profile, account, region, KMS keys, Connect instances, Bedrock KBs)
- Creates Python virtual environment if needed
- Runs CDK bootstrap, synth, and deploy sequentially
- Handles all stack dependencies automatically

**Important**: Before deploying, ensure resources are exported and copied to the `resources/` folder. See [`docs/EXPORT_PROCESS_DOCUMENTATION.md`](docs/EXPORT_PROCESS_DOCUMENTATION.md) for the complete export workflow. After deployment, run validation scripts to verify resources match exported definitions (see [`docs/VALIDATION_SCRIPTS_DOCUMENTATION.md`](docs/VALIDATION_SCRIPTS_DOCUMENTATION.md)).

### Teardown

To remove all stacks and resources, run the cleanup scripts in the following order:

```powershell
# Step 1: Remove Connect resources (queues, hours, flows, modules)
python helper_scripts\remove_connect_resources.py --dry-run  # Preview first
python helper_scripts\remove_connect_resources.py

python helper_scripts\remove_cdk_resources.py --dry-run  # Preview first
python helper_scripts\remove_cdk_resources.py

# Step 2: Delete routing profiles
python helper_scripts\delete_routing_profiles.py --dry-run  # Preview first
python helper_scripts\delete_routing_profiles.py --all

# Step 3: Delete CloudFormation stacks
python helper_scripts\delete_cloudformation_stacks.py --dry-run  # Preview first
python helper_scripts\delete_cloudformation_stacks.py

# Step 4: Delete S3 buckets (CDK assets, pipeline artifacts)
python helper_scripts\delete_s3_buckets.py
```

**Teardown Order**:
1. **Connect Resources**: Remove queues, hours of operations, flows, and modules (handles dependencies automatically)
2. **Routing Profiles**: Delete routing profiles that may block queue deletion
3. **CloudFormation Stacks**: Delete stacks in reverse dependency order
4. **S3 Buckets**: Delete CDK asset buckets and pipeline artifacts

**Important**: Always run with `--dry-run` first to preview what will be deleted. The scripts handle dependencies automatically, but some resources may require manual cleanup if they're referenced by non-CDK resources.

**After Teardown**: If you need to redeploy, follow the export process in [`docs/EXPORT_PROCESS_DOCUMENTATION.md`](docs/EXPORT_PROCESS_DOCUMENTATION.md) to export resources from your source account before deploying again. After redeployment, run validation scripts to verify resources were deployed correctly (see [`docs/VALIDATION_SCRIPTS_DOCUMENTATION.md`](docs/VALIDATION_SCRIPTS_DOCUMENTATION.md)).

See [`helper_scripts/README.md`](helper_scripts/README.md) for detailed documentation on each cleanup script.



