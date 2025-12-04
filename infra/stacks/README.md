# CDK Stacks

> **See also**: [Infrastructure README](../README.md) for overview of the entire infrastructure module.

This directory contains AWS CDK stack definitions that deploy Amazon Connect infrastructure resources.

## Overview

The stacks are organized by resource type and follow a modular architecture where each stack manages a specific aspect of the Connect infrastructure:

- **CoreStack**: Connect instance, S3 storage, SAML configuration, KMS access
- **LambdaStack**: Lambda functions and their IAM roles
- **ContactFlowsStack**: Contact flows and flow modules
- **ModulesStack**: Flow modules (reusable flow components)
- **QueuesStack**: Contact queues and routing profiles
- **HoursStack**: Hours of operation
- **LexStack**: Lex V2 bots and aliases
- **BedrockKBStack**: Bedrock knowledge bases
- **DynamoDBStack**: DynamoDB tables for Lambda functions
- **PipelineStack**: CI/CD pipeline for automated deployments
- **DeployStage**: Deployment stage that orchestrates all stacks
- **ExternalRefsStack**: External resource references and SSM parameters
- **InQueueFlowStack**: In-queue contact flow

## Stack Architecture

```
PipelineStack
    └── DeployStage
            ├── CoreStack (foundational resources)
            ├── LambdaStack (depends on CoreStack)
            ├── DynamoDBStack (depends on CoreStack)
            ├── QueuesStack (depends on CoreStack)
            ├── HoursStack (depends on CoreStack)
            ├── LexStack (depends on CoreStack)
            ├── BedrockKBStack (depends on CoreStack)
            ├── ModulesStack (depends on CoreStack, LambdaStack)
            ├── ContactFlowsStack (depends on CoreStack, LambdaStack, ModulesStack, QueuesStack, HoursStack, LexStack)
            ├── ExternalRefsStack (depends on all other stacks)
            └── InQueueFlowStack (depends on CoreStack, QueuesStack)
```

## Stacks

### `core_stack.py`

**Purpose**: Creates the foundational Amazon Connect instance and supporting infrastructure.

**Resources Created**:

1. **Amazon Connect Instance**
   - Creates new instance or reuses existing (via environment variables or SSM)
   - Configures instance attributes (inbound/outbound calls, contact flow logs, Contact Lens, early media)
   - Uses SAML 2.0 for identity management
   - Instance alias: `{project}-{environment}`

2. **S3 Artifacts Bucket**
   - Stores call recordings, chat transcripts, scheduled reports
   - Encryption: KMS (if enabled) or S3-managed
   - Versioning enabled
   - Removal policy: RETAIN

3. **Instance Storage Configs**
   - Call recordings storage (S3)
   - Chat transcripts storage (S3)
   - Scheduled reports storage (S3)
   - Uses default KMS key for Connect storage configs (separate from S3 bucket encryption)

4. **Service-Linked Roles**
   - Amazon Connect service-linked role (via custom resource)
   - CodeBuild service-linked role (in PipelineStack)

5. **SAML SSO Configuration**
   - IAM SAML Provider (if metadata provided via environment variable)
   - SAML Federation Role with Connect access policies
   - Azure CLI policy for role discovery
   - Optional test user for pre-SAML testing

6. **KMS Cross-Account Access Role** (if KMS enabled)
   - Role allowing use of Account A KMS keys
   - S3 Put/Get with SSE-KMS
   - KMS permissions scoped to specific services

7. **CloudWatch Log Group**
   - Flow logs: `/aws/connect/{project}/{environment}/flows`
   - Retention: 1 year

8. **SSM Parameters Published**:
   - `/connect/{project}/{environment}/instance/id`
   - `/connect/{project}/{environment}/instance/arn`
   - `/connect/{project}/{environment}/artifacts/bucket`
   - `/connect/{project}/{environment}/saml/role-arn`
   - `/connect/{project}/{environment}/saml/provider-arn` (if SAML provider created)
   - `/connect/{project}/{environment}/iam/kms-cross-account/role-arn` (if KMS enabled)

**Key Features**:

- **Instance Reuse**: Supports reusing existing Connect instances via `EXISTING_CONNECT_INSTANCE_ID` or `EXISTING_CONNECT_INSTANCE_ARN` environment variables
- **SAML Configuration**: Optional SAML provider creation (can be added later)
- **KMS Integration**: Conditional KMS encryption for S3 and environment variables
- **Cross-Account KMS**: Supports using KMS keys from another AWS account

**Usage Example**:
```python
core_stack = CoreStack(
    app,
    "CoreStack",
    project="dc-ocfo",
    environment_name="dev",
    use_kms=True,
    retain_connect_instance=False,
    s3_kms_key_arn="arn:aws:kms:us-east-1:123:key/abc",
    default_kms_key_arn="arn:aws:kms:us-east-1:123:key/def",
)
```

---

### `lambda_stack.py`

**Purpose**: Deploys Lambda functions used by contact flows.

**Lambda Functions Deployed**:

1. **FAQ Content Retrieval** (required)
   - Retrieves FAQ content from DynamoDB before invoking Lex FAQ bot
   - DynamoDB read permissions

2. **AD Integration API** (optional)
   - Integrates with Oomnitza/Active Directory
   - Operations: checkStatus, unlockAccount, resetPassword, lookupPhone, sendVerificationCode, verifyCode
   - SNS publish permissions (for SMS)

3. **VIP Check Lambda** (optional)
   - Validates VIP status for call routing
   - DynamoDB read permissions

4. **Zendesk Ticket Status Check** (optional)
   - Queries Zendesk API for ticket status
   - Used by self-service status check flow

5. **OCFO Prompts Lambda** (required)
   - Retrieves dynamic greeting prompts
   - Context-aware based on flow name and alias

6. **Connect QIC Dynamic Agent** (optional)
   - Query Intent Classification for dynamic routing
   - Used by Service Desk, DIFS, and CCU flows

**Configuration**:

- **Runtime**: Python 3.11
- **Bundling**: Docker (default) or direct asset bundling (`SKIP_DOCKER_BUNDLING=1`)
- **VPC Support**: Optional VPC deployment with subnet selection
- **KMS Encryption**: Environment variables encrypted with KMS (if enabled)
- **Logging**: CloudWatch Logs with 1-year retention

**SSM Parameters Published**:

- `/connect/{project}/{environment}/lambda/{function-name}/arn` for each function

**Key Features**:

- **Function Discovery**: Automatically creates placeholder functions for additional function names discovered in flows
- **VPC Configuration**: Supports private subnets with/without NAT gateway
- **IAM Roles**: Least-privilege roles with Connect invocation permissions
- **Resource-Based Permissions**: All functions scoped to Connect instance ARN

**Usage Example**:
```python
lambda_stack = LambdaStack(
    app,
    "LambdaStack",
    project="dc-ocfo",
    environment_name="dev",
    connect_instance_arn_ssm_param="/connect/dc-ocfo/dev/instance/arn",
    dynamodb_table_name_param="/connect/dc-ocfo/dev/dynamodb/faq-table/name",
    dynamodb_table_arn="arn:aws:dynamodb:...",
    vpc_id="vpc-123",
    use_kms=True,
    default_kms_key_arn="arn:aws:kms:...",
    enabled_lambda_names={
        "faq-content-retrieval-function",
        "ocfo-prompts-lambda",
        "connect-qic-dynamic-agent",
    },
)
```

---

### `contact_flows_stack.py`

**Purpose**: Deploys contact flows using the flow processing pipeline.

**Flows Deployed** (based on FlowFeatureSet):

1. **CCU Main Flow** (if `include_ccu=True`)
2. **CCU Customer Queue Flow** (if `include_ccu_customer_queue=True`)
3. **OFT Unclaimed Property Flow** (if `include_oft=True`)
4. **OFT Customer Queue Flow** (if `include_oft_customer_queue=True`)
5. **Service Desk Main Flow** (if `include_service_desk=True`)
6. **Service Desk Status Check Flow** (if `include_service_desk=True`)
7. **Service Desk Customer Queue Flow** (if `include_service_desk=True`)
8. **Dependency Flows**: Agent Whisper, Reference Number Popup, Letter ID Popup, etc.
9. **Extra Flows**: Additional flows specified in `extra_flow_whitelist`

**Key Features**:

- **Flow Processing Pipeline**: Uses `flows.pipeline` to transform templates
- **ARN Mapping**: Comprehensive mapping of legacy ARNs to SSM parameters
- **Token Registry**: Supports flow ARN references between flows
- **Custom Transforms**: Service Desk flows use custom post-transforms for queue routing
- **SSM Parameter Publishing**: All flow ARNs published to SSM Parameter Store

**SSM Parameters Published**:

- `/connect/{project}/{environment}/flow/{flow-name}` for each flow

**Usage Example**:
```python
flows_stack = ContactFlowsStack(
    app,
    "ContactFlowsStack",
    project="dc-ocfo",
    environment_name="dev",
    connect_instance_arn_ssm_param="/connect/dc-ocfo/dev/instance/arn",
    ccu_flow_template=ccu_flow_json,
    oft_flow_template=oft_flow_json,
    flow_features=FlowFeatureSet(
        include_ccu=True,
        include_ccu_customer_queue=True,
        include_oft=True,
    ),
    hours_params={
        "ccu": "/connect/dc-ocfo/dev/hours/ccu",
        "oft": "/connect/dc-ocfo/dev/hours/oft",
    },
    queue_params={...},
    module_params={...},
    lambda_params_by_name={...},
    lex_arn_params={...},
)
```

---

### `modules_stack.py`

**Purpose**: Deploys contact flow modules (reusable flow components).

**Modules Deployed**:

1. **Broadcast Module**: Announcements module
2. **Emergency/Weather Module**: Emergency and weather announcements
3. **SMS Module**: SMS sending functionality
4. **Extra Modules**: Additional modules specified in `extra_modules`

**Key Features**:

- **Lambda Parameter Injection**: Automatically injects Lambda ARNs from `lambda_params_by_name`
- **Queue Parameter Injection**: Replaces queue ARNs with SSM references
- **Action Normalization**: Ensures GetParticipantInput actions have proper error handling
- **Metadata Cleaning**: Strips editor artifacts (audio metadata, etc.)
- **SSM Parameter Publishing**: Module ARNs and IDs published to SSM

**SSM Parameters Published**:

- `/connect/{project}/{environment}/module/{module-name}` (ARN)
- `/connect/{project}/{environment}/module/{module-name}/id` (ID)
- `/connect/{project}/{environment}/module/sms` (alias for SMS module)

**Usage Example**:
```python
modules_stack = ModulesStack(
    app,
    "ModulesStack",
    project="dc-ocfo",
    environment_name="dev",
    connect_instance_arn_ssm_param="/connect/dc-ocfo/dev/instance/arn",
    broadcast_module_template=broadcast_json,
    emergency_module_template=emergency_json,
    lambda_params_by_name={
        "ocfo-prompts-lambda": "/connect/dc-ocfo/dev/lambda/ocfo-prompts/arn",
    },
    queue_params={
        "BasicQueue": "/connect/dc-ocfo/dev/queue/basic",
    },
    extra_modules={
        "SMS-Module": sms_module_json,
    },
)
```

---

### `queues_stack.py`

**Purpose**: Deploys contact queues and routing profiles.

**Resources Created**:

- Contact queues (based on `queue_whitelist` in project profile)
- Routing profiles (if configured)
- Queue associations with hours of operation

**SSM Parameters Published**:

- `/connect/{project}/{environment}/queue/{queue-name}` (ARN)
- `/connect/{project}/{environment}/queue/{queue-name}/id` (ID)

---

### `hours_stack.py`

**Purpose**: Deploys hours of operation.

**Resources Created**:

- Hours of operation configurations (based on `hours_whitelist` in project profile)
- Time zone configurations
- Day/time schedules

**SSM Parameters Published**:

- `/connect/{project}/{environment}/hours/{hours-name}` (ID)

---

### `lex_stack.py` (if exists)

**Purpose**: Deploys Lex V2 bots and aliases.

**Resources Created**:

- Lex V2 bots (from `lex_bots/` directory exports)
- Bot aliases (based on `lex_alias_whitelist` in project profile)
- Bot locale configurations

**SSM Parameters Published**:

- `/connect/{project}/{environment}/lex/{bot-name}/alias` (alias ARN)

---

### `bedrock_kb_stack.py`

**Purpose**: Deploys Bedrock knowledge bases for FAQ functionality.

**Resources Created**:

- Bedrock knowledge bases (from `DomainResources.knowledge_bases`)
- Data source configurations (S3)
- Vector store configurations
- Knowledge base associations with Lex bots

**SSM Parameters Published**:

- `/connect/{project}/{environment}/knowledge-base/{kb-slug}/arn`

---

### `dynamodb_stack.py`

**Purpose**: Deploys DynamoDB tables for Lambda functions.

**Resources Created**:

- FAQ content table (for FAQ content retrieval Lambda)
- VIP table (for VIP check Lambda)
- Other tables as needed

**SSM Parameters Published**:

- `/connect/{project}/{environment}/dynamodb/{table-name}/name`
- `/connect/{project}/{environment}/dynamodb/{table-name}/arn`

---

### `pipeline_stack.py`

**Purpose**: Creates CI/CD pipeline for automated deployments.

**Resources Created**:

1. **CodePipeline**: AWS CodePipeline for CI/CD
2. **CodeBuild Synth Step**: Synthesizes CDK app
3. **Deploy Stage**: Adds deployment stage
4. **Artifacts Bucket**: S3 bucket for pipeline artifacts
5. **Service-Linked Roles**: Ensures CodeBuild SLR exists

**Key Features**:

- **GitHub Integration**: Uses CodeStar Connections for GitHub source
- **Environment Variables**: Propagates environment variables to synth step
- **KMS Support**: Conditionally propagates KMS ARNs when enabled
- **Artifact Bucket Management**: Publishes bucket name to SSM for cleanup scripts

**Pipeline Flow**:

```
GitHub Source
    ↓
Synth Step (CodeBuild)
    ├── Install dependencies
    ├── CDK synth
    └── Output CloudFormation templates
    ↓
Deploy Stage
    └── Deploy all stacks
```

**SSM Parameters Published**:

- `/connect/{project}/{environment}/pipeline/artifacts-bucket`

**Usage Example**:
```python
pipeline_stack = PipelineStack(
    app,
    "PipelineStack",
    project="dc-ocfo",
    environment_name="dev",
    project_profile=project_profile,
    stack_name_prefix="dc-ocfo-dev",
    domain="oft",
    code_connection_arn="arn:aws:codestar-connections:...",
    repository_full_name="org/repo",
    branch_name="main",
    use_kms=True,
    retain_connect_instance=False,
    s3_kms_key_arn="arn:aws:kms:...",
    default_kms_key_arn="arn:aws:kms:...",
)
```

---

### `deploy_stage.py`

**Purpose**: Deployment stage that orchestrates all stacks in the correct order.

**Stack Dependencies**:

```
CoreStack (no dependencies)
    ↓
LambdaStack, DynamoDBStack, QueuesStack, HoursStack, LexStack, BedrockKBStack (depend on CoreStack)
    ↓
ModulesStack (depends on CoreStack, LambdaStack)
    ↓
ContactFlowsStack (depends on CoreStack, LambdaStack, ModulesStack, QueuesStack, HoursStack, LexStack)
    ↓
ExternalRefsStack (depends on all other stacks)
    ↓
InQueueFlowStack (depends on CoreStack, QueuesStack)
```

**Key Features**:

- **Dependency Management**: Ensures stacks are deployed in correct order
- **Resource Passing**: Passes SSM parameter names between stacks
- **Feature Flags**: Uses `FlowFeatureSet` to conditionally deploy flows
- **Domain Resources**: Loads domain-specific resources from `config.domain_resources`

**Usage Example**:
```python
deploy_stage = DeployStage(
    app,
    "DeployStage",
    project="dc-ocfo",
    environment_name="dev",
    stack_name_prefix="dc-ocfo-dev",
    domain="oft",
    project_profile=project_profile,
    use_kms=True,
    retain_connect_instance=False,
    s3_kms_key_arn="arn:aws:kms:...",
    default_kms_key_arn="arn:aws:kms:...",
)
```

---

### `external_refs_stack.py`

**Purpose**: Manages external resource references and cross-stack SSM parameters.

**Resources Created**:

- SSM parameters for external resources
- Cross-stack references
- Legacy ARN mappings

---

### `inqueue_flow_stack.py`

**Purpose**: Deploys the in-queue contact flow.

**Resources Created**:

- In-queue contact flow (assigned to queues)

---

## Stack Dependencies

Stacks have explicit dependencies to ensure correct deployment order:

```python
# In DeployStage
lambda_stack = LambdaStack(...)
modules_stack = ModulesStack(...)
modules_stack.add_dependency(lambda_stack)  # Modules need Lambda ARNs

flows_stack = ContactFlowsStack(...)
flows_stack.add_dependency(modules_stack)  # Flows need module ARNs
flows_stack.add_dependency(lambda_stack)   # Flows need Lambda ARNs
```

## SSM Parameter Naming Convention

All stacks publish SSM parameters using a consistent naming pattern:

```
/connect/{project}/{environment}/{resource-type}/{resource-name}/{attribute}
```

Examples:
- `/connect/dc-ocfo/dev/instance/arn`
- `/connect/dc-ocfo/dev/lambda/faq-content/arn`
- `/connect/dc-ocfo/dev/queue/basic`
- `/connect/dc-ocfo/dev/flow/main`
- `/connect/dc-ocfo/dev/module/broadcast`
- `/connect/dc-ocfo/dev/hours/ccu`
- `/connect/dc-ocfo/dev/lex/main-menu/alias`

## Environment Variables

Stacks use environment variables for configuration:

- `VPC_ID`: VPC ID for Lambda VPC deployment
- `SUBNET_TYPE`: Subnet type (PRIVATE_WITH_EGRESS, PRIVATE_ISOLATED)
- `DDB_ENDPOINT`: DynamoDB VPC endpoint URL
- `S3_ENDPOINT`: S3 VPC endpoint URL
- `USE_KMS`: Enable KMS encryption ("true" or "false")
- `RETAIN_CONNECT_INSTANCE`: Retain Connect instance on deletion ("true" or "false")
- `EXISTING_CONNECT_INSTANCE_ID`: Reuse existing instance
- `EXISTING_CONNECT_INSTANCE_ARN`: Reuse existing instance (alternative)
- `SAML_METADATA_DOCUMENT_{INSTANCE_IDENTIFIER}`: SAML metadata XML
- `CREATE_TEST_USER_{INSTANCE_IDENTIFIER}`: Create test IAM user ("true" or "false")
- `SKIP_DOCKER_BUNDLING`: Skip Docker for Lambda bundling ("1", "true", "yes")

## Best Practices

1. **Use Project Profiles**: Always use `ProjectProfile` to control what gets deployed
2. **SSM Parameter References**: Use SSM parameters instead of hardcoded ARNs
3. **Stack Dependencies**: Explicitly define dependencies between stacks
4. **Feature Flags**: Use `FlowFeatureSet` to conditionally deploy flows
5. **Resource Naming**: Follow consistent naming conventions for resources
6. **Error Handling**: Handle missing resources gracefully (optional parameters)

## Troubleshooting

### Stack Deployment Failures

- Check CloudFormation events for specific error messages
- Verify SSM parameters exist before stacks that depend on them
- Check IAM permissions for resource creation
- Verify VPC/subnet configuration if using VPC

### Missing SSM Parameters

- Ensure stacks are deployed in correct order
- Check that parameter names match between stacks
- Verify parameter paths follow naming convention

### Connect Instance Issues

- Check if instance already exists (may need to reuse)
- Verify SAML configuration if using SAML SSO
- Check service-linked role creation

## Related Documentation

- See `../config/README.md` for project profiles and domain resources
- See `../flows/README.md` for flow processing pipeline
- See AWS CDK documentation for stack patterns
- See Amazon Connect documentation for resource limits and constraints

