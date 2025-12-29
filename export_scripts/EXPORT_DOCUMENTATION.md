# Export Files Documentation

Complete guide to understanding export files, their formats, export processes, CDK contracts, ARN mappings, and Lex bot IDs.

---

## Table of Contents

1. [Overview](#overview)
2. [Export Pipeline Process](#export-pipeline-process)
3. [CDK Contract (manifest.json)](#cdk-contract-manifestjson)
4. [ARN Mapping System](#arn-mapping-system)
5. [Lex Bot IDs](#lex-bot-ids)
6. [Export File Formats](#export-file-formats)
7. [Directory Structure](#directory-structure)
8. [Data Flow](#data-flow)

---

## Overview

The export pipeline (`main.py`) exports AWS resources in a CDK-compatible format. It transforms AWS resource IDs and ARNs into logical names and SSM parameter references, making resources deployable across environments.

### What Gets Exported

1. **Amazon Connect Resources**
   - Contact Flows
   - Contact Flow Modules
   - Queues
   - Prompts (with audio files)
   - Hours of Operation
   - Routing Profiles

2. **Amazon Lex V2 Bots**
   - Bot definitions (intents, slots, locales)
   - Bot configurations

3. **AWS Lambda Functions**
   - Source code
   - Configuration
   - Dependencies (requirements.txt)

4. **DynamoDB Tables**
   - Table schemas
   - Configuration

5. **Bedrock Knowledge Bases**
   - KB configurations
   - S3 data source configurations

6. **VPC Configurations**
   - Lambda function VPC configs
   - Lex bot Lambda VPC configs

7. **IAM Roles**
   - Role policies
   - Trust relationships

---

## Export Pipeline Process

The pipeline (`main.py`) executes scripts in this order:

### Step 1: Export Lex Bots
**Script:** `export_lex_bots_latest.py`

**Process:**
1. Lists all Lex V2 bots in the account
2. For each bot, selects version (prefers version 1, then DRAFT, then latest)
3. Creates export using AWS CLI v2 `lexv2-models create-export`
4. Downloads export ZIP
5. Extracts to `expanded/` directory for readability
6. Saves `Bot.json` containing bot ID (`identifier` field)

**Output:**
- `resources/lexbots/<bot-name>/export.zip` (authoritative)
- `resources/lexbots/<bot-name>/expanded/Bot.json` (contains bot ID)

**Key Data Exported:**
- Bot ID (`identifier` field in `Bot.json`)
- Bot name, version, configuration
- Intents, slots, locales
- Bedrock knowledge base associations
- Lambda code hook references

---

### Step 2: Export Connect Resources (CDK Format)
**Script:** `export_connect_resources_cdk.py`

**Process:**
1. Lists all Connect instances
2. For each instance:
   - Exports hours of operation
   - Exports prompts (with audio files)
   - Exports queues
   - Exports routing profiles
   - Exports contact flow modules
   - Exports contact flows
3. For each resource:
   - Extracts resource ID (UUID) from AWS API
   - Generates logical name from resource name
   - Stores ID → logical name mapping in `_export_map.json`
   - Replaces IDs in content with logical names
   - Tracks dependencies
4. Creates `manifest.json` with deployment order
5. Creates `inventory.json` with resource list
6. Saves raw exports (with IDs) in `raw/` directory

**Output:**
- `resources/connect/instances/<instance-alias>/manifest.json` (CDK contract)
- `resources/connect/instances/<instance-alias>/_export_map.json` (ID mappings)
- `resources/connect/instances/<instance-alias>/inventory.json` (resource inventory)
- `resources/connect/instances/<instance-alias>/flows/<logical-name>.json`
- `resources/connect/instances/<instance-alias>/queues/<logical-name>.json`
- `resources/connect/instances/<instance-alias>/prompts/<logical-name>.json`
- `resources/connect/instances/<instance-alias>/hours_of_operation/<logical-name>.json`
- `resources/connect/instances/<instance-alias>/routing_profiles/<logical-name>.json`
- `resources/connect/instances/<instance-alias>/contact_flow_modules/<logical-name>.json`
- `resources/connect/instances/<instance-alias>/connect_assets/prompts/*.wav` (audio files)
- `resources/connect/instances/<instance-alias>/raw/` (original exports with IDs)

**Key Transformations:**
- **IDs → Logical Names:** All resource IDs replaced with logical names
- **ARNs → Placeholders:** ARNs replaced with CDK references or SSM placeholders
- **Dependencies Tracked:** All referenced resources listed in `dependencies` field

---

### Step 3: Build Lex Bot IAM Mapping
**Script:** `build_lexbot_iam_mapping.py`

**Process:**
1. Scans exported Lex bots
2. Extracts IAM role ARNs from bot configurations
3. Maps bot IDs to IAM roles

**Output:**
- IAM role exports in `resources/iam/`

---

### Step 4: Build Lex Code Hook Mappings
**Script:** `build_lexbot_codehook_mappings.py`

**Process:**
1. Scans Lex bot exports
2. Finds Lambda function ARNs used as code hooks
3. Maps bot IDs to Lambda functions

**Output:**
- `output/lex_code_hook_mappings.json`

**Format:**
```json
{
  "bot_id": {
    "bot_name": "...",
    "code_hooks": [
      {
        "lambda_arn": "arn:aws:lambda:...",
        "lambda_function_name": "...",
        "intent_name": "...",
        "hook_type": "fulfillment"
      }
    ]
  }
}
```

---

### Step 5: Export Lambda Functions
**Script:** `export_lambdas.py`

**Process:**
1. Lists all Lambda functions
2. For each function:
   - Downloads deployment package
   - Extracts source code to `src/` directory
   - Exports configuration to `function.json`
   - Exports associated IAM role

**Output:**
- `resources/lambdas/<function-name>/function.json` (configuration)
- `resources/lambdas/<function-name>/src/` (source code)
- `resources/lambdas/<function-name>/requirements.txt` (generated later)

**Key Data Exported:**
- Function name, runtime, handler
- IAM role ARN
- Environment variables
- VPC configuration
- Lambda layers
- Timeout, memory settings

---

### Step 6: Generate Lambda Requirements
**Script:** `generate_lambda_requirements.py`

**Process:**
1. Scans Lambda source code
2. Analyzes import statements
3. Generates `requirements.txt` with dependencies

**Output:**
- `resources/lambdas/<function-name>/requirements.txt`

---

### Step 7: Export DynamoDB Tables
**Script:** `export_dynamodb_tables.py`

**Process:**
1. Lists all DynamoDB tables
2. Exports table descriptions (schema, configuration)

**Output:**
- `dynamodb_exports/<table-name>.json`

**Key Data Exported:**
- Table name, ARN, ID
- Attribute definitions
- Key schema
- Provisioned throughput
- Global secondary indexes

---

### Step 8: Export Bedrock Knowledge Bases
**Script:** `export_bedrock_kb.py`

**Process:**
1. Lists all Bedrock knowledge bases in the account/region
2. For each knowledge base:
   - Exports KB configuration to `kb.json`
   - Exports S3 data source configuration to `datasource_s3.json`
   - Exports associated IAM role
3. Creates KB-specific directories with logical names

**Output:**
- `resources/bedrock_kb/<kb-name>/kb.json` (KB configuration)
- `resources/bedrock_kb/<kb-name>/datasource_s3.json` (S3 data source config)
- Associated IAM roles in `resources/iam/`

**Key Data Exported:**
- KB name, ID, ARN
- Embedding model ARN
- Vector store configuration (OpenSearch Serverless, RDS, Pinecone)
- S3 bucket and prefix configuration
- Chunking strategy
- IAM role references

---

### Step 9: Export VPC Configurations
**Script:** `export_vpc_configs.py`

**Process:**
1. Lists all Lambda functions
2. For each Lambda function:
   - Checks for VPC configuration
   - Extracts VPC ID, subnet IDs, security group IDs
3. Lists all Lex V2 bots
4. For each Lex bot:
   - Finds Lambda functions used as code hooks
   - Checks VPC configuration for those Lambda functions
5. Generates summary of all unique VPC IDs

**Output:**
- `resources/vpc_configs/lambda_vpc_configs.json` (all Lambda VPC configs)
- `resources/vpc_configs/lex_lambda_vpc_configs.json` (Lex bot Lambda VPC configs)
- `resources/vpc_configs/all_vpc_ids.json` (summary of unique VPC IDs)

**Key Data Exported:**
- Lambda function names with VPC configurations
- VPC IDs, subnet IDs, security group IDs
- Lex bot associations for Lambda functions in VPCs
- Complete list of unique VPC IDs used

---

### Step 10: Export QIC Configurations
**Script:** `export_qic.py`

**Process:**
1. Exports Amazon Q in Connect configurations

**Output:**
- QIC configuration files

---

### Step 10: Build Flow/Module/Lex/KB Mappings
**Script:** `build_flow_module_mappings.py`

**Process:**
1. Scans Connect resource exports
2. Extracts Lex bot references from flow/module content
3. Extracts Lambda ARNs from flow/module content
4. Extracts Bedrock KB references
5. Maps bot IDs to bot names using Lex bot exports
6. Builds comprehensive mapping

**Output:**
- `output/flow_module_lex_bedrock_mappings.json`

**Key Data:**
- All flows/modules with their ARNs
- Lex bot references (by bot ID)
- Lambda ARNs used
- Bedrock KB references
- DynamoDB table references

---

### Step 12: Generate ARN → SSM Mappings
**Script:** `generate_ssm_arn_mappings.py`

**Process:**
1. Reads `flow_module_lex_bedrock_mappings.json`
2. Extracts all ARNs from flows, modules, queues, prompts, hours
3. Extracts Lex bot alias ARNs
4. Extracts Lambda ARNs
5. Extracts Bedrock KB ARNs
6. Generates SSM parameter paths for each ARN
7. Creates ARN → SSM path mapping

**Output:**
- `output/arn_ssm_mappings.json`

**SSM Path Generation Rules:**
- Environment name from Connect instance alias
- Resource type (contact_flows, lex, lambdas, etc.)
- Resource name (slugified for SSM compatibility)
- Pattern: `/connect/<env>/<resource-type>/<resource-name>/arn`

---

### Step 12: Replace ARNs with SSM References
**Script:** `replace_arns_with_ssm.py`

**Process:**
1. Copies flow/module exports to replacement directory
2. Reads `arn_ssm_mappings.json`
3. Replaces ARNs in flow/module content with SSM dynamic references
4. Format: `{{resolve:ssm:/connect/.../arn}}`

**Output:**
- `flow_modules_queues_hoo_prompts_exports_replaced/<instance-alias>/` (with SSM references)

---

### Step 14: Validate IAM Exports
**Script:** `validate_iam_exports.py`

**Process:**
1. Validates IAM role exports
2. Checks for missing policies
3. Verifies trust relationships

---

## CDK Contract (manifest.json)

**Location:** `resources/connect/instances/<instance-alias>/manifest.json`

**Purpose:** Defines the deployment contract between exports and CDK. This is the **core contract** that CDK uses to deploy resources.

### Structure

```json
{
  "exportVersion": "1.0",
  "source": {
    "connectInstance": {
      "instanceAlias": "otr-aws-test",
      "instanceArn": "arn:aws:connect:us-east-1:647132523552:instance/8ea6801f-6fb0-4a02-8642-0fbddcd618b8",
      "region": "us-east-1"
    },
    "exportedAt": "2025-12-18T16:51:04.996918+00:00"
  },
  "target": {
    "connectInstanceRef": {
      "Ref": "ConnectInstanceArn",
      "name": "otr-aws-test"
    }
  },
  "deployOrder": [
    "hours",
    "prompts",
    "queues",
    "routing_profiles",
    "modules",
    "flows"
  ],
  "validation": {
    "failOnUnresolvedRefs": true,
    "failOnMissingTimeoutTransitions": true
  }
}
```

### Field Descriptions

#### `exportVersion`
- **Type:** String
- **Value:** `"1.0"`
- **Purpose:** Version of the export format

#### `source.connectInstance`
- **Purpose:** Metadata about the source Connect instance
- **Fields:**
  - `instanceAlias`: Connect instance alias (e.g., `"otr-aws-test"`)
  - `instanceArn`: Full ARN of the source instance
  - `region`: AWS region

#### `source.exportedAt`
- **Type:** ISO 8601 timestamp
- **Purpose:** When the export was created

#### `target.connectInstanceRef`
- **Purpose:** CDK reference placeholder for target instance
- **Fields:**
  - `Ref`: CDK intrinsic function reference (`"ConnectInstanceArn"`)
  - `name`: Logical name for the instance (used by CDK)

#### `deployOrder`
- **Type:** Array of strings
- **Purpose:** **Critical** - Defines the order in which resources must be deployed
- **Order:**
  1. `"hours"` - Hours of Operation (no dependencies)
  2. `"prompts"` - Prompts (no dependencies)
  3. `"queues"` - Queues (may reference hours/prompts)
  4. `"routing_profiles"` - Routing Profiles (depend on queues)
  5. `"modules"` - Contact Flow Modules (may reference queues/prompts/hours)
  6. `"flows"` - Contact Flows (depend on modules/queues/prompts/hours)

**Why This Order Matters:**
- Resources are created in this sequence
- Dependencies are created before dependents
- CDK reads this to determine creation order

#### `validation`
- **Purpose:** Validation rules for deployment
- **Fields:**
  - `failOnUnresolvedRefs`: If `true`, CDK fails if logical names can't be resolved
  - `failOnMissingTimeoutTransitions`: If `true`, CDK fails if flows have missing timeout transitions

### How CDK Uses the Contract

1. **Reads `deployOrder`:**
   - Creates resources in the specified sequence
   - Ensures dependencies exist before creating dependents

2. **Resolves `target.connectInstanceRef`:**
   - Maps `Ref: "ConnectInstanceArn"` to actual CDK stack parameter
   - Uses `name` field for logical naming

3. **Validates References:**
   - Checks that all logical names in flows/modules can be resolved
   - Verifies resources exist before they're referenced

4. **Validates Flow Rules:**
   - Checks for missing timeout transitions
   - Validates flow structure

### Example CDK Usage

```python
# CDK stack reads manifest.json
manifest = load_manifest("resources/connect/instances/otr-aws-test/manifest.json")

# Creates resources in deployOrder sequence
for resource_type in manifest["deployOrder"]:
    create_resources(resource_type)  # hours → prompts → queues → ...

# Resolves references
connect_instance_arn = stack.get_parameter(manifest["target"]["connectInstanceRef"]["Ref"])
```

---

## ARN Mapping System

### Overview

The ARN mapping system converts AWS resource ARNs into SSM parameter paths, enabling dynamic references that work across environments.

### Mapping File

**Location:** `output/arn_ssm_mappings.json`

**Format:**
```json
{
  "generated_at": "2025-12-18T16:52:49.794526+00:00",
  "source": "flow_module_lex_bedrock_mappings.json",
  "arn_to_ssm_parameter": {
    "arn:aws:connect:us-east-1:647132523552:instance/.../contact-flow/e058df27-9926-4644-a9b8-040312168054": "/connect/otr-aws-test/contact_flows/OCFO-Agent-Whisper-Flow/arn",
    "arn:aws:lex:us-east-1:647132523552:bot-alias/CVWBBRAP6T/dev": "/connect/otr-aws-test/lex/OFT-CCU-FAQ-Bot-ocfo-test/aliases/dev/arn",
    "arn:aws:lambda:us-east-1:647132523552:function:my-function": "/connect/otr-aws-test/lambdas/my-function/arn",
    "arn:aws:bedrock:us-east-1:647132523552:knowledge-base/KB123456789": "/connect/otr-aws-test/bedrock/knowledge-bases/KB123456789/arn"
  }
}
```

### SSM Path Patterns

| Resource Type | SSM Path Pattern | Example |
|---------------|------------------|---------|
| Contact Flow | `/connect/<env>/contact_flows/<flow-name>/arn` | `/connect/otr-aws-test/contact_flows/OCFO-Agent-Whisper-Flow/arn` |
| Contact Flow Module | `/connect/<env>/contact_flow_modules/<module-name>/arn` | `/connect/otr-aws-test/contact_flow_modules/MyModule/arn` |
| Queue | `/connect/<env>/queues/<queue-name>/arn` | `/connect/otr-aws-test/queues/CustomerServiceQueue/arn` |
| Hours of Operation | `/connect/<env>/hours_of_operation/<hoo-name>/arn` | `/connect/otr-aws-test/hours_of_operation/BusinessHours/arn` |
| Prompt | `/connect/<env>/prompts/<prompt-name>/arn` | `/connect/otr-aws-test/prompts/WelcomePrompt/arn` |
| Lex Bot Alias | `/connect/<env>/lex/<bot-name>/aliases/<alias-id>/arn` | `/connect/otr-aws-test/lex/OFT-CCU-FAQ-Bot-ocfo-test/aliases/dev/arn` |
| Lambda Function | `/connect/<env>/lambdas/<function-name>/arn` | `/connect/otr-aws-test/lambdas/my-function/arn` |
| Bedrock KB | `/connect/<env>/bedrock/knowledge-bases/<kb-id>/arn` | `/connect/otr-aws-test/bedrock/knowledge-bases/KB123456789/arn` |

### ARN Extraction Process

#### 1. From Flow/Module Content

**Process:**
- Scans JSON content for ARN patterns
- Extracts Connect ARNs: `arn:aws:connect:...:instance/.../contact-flow/...`
- Extracts Lex ARNs: `arn:aws:lex:...:bot-alias/...`
- Extracts Lambda ARNs: `arn:aws:lambda:...:function/...`
- Extracts Bedrock ARNs: `arn:aws:bedrock:...:knowledge-base/...`

**Example:**
```json
{
  "Parameters": {
    "QueueId": "CustomerServiceQueue",
    "LexBotAliasArn": "arn:aws:lex:us-east-1:647132523552:bot-alias/CVWBBRAP6T/dev",
    "LambdaFunctionArn": "arn:aws:lambda:us-east-1:647132523552:function:my-function"
  }
}
```

**Extracted ARNs:**
- `arn:aws:lex:us-east-1:647132523552:bot-alias/CVWBBRAP6T/dev`
- `arn:aws:lambda:us-east-1:647132523552:function:my-function`

#### 2. From Queue/Prompt/Hours Definitions

**Process:**
- Extracts ARNs from resource definition files
- Example: `QueueArn`, `PromptARN`, `HoursOfOperationArn`

#### 3. SSM Path Generation

**Process:**
1. Extract environment name from Connect instance alias
2. Identify resource type (contact_flows, lex, lambdas, etc.)
3. Extract resource name from ARN or logical name
4. Slugify resource name (replace spaces, remove special chars)
5. Construct SSM path using pattern

**Example:**
```
ARN: arn:aws:lex:us-east-1:647132523552:bot-alias/CVWBBRAP6T/dev
Environment: otr-aws-test
Bot ID: CVWBBRAP6T
Bot Name: OFT-CCU-FAQ-Bot-ocfo-test (from lex_bots mapping)
Alias ID: dev
SSM Path: /connect/otr-aws-test/lex/OFT-CCU-FAQ-Bot-ocfo-test/aliases/dev/arn
```

### Lex Bot ARN Mapping (Special Case)

**Process:**
1. Extract alias ARN from flow/module: `arn:aws:lex:...:bot-alias/<bot-id>/<alias-id>`
2. Parse bot ID from ARN: `CVWBBRAP6T`
3. Look up bot name from `lex_bots` mapping using bot ID
4. Extract alias ID from ARN: `dev`
5. Generate SSM path: `/connect/<env>/lex/<bot-name>/aliases/<alias-id>/arn`

**Complete Example:**
```
Source ARN: arn:aws:lex:us-east-1:647132523552:bot-alias/CVWBBRAP6T/dev
         ↓
Parse: bot-id=CVWBBRAP6T, alias-id=dev
         ↓
Lookup: lex_bots["CVWBBRAP6T"]["bot_name"] = "OFT-CCU-FAQ-Bot-ocfo-test"
         ↓
Generate: /connect/otr-aws-test/lex/OFT-CCU-FAQ-Bot-ocfo-test/aliases/dev/arn
```

### Usage in Replaced Exports

ARNs in flow/module content are replaced with SSM dynamic references:

**Before:**
```json
{
  "Parameters": {
    "LexBotAliasArn": "arn:aws:lex:us-east-1:647132523552:bot-alias/CVWBBRAP6T/dev"
  }
}
```

**After:**
```json
{
  "Parameters": {
    "LexBotAliasArn": "{{resolve:ssm:/connect/otr-aws-test/lex/OFT-CCU-FAQ-Bot-ocfo-test/aliases/dev/arn}}"
  }
}
```

**Benefits:**
- ARNs resolved at deployment time
- Works across environments (dev, staging, prod)
- SSM parameters can be updated without redeploying flows

---

## Lex Bot IDs

### Where Bot IDs Are Stored

**Primary Location:** `resources/lexbots/<bot-name>/expanded/Bot.json`

**Format:**
```json
{
  "name": "OFT-CCU-FAQ-Bot-ocfo-test",
  "version": "1",
  "identifier": "CVWBBRAP6T",  // ← LEX BOT ID
  "description": null,
  "errorLogSettings": {
    "enabled": false
  },
  "dataPrivacy": {
    "childDirected": false
  },
  "idleSessionTTLInSeconds": 300
}
```

**Key Field:** `identifier`
- **Type:** String (alphanumeric)
- **Format:** 10 characters (e.g., `CVWBBRAP6T`)
- **Uniqueness:** Unique per AWS account/region
- **Purpose:** Primary identifier for the bot

### How Bot IDs Are Used

#### 1. In Flow/Module Content

Lex bot references use alias ARNs that contain the bot ID:

```json
{
  "Type": "GetCustomerInput",
  "Parameters": {
    "LexBotAliasArn": "arn:aws:lex:us-east-1:647132523552:bot-alias/CVWBBRAP6T/dev"
    //                                                                    ↑
    //                                                              BOT ID
  }
}
```

**Extraction Process:**
1. Flow/module contains Lex alias ARN
2. Parse ARN: `arn:aws:lex:...:bot-alias/<bot-id>/<alias-id>`
3. Extract bot ID: `CVWBBRAP6T`
4. Extract alias ID: `dev`

#### 2. In Mapping Files

**`flow_module_lex_bedrock_mappings.json`:**

```json
{
  "lex_bots": {
    "CVWBBRAP6T": {  // ← Bot ID as key
      "bot_name": "OFT-CCU-FAQ-Bot-ocfo-test",
      "bot_directory_name": "OFT-CCU-FAQ-Bot-ocfo-test",
      "bedrock_knowledge_bases": [
        {"arn": "...", "id": "KB123456789"}
      ],
      "lambda_arns": [
        "arn:aws:lambda:...:function:my-function"
      ]
    }
  }
}
```

**Usage:**
- Bot ID is the **key** to look up bot metadata
- Allows mapping from bot ID (found in ARNs) to bot name
- Used to generate SSM paths for ARN mapping

#### 3. In Inventory

**`inventory.json`:**

```json
{
  "lex": {
    "bots": ["CVWBBRAP6T", "THDO8RSA0L"],  // ← List of bot IDs
    "referenceIndex": {
      "bySourceAliasArn": {
        "arn:aws:lex:us-east-1:647132523552:bot-alias/CVWBBRAP6T/dev": {
          "logicalName": "OFT-CCU-FAQ-Bot-ocfo-test",
          "aliasName": "dev",
          "botId": "CVWBBRAP6T",  // ← Bot ID
          "aliasId": "dev"
        }
      }
    }
  }
}
```

**Usage:**
- `bots` array lists all bot IDs found in flows/modules
- `referenceIndex` maps alias ARNs to bot IDs and names

### Complete Bot ID Flow

**Step 1: Bot Export**
```json
// resources/lexbots/OFT-CCU-FAQ-Bot-ocfo-test/expanded/Bot.json
{
  "identifier": "CVWBBRAP6T",  // ← Bot ID stored here
  "name": "OFT-CCU-FAQ-Bot-ocfo-test"
}
```

**Step 2: Flow References Bot**
```json
// resources/connect/instances/otr-aws-test/flows/MyFlow.json
{
  "Parameters": {
    "LexBotAliasArn": "arn:aws:lex:us-east-1:647132523552:bot-alias/CVWBBRAP6T/dev"
    //                                                                    ↑
    //                                                              Bot ID in ARN
  }
}
```

**Step 3: Mapping File Created**
```json
// output/flow_module_lex_bedrock_mappings.json
{
  "lex_bots": {
    "CVWBBRAP6T": {  // ← Bot ID as key
      "bot_name": "OFT-CCU-FAQ-Bot-ocfo-test",
      "bot_directory_name": "OFT-CCU-FAQ-Bot-ocfo-test"
    }
  }
}
```

**Step 4: ARN Mapping Generated**
```json
// output/arn_ssm_mappings.json
{
  "arn_to_ssm_parameter": {
    "arn:aws:lex:us-east-1:647132523552:bot-alias/CVWBBRAP6T/dev": "/connect/otr-aws-test/lex/OFT-CCU-FAQ-Bot-ocfo-test/aliases/dev/arn"
  }
}
```

**Step 5: ARN Replaced with SSM Reference**
```json
// flow_modules_queues_hoo_prompts_exports_replaced/otr-aws-test/flows/MyFlow.json
{
  "Parameters": {
    "LexBotAliasArn": "{{resolve:ssm:/connect/otr-aws-test/lex/OFT-CCU-FAQ-Bot-ocfo-test/aliases/dev/arn}}"
  }
}
```

### Bot ID Lookup

**To find bot name from bot ID:**
1. Open `output/flow_module_lex_bedrock_mappings.json`
2. Look up bot ID in `lex_bots` section
3. Read `bot_name` field

**To find bot ID from bot name:**
1. Navigate to `resources/lexbots/<bot-name>/expanded/Bot.json`
2. Read `identifier` field

**To find all flows using a bot:**
1. Open `resources/connect/instances/<instance-alias>/inventory.json`
2. Check `lex.referenceIndex.bySourceAliasArn` for bot ID
3. Find flows/modules containing those alias ARNs

---

## Export File Formats

### Contact Flow

**Location:** `resources/connect/instances/<instance-alias>/flows/<logical-name>.json`

**Format:**
```json
{
  "logicalName": "OCFO-Agent-Whisper-Flow",
  "name": "OCFO-Agent-Whisper-Flow",
  "description": "Imported contact flow OCFO-Agent-Whisper-Flow",
  "type": "CONTACT_FLOW",
  "tags": {},
  "dependencies": {
    "queues": [],
    "prompts": [],
    "modules": [],
    "lexBots": [],
    "lambdas": [],
    "hours": []
  },
  "content": {
    "Version": "2019-10-30",
    "StartAction": "57232c3b-9725-4672-bba5-6b758f72f0e7",
    "Metadata": {...},
    "Actions": [...]
  }
}
```

**Key Fields:**
- `logicalName`: CDK-friendly name (no IDs)
- `dependencies`: All referenced resources
- `content`: Full flow definition (with logical names, not IDs)

**Transformations:**
- Resource IDs → Logical names
- ARNs → CDK references or SSM placeholders

### Contact Flow Module

**Location:** `resources/connect/instances/<instance-alias>/contact_flow_modules/<logical-name>.json`

**Format:** Same as flows, but `type` is `"MODULE"`

### Queue

**Location:** `resources/connect/instances/<instance-alias>/queues/<logical-name>.json`

**Format:**
```json
{
  "Name": "Customer Service Queue",
  "QueueId": "CustomerServiceQueue",  // ← Logical name
  "QueueArn": "arn:aws:connect:...",
  "HoursOfOperationId": "BusinessHours",  // ← Logical name reference
  "Description": "..."
}
```

### Prompt

**Location:** `resources/connect/instances/<instance-alias>/prompts/<logical-name>.json`

**Format:**
```json
{
  "Name": "Welcome Prompt",
  "PromptId": "WelcomePrompt",  // ← Logical name
  "PromptARN": "arn:aws:connect:...",
  "Description": "..."
}
```

**Associated Assets:** Audio files in `connect_assets/prompts/<logical-name>.wav`

### Hours of Operation

**Location:** `resources/connect/instances/<instance-alias>/hours_of_operation/<logical-name>.json`

**Format:**
```json
{
  "Name": "Business Hours",
  "HoursOfOperationId": "BusinessHours",  // ← Logical name
  "HoursOfOperationArn": "arn:aws:connect:...",
  "Config": [...]
}
```

### Routing Profile

**Location:** `resources/connect/instances/<instance-alias>/routing_profiles/<logical-name>.json`

**Format:**
```json
{
  "Name": "Basic Routing Profile",
  "RoutingProfileId": "Basic_Routing_Profile",  // ← Logical name
  "DefaultOutboundQueueId": "DefaultQueue",  // ← Logical name reference
  "QueueConfigs": [...]
}
```

### Lex Bot

**Location:** `resources/lexbots/<bot-name>/expanded/Bot.json`

**Format:**
```json
{
  "name": "OFT-CCU-FAQ-Bot-ocfo-test",
  "version": "1",
  "identifier": "CVWBBRAP6T",  // ← Bot ID
  "description": null,
  "errorLogSettings": {...},
  "dataPrivacy": {...}
}
```

**Key Point:** `identifier` field contains unique bot ID used throughout the system.

### Lambda Function

**Location:** `resources/lambdas/<function-name>/function.json`

**Format:**
```json
{
  "FunctionName": "my-lambda-function",
  "Runtime": "python3.11",
  "Role": "arn:aws:iam::...:role/MyLambdaRole",
  "Handler": "index.handler",
  "Timeout": 30,
  "MemorySize": 128,
  "Environment": {
    "Variables": {...}
  },
  "VpcConfig": {...},
  "Layers": [...]
}
```

**Source Code:** `resources/lambdas/<function-name>/src/`

**Dependencies:** `resources/lambdas/<function-name>/requirements.txt`

### ID Mapping

**Location:** `resources/connect/instances/<instance-alias>/_export_map.json`

**Format:**
```json
{
  "sourceIdToLogicalName": {
    "e058df27-9926-4644-a9b8-040312168054": {
      "logicalName": "OCFO-Agent-Whisper-Flow",
      "resourceType": "contact_flow"
    }
  }
}
```

**Purpose:** Maps source AWS resource IDs (UUIDs) to logical names.

### Resource Inventory

**Location:** `resources/connect/instances/<instance-alias>/inventory.json`

**Format:**
```json
{
  "queues": [
    {"logicalName": "CustomerServiceQueue", "name": "Customer Service Queue"}
  ],
  "prompts": [...],
  "hours": [],
  "modules": [],
  "flows": [
    {"logicalName": "OCFO-Agent-Whisper-Flow", "name": "OCFO-Agent-Whisper-Flow"}
  ],
  "lex": {
    "bots": ["CVWBBRAP6T", "THDO8RSA0L"],
    "referenceIndex": {
      "bySourceAliasArn": {
        "arn:aws:lex:...:bot-alias/CVWBBRAP6T/dev": {
          "logicalName": "OFT-CCU-FAQ-Bot-ocfo-test",
          "aliasName": "dev",
          "botId": "CVWBBRAP6T",
          "aliasId": "dev"
        }
      }
    }
  },
  "lambdas": ["my-lambda-function"]
}
```

---

## Directory Structure

```
scripts/
├── resources/
│   ├── connect/
│   │   └── instances/
│   │       └── <instance-alias>/
│   │           ├── manifest.json              # CDK contract
│   │           ├── _export_map.json          # ID → Logical name mapping
│   │           ├── inventory.json             # Resource inventory
│   │           ├── flows/                     # Contact flows
│   │           ├── contact_flow_modules/      # Flow modules
│   │           ├── queues/                    # Queues
│   │           ├── prompts/                   # Prompts
│   │           ├── hours_of_operation/        # Hours of operation
│   │           ├── routing_profiles/          # Routing profiles
│   │           ├── connect_assets/            # Binary assets (audio)
│   │           └── raw/                       # Original exports (with IDs)
│   ├── lexbots/
│   │   └── <bot-name>/
│   │       ├── export.zip                     # Authoritative export
│   │       └── expanded/
│   │           ├── Bot.json                   # Contains bot ID
│   │           └── BotLocales/                # Locale definitions
│   ├── lambdas/
│   │   └── <function-name>/
│   │       ├── function.json                  # Configuration
│   │       ├── requirements.txt               # Dependencies
│   │       └── src/                           # Source code
│   ├── bedrock_kb/
│   │   └── <kb-name>/
│   │       ├── kb.json                        # KB configuration
│   │       └── datasource_s3.json              # S3 data source config
│   ├── vpc_configs/
│   │   ├── lambda_vpc_configs.json            # Lambda VPC configs
│   │   ├── lex_lambda_vpc_configs.json        # Lex Lambda VPC configs
│   │   └── all_vpc_ids.json                   # Unique VPC IDs summary
│   └── iam/
│       └── <role-name>.json                   # IAM role definitions
├── output/
│   ├── flow_module_lex_bedrock_mappings.json  # Comprehensive mappings
│   ├── arn_ssm_mappings.json                  # ARN → SSM mappings
│   └── lex_code_hook_mappings.json            # Lex → Lambda mappings
├── dynamodb_exports/
│   └── <table-name>.json                      # DynamoDB table schemas
└── flow_modules_queues_hoo_prompts_exports_replaced/
    └── <instance-alias>/                      # Exports with SSM references
```

---

## Data Flow

```
AWS Resources (with IDs and ARNs)
    ↓
[Export Scripts]
    ↓
Raw Exports (with IDs/ARNs) → stored in raw/
    ↓
ID → Logical Name Mapping → _export_map.json
    ↓
Processed Exports (logical names) → flows/, queues/, etc.
    ↓
ARN Extraction → flow_module_lex_bedrock_mappings.json
    ↓
ARN → SSM Mapping → arn_ssm_mappings.json
    ↓
Replaced Exports (SSM refs) → flow_modules_queues_hoo_prompts_exports_replaced/
    ↓
CDK Deployment (resolves logical names & SSM params)
```

---

## Summary

### CDK Contract (`manifest.json`)
- Defines deployment order (`deployOrder`)
- Specifies validation rules
- Maps to CDK stack parameters
- Ensures dependencies are created first

### ARN Mapping (`arn_ssm_mappings.json`)
- Maps all ARNs to SSM parameter paths
- Enables dynamic references across environments
- Supports Lex bots, Lambdas, Bedrock KBs, and Connect resources

### Lex Bot IDs (`Bot.json` → `identifier`)
- Unique identifiers stored in bot exports
- Used as keys in mapping files
- Extracted from alias ARNs in flows/modules
- Enables bot name lookup for ARN mapping

### Export Process
1. Export resources with IDs/ARNs
2. Transform IDs to logical names
3. Extract ARNs and map to SSM paths
4. Replace ARNs with SSM references
5. Deploy via CDK with dynamic resolution

All exports use logical names (not IDs) and ARNs are mapped to SSM paths for flexible, environment-agnostic deployment.
