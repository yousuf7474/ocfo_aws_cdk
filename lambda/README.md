# Lambda Functions

This directory contains all AWS Lambda function source code used by the Amazon Connect contact center infrastructure. Each Lambda function is deployed as part of the `LambdaStack` and is invoked synchronously from contact flows to provide dynamic functionality.

## Directory Structure

```
lambda/
├── _samples/                    # Sample/template Lambda functions
│   └── hello/                   # Hello world template
├── ad_integration_api/          # Active Directory/Oomnitza integration
├── connect-qic-dynamic-agent/   # Query Intent Classification agent
├── faq_content_retrieval/      # FAQ content retrieval from DynamoDB/S3
├── ocfo-prompts-lambda/         # Dynamic greeting prompts
├── service_linked_role_manager/ # Custom resource for SLR management
├── vip-check-lambda/            # VIP status validation
└── zendesk-ticket-status-check-lambda/  # Zendesk ticket status queries
```

## Lambda Functions Overview

### FAQ Content Retrieval (`faq_content_retrieval`)

**Purpose**: Retrieves FAQ content from DynamoDB and S3 before invoking Lex FAQ bot.

**Used By**: 
- OCFO-CCU-MainFlow

**Invocation Pattern**: Synchronous invocation from contact flow

**Key Features**:
- Resolves DynamoDB table name from SSM Parameter Store
- Scans DynamoDB table for FAQ content
- Fetches test objects from S3 for validation
- Returns diagnostic information for troubleshooting

**Environment Variables**:
- `TABLE_NAME_PARAM` - SSM parameter name containing DynamoDB table name
- `DDB_ENDPOINT` - DynamoDB VPC endpoint (if using VPC)
- `S3_ENDPOINT` - S3 VPC endpoint (if using VPC)

**Dependencies**: 
- `boto3==1.34.158`
- `botocore==1.34.158`

**IAM Permissions**:
- DynamoDB: `BatchGetItem`, `GetItem`, `Query`, `Scan`, `BatchWriteItem`, `PutItem`, `UpdateItem`, `DeleteItem`
- S3: Read access (via IAM role)
- SSM: `GetParameter` for table name resolution

**Timeout**: 15 seconds

---

### AD Integration API (`ad_integration_api`)

**Purpose**: Integrates with Oomnitza/Active Directory for user authentication, account management, and password operations.

**Used By**: 
- Service Desk Self-Service flows
- User Authentication flows

**Invocation Pattern**: Synchronous invocation with operation parameter

**Supported Operations**:

1. **`checkStatus`** - Checks user account status (enabled, expired, locked)
   - Parameters: `customerUserId` (username, email, employee ID, or phone), `checks` (optional list of checks to perform)
   - Returns: `enabled`, `expired`, `locked` boolean flags

2. **`unlockAccount`** - Unlocks a locked user account
   - Parameters: `customerUserId`
   - Returns: `success` boolean, `detail` message

3. **`resetPassword`** - Resets user password and sends temporary password via SMS
   - Parameters: `customerUserId`, `phoneNumber` (for SMS delivery)
   - Returns: `success` boolean, `detail` message
   - Sends SMS via SNS with temporary password

4. **`lookupPhone`** - Looks up phone number for a user
   - Parameters: `customerUserId`
   - Returns: `success` boolean, `phoneNumber` (E.164 format)

5. **`sendVerificationCode`** - Sends verification code via SMS
   - Parameters: `phoneNumber`, `length` (optional, default 4)
   - Returns: `success` boolean, `code` (verification code), `detail` message

6. **`verifyCode`** - Verifies a provided code against expected code
   - Parameters: `code`, `expectedCode`
   - Returns: `success` boolean, `detail` message

**Key Features**:
- Flexible user lookup by username, email, employee ID, or phone number
- Phone number normalization to E.164 format
- SMS integration via SNS for password resets and verification codes
- Configurable HTTP timeout and country code defaults
- Robust error handling and logging

**Environment Variables**:
- `OOMNITZA_DOMAIN` - Base URL for Oomnitza API (e.g., `https://example.oomnitza.com`)
- `OOMNITZA_API_TOKEN` - API token for Authorization2 header
- `OOMNITZA_CHECK_STATUS_PATH` - API path for status check (default: `api/v3/users`)
- `OOMNITZA_UNLOCK_ACCOUNT_PATH` - API path template for unlock (default: `api/v3/users/{userId}/unlock`)
- `OOMNITZA_RESET_PASSWORD_PATH` - API path template for password reset (default: `api/v3/users/{userId}/reset_password`)
- `OOMNITZA_LOOKUP_PHONE_PATH` - API path for phone lookup (default: `api/v3/users`)
- `HTTP_TIMEOUT_SECONDS` - HTTP request timeout (default: 8 seconds)
- `DEFAULT_COUNTRY_CODE` - Default country code for phone normalization (default: `+1`)

**Dependencies**: 
- `boto3==1.34.158`
- `botocore==1.34.158`
- Standard library: `urllib`, `json`, `hashlib`

**IAM Permissions**:
- SNS: `Publish` (for SMS delivery)
- CloudWatch Logs: Write access (via managed policy)

**Timeout**: 30 seconds

**Architecture**:
- `OomnitzaApiClient`: Minimal REST client for Oomnitza APIs using Authorization2 header
- `AdIntegrationService`: Business logic layer for account operations
- Lambda handler: Parses Amazon Connect events and returns Connect-friendly JSON responses

---

### VIP Check Lambda (`vip-check-lambda`)

**Purpose**: Validates VIP status for call routing by checking caller phone number against DynamoDB.

**Used By**: 
- OCFO-OCIO-Service-Desk-Flow

**Invocation Pattern**: Synchronous invocation from contact flow

**Key Features**:
- Resolves DynamoDB table name from SSM Parameter Store
- Checks caller phone number against VIP database
- Returns VIP status for routing decisions

**Environment Variables**:
- `TABLE_NAME_PARAM` - SSM parameter name containing DynamoDB table name
- `DDB_ENDPOINT` - DynamoDB VPC endpoint (if using VPC)
- `S3_ENDPOINT` - S3 VPC endpoint (if using VPC)

**Dependencies**: 
- `boto3==1.34.158`
- `botocore==1.34.158`

**IAM Permissions**:
- DynamoDB: `BatchGetItem`, `GetItem`, `Query`, `Scan`, `BatchWriteItem`, `PutItem`, `UpdateItem`, `DeleteItem`
- SSM: `GetParameter` for table name resolution

**Timeout**: 15 seconds

---

### Zendesk Ticket Status Check (`zendesk-ticket-status-check-lambda`)

**Purpose**: Queries Zendesk API for ticket status information.

**Used By**: 
- OCFO-OCIO-SD-SelfService-StatusCheck

**Invocation Pattern**: Synchronous invocation with ticket ID parameter

**Key Features**:
- Queries Zendesk API for ticket status
- Returns ticket information for self-service inquiries

**Environment Variables**:
- Zendesk API credentials (configured via environment variables or Secrets Manager)

**Dependencies**: 
- `boto3==1.34.158`
- `botocore==1.34.158`

**IAM Permissions**:
- CloudWatch Logs: Write access (via managed policy)
- Secrets Manager: Read access (if using Secrets Manager for credentials)

**Timeout**: 15 seconds

---

### Connect QIC Dynamic Agent (`connect-qic-dynamic-agent`)

**Purpose**: Classifies customer intent for dynamic routing (Query Intent Classification).

**Used By**: 
- OCFO-OCIO-Service-Desk-Flow
- OCFO-DIFS-Flow
- OCFO-CCU-MainFlow

**Invocation Pattern**: Synchronous invocation for intent classification

**Key Features**:
- Analyzes customer input to determine intent
- Returns classification results for routing decisions

**Dependencies**: 
- `boto3==1.34.158`
- `botocore==1.34.158`

**IAM Permissions**:
- CloudWatch Logs: Write access (via managed policy)

**Timeout**: 15 seconds

---

### OCFO Prompts Lambda (`ocfo-prompts-lambda`)

**Purpose**: Retrieves dynamic greeting prompts based on contact flow context.

**Used By**: 
- GreetingModule (used by multiple contact flows)

**Invocation Pattern**: Synchronous invocation with ALIAS and ContactFlowName attributes

**Input Parameters** (via LambdaInvocationAttributes):
- `ALIAS` - Contact flow alias (from `$.Attributes.ALIAS`)
- `ContactFlowName` - Name of the current contact flow (from `$.Attributes.ContactFlowName`)

**Output**:
- `promptGreetingEnglish` - English greeting prompt text
- `promptGreetingSpanish` - Spanish greeting prompt text

**Key Features**:
- Context-aware greeting generation based on flow name and alias
- Multi-language support (English/Spanish)
- Simple echo-based implementation (can be extended for database lookups)

**Dependencies**: 
- None (standard library only)

**IAM Permissions**:
- CloudWatch Logs: Write access (via managed policy)

**Timeout**: 15 seconds

---

### Service Linked Role Manager (`service_linked_role_manager`)

**Purpose**: Custom resource Lambda for managing AWS service-linked roles.

**Used By**: 
- PipelineStack (for CodeBuild and Lex V2 service-linked roles)

**Invocation Pattern**: CloudFormation custom resource invocation

**Key Features**:
- Creates service-linked roles if they don't exist
- Updates role descriptions if changed
- Retains roles on stack deletion (no-op on Delete)
- Handles AWS partition-specific exceptions

**Operations**:
- `Create` - Ensures service-linked role exists
- `Update` - Updates role description if changed
- `Delete` - No-op (role is retained for reuse)

**Input Parameters** (via ResourceProperties):
- `RoleName` - Name of the service-linked role
- `ServiceName` - AWS service name (e.g., `codebuild.amazonaws.com`)
- `CustomSuffix` - Optional custom suffix for role name
- `Description` - Optional role description (max 1000 characters)

**Output**:
- `RoleArn` - ARN of the service-linked role
- `RoleName` - Name of the service-linked role

**Dependencies**: 
- `boto3` (standard Lambda runtime)

**IAM Permissions**:
- IAM: `GetRole`, `CreateServiceLinkedRole`, `UpdateRoleDescription`
- CloudWatch Logs: Write access (via managed policy)

**Timeout**: N/A (custom resource)

---

### Lex KB Linker (`lex_kb_linker`)

**Purpose**: Custom resource Lambda that links Lex V2 bot intents to Bedrock knowledge bases.

**Used By**: 
- BedrockKBStack (as CloudFormation custom resource)

**Invocation Pattern**: CloudFormation custom resource invocation

**Key Features**:
- Links Lex bot intents to Bedrock knowledge bases
- Updates QnA intent configuration with knowledge base ARN
- Supports multiple locales and intents per bot
- Handles bot version management (DRAFT)

**Input Parameters** (via ResourceProperties):
- `BotId` - Lex bot ID
- `LocaleUpdates` - List of locale configurations, each containing:
  - `LocaleId` - Locale identifier (e.g., "en_US")
  - `Intents` - List of intent configurations, each containing:
    - `IntentName` - Name of the intent to update
    - `KnowledgeBaseArn` - ARN of Bedrock knowledge base
    - `ModelArn` - Optional ARN of embedding model

**Operations**:
- `Create` - Links knowledge bases to bot intents
- `Update` - Updates knowledge base associations
- `Delete` - No-op (knowledge base links are retained)

**Dependencies**: 
- `boto3` (standard Lambda runtime)

**IAM Permissions**:
- Lex V2: `ListIntents`, `DescribeIntent`, `UpdateIntent`
- CloudWatch Logs: Write access (via managed policy)

**Timeout**: N/A (custom resource)

---

### Call Recording Controls (`dc-ocfo-callrecording-controls-*`)

**Purpose**: Controls call recording for Amazon Connect contacts (start, stop, pause, resume).

**Used By**: 
- Contact flows requiring dynamic recording control

**Invocation Pattern**: Synchronous invocation with operation parameter

**Supported Operations**:

1. **`START`** - Starts recording for a contact
   - Parameters: `operation`, `initialContactId`, `voiceRecordingTrack` (optional)
   - Starts recording with specified track (BOTH, CUSTOMER, AGENT)

2. **`STOP`** - Stops recording for a contact
   - Parameters: `operation`, `initialContactId`
   - Stops active recording

3. **`PAUSE`** - Pauses recording for a contact
   - Parameters: `operation`, `initialContactId`
   - Suspends recording temporarily

4. **`RESUME`** - Resumes paused recording
   - Parameters: `operation`, `initialContactId`
   - Resumes suspended recording

**Key Features**:
- Dynamic recording control during call flow
- Supports different voice recording tracks
- Error handling and status reporting

**Environment Variables**:
- `REGION_ID` - AWS region for Connect API
- `INSTANCE_ID` - Amazon Connect instance ID

**Dependencies**: 
- `boto3` (standard Lambda runtime)

**IAM Permissions**:
- Connect: `StartContactRecording`, `StopContactRecording`, `SuspendContactRecording`, `ResumeContactRecording`
- CloudWatch Logs: Write access (via managed policy)

**Timeout**: 15 seconds

---

### Additional Legacy/Test Functions

The following Lambda function directories exist but may not be actively deployed:

- **`dc-ocfo-zendesk-ticket-creation-lambda-test-*`**: Test version of Zendesk ticket creation
- **`DCSendSMS-MultipleInstances-*`**: SMS sending function for multiple Connect instances
- **`ocfo-phone-number-validation-*`**: Phone number validation functions (2 versions)
- **`ocfo-dc-cdk-dev-dc-ocfo-dev-zendesk-ticket-status-check-lambda-*`**: Legacy version of Zendesk status check
- **`sc-ocfo-dev-vip-check-lambda-*`**: Legacy version of VIP check function

These functions may be:
- Legacy versions kept for reference
- Test/development versions
- Functions not yet integrated into the main deployment pipeline

**Note**: Only functions listed in `LambdaStack.enabled_lambda_names` or discovered via flow inventory are deployed. Legacy/test functions are not automatically deployed unless explicitly included.

---

## Common Configuration

All Lambda functions share the following configuration when deployed:

### Runtime
- **Python 3.11** - All functions use Python 3.11 runtime

### Deployment Options
- **Docker Bundling**: Uses `aws-lambda-python-alpha` for dependency management (default)
- **Skip Docker**: Can use `SKIP_DOCKER_BUNDLING=1` environment variable to use direct asset bundling

### VPC Configuration
- **Optional VPC Deployment**: Functions can be deployed in VPC for private network access
- **VPC ID**: Configured via `VPC_ID` or `VpcId` environment variable
- **Subnet Type**: Configurable via `SUBNET_TYPE` environment variable:
  - `PRIVATE_WITH_EGRESS` (default) - Private subnets with NAT gateway
  - `PRIVATE_ISOLATED` or `ISOLATED` - Isolated private subnets
- **VPC Endpoints**: When deployed in VPC, configure endpoints:
  - `DDB_ENDPOINT` - DynamoDB VPC endpoint URL
  - `S3_ENDPOINT` - S3 VPC endpoint URL

### Security
- **KMS Encryption**: Environment variables encrypted using customer-managed KMS key (when `use_kms=True`)
- **IAM Roles**: Least-privilege IAM roles with minimal required permissions
- **Connect Permissions**: All functions have resource-based permissions scoped to the Connect instance ARN

### Logging
- **CloudWatch Logs**: All functions have dedicated log groups
- **Retention**: 1-year retention policy
- **Removal Policy**: RETAIN (prevents deletion hangs)

### SSM Parameters
All Lambda ARNs are published to SSM Parameter Store under:
```
/connect/{project}/{environment}/lambda/{function-name}/arn
```

Example:
- `/connect/dc-ocfo/dev/lambda/faq-content/arn`
- `/connect/dc-ocfo/dev/lambda/ad-integration/arn`
- `/connect/dc-ocfo/dev/lambda/vip-check/arn`
- `/connect/dc-ocfo/dev/lambda/zendesk-status/arn`
- `/connect/dc-ocfo/dev/lambda/ocfo-prompts/arn`
- `/connect/dc-ocfo/dev/lambda/qic-dynamic-agent/arn`

## Development

### Local Testing

Each Lambda function can be tested locally using the AWS SAM CLI or by invoking the handler directly:

```python
# Example test event for AD Integration API
event = {
    "Details": {
        "ContactData": {
            "CustomerEndpoint": {
                "Address": "+1234567890"
            },
            "Attributes": {}
        },
        "Parameters": {
            "operation": "checkStatus",
            "customerUserId": "user@example.com"
        }
    }
}

# Invoke handler
from app import lambda_handler
result = lambda_handler(event, None)
print(result)
```

### Adding a New Lambda Function

1. Create a new directory under `lambda/` with your function name
2. Add `app.py` with a `lambda_handler(event, context)` function
3. Add `requirements.txt` if external dependencies are needed
4. Update `infra/stacks/lambda_stack.py` to include the new function
5. Add SSM parameter publication for the function ARN
6. Update contact flows to reference the new Lambda via SSM parameter

### Function Naming Convention

Functions follow the pattern: `{project}-{environment}-{function-name}`

Examples:
- `dc-ocfo-dev-faq-content-retrieval-function`
- `dc-ocfo-dev-ad-integration-api`
- `dc-ocfo-dev-vip-check-lambda`

## Troubleshooting

### Common Issues

1. **Timeout Errors**: Increase timeout in `lambda_stack.py` if function exceeds current limit
2. **VPC Connectivity**: Ensure VPC endpoints are configured if function is in VPC
3. **Permission Errors**: Check IAM role permissions and Connect invocation permissions
4. **SSM Parameter Not Found**: Verify parameter name matches deployment configuration

### Logging

All Lambda functions log to CloudWatch Logs. Check log groups:
```
/aws/lambda/{project}-{environment}-{function-name}
```

### Debugging Tips

- Enable verbose logging in function code
- Check CloudWatch Logs Insights for querying logs
- Verify SSM parameters are correctly resolved in contact flows
- Test Lambda function directly via AWS Console or CLI before invoking from contact flow

## How Lambda Functions Are Used in Contact Flows

### Integration Pattern

Lambda functions are invoked synchronously from contact flows using the "Invoke AWS Lambda function" action. The flow processing pipeline (`infra/flows/`) automatically replaces hardcoded Lambda ARNs with SSM dynamic references.

### Flow Integration Example

```json
{
  "Type": "InvokeLambdaFunction",
  "Parameters": {
    "LambdaFunctionARN": "{{resolve:ssm:/connect/dc-ocfo/dev/lambda/faq-content/arn}}",
    "LambdaFunctionInputAttributes": {
      "CustomerName": "{{ $.Attributes.CustomerName }}"
    }
  }
}
```

### SSM Parameter References

All Lambda ARNs are published to SSM Parameter Store under:
```
/connect/{project}/{environment}/lambda/{function-name}/arn
```

The flow processing pipeline automatically replaces hardcoded ARNs in flow templates with these SSM references, enabling:
- **Multi-environment deployments**: Same templates work across dev/staging/prod
- **Dynamic resolution**: ARNs resolved at runtime
- **Easy updates**: Update Lambda without modifying flows

### Lambda Function Discovery

The infrastructure automatically discovers Lambda functions referenced in flows using `infra/utils/flow_inventory.py`:

1. Scans all flow JSON files in `connect_flows/`
2. Extracts Lambda function names from `LambdaFunctionARN` fields
3. Normalizes function names (strips project/environment prefixes)
4. Includes discovered functions in `LambdaStack` deployment

### Function Deployment

Functions are deployed via `infra/stacks/lambda_stack.py`:

- **Enabled Functions**: Controlled by `ProjectProfile.lambda_whitelist`
- **Core Functions**: Always deployed (`faq-content-retrieval-function`, `ocfo-prompts-lambda`)
- **Optional Functions**: Deployed based on project profile configuration
- **Additional Functions**: Automatically discovered from flow references

### Function Usage by Domain

#### OFT Domain (CCU + Unclaimed Property)
- **`faq-content-retrieval-function`**: Used in CCU main flow for FAQ content
- **`ocfo-prompts-lambda`**: Used in greeting modules for dynamic prompts
- **`connect-qic-dynamic-agent`**: Used for intent classification

#### OFOS Domain (DIFS)
- **`faq-content-retrieval-function`**: Used for FAQ content retrieval
- **`ocfo-prompts-lambda`**: Used in greeting modules
- **`connect-qic-dynamic-agent`**: Used for DIFS intent classification

#### OCIO Domain (Service Desk)
- **`faq-content-retrieval-function`**: Used for FAQ content
- **`ocfo-prompts-lambda`**: Used in greeting modules
- **`connect-qic-dynamic-agent`**: Used for Service Desk intent classification
- **`vip-check-lambda`**: Used in Service Desk main flow for VIP routing
- **`zendesk-ticket-status-check-lambda`**: Used in self-service status check flow
- **`ad-integration-api`**: Used in self-service flows for account operations

### Lambda Function Invocation Flow

```
Contact Flow
    ↓
[Invoke Lambda Function Action]
    ↓
Lambda Function (synchronous)
    ↓
[Process Request]
    ↓
[Return Response]
    ↓
Contact Flow (uses response in next action)
```

### Response Format

Lambda functions must return responses in Connect-compatible format:

```python
{
    "statusCode": 200,
    "message": "Success",
    "data": {
        # Function-specific response data
    }
}
```

### Error Handling

Contact flows handle Lambda errors via:
- **Error branches**: Configured in flow to handle Lambda errors
- **Timeout handling**: Flows can timeout Lambda invocations
- **Fallback actions**: Default actions when Lambda fails

### Monitoring and Debugging

- **CloudWatch Logs**: All functions log to `/aws/lambda/{function-name}`
- **CloudWatch Metrics**: Function invocations, errors, duration
- **X-Ray Tracing**: Optional distributed tracing (if enabled)
- **SSM Parameters**: Function ARNs published for flow reference

## References

- [AWS Lambda Documentation](https://docs.aws.amazon.com/lambda/)
- [Amazon Connect Lambda Integration](https://docs.aws.amazon.com/connect/latest/adminguide/connect-lambda-functions.html)
- [Lambda Python Runtime](https://docs.aws.amazon.com/lambda/latest/dg/lambda-python.html)
- [Flow Processing Pipeline](../infra/flows/README.md)
- [Lambda Stack Deployment](../infra/stacks/README.md#lambda_stackpy)

