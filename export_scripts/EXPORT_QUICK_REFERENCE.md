# Export Files Quick Reference

Quick reference guide for understanding export files, CDK contracts, ARN mappings, and Lex bot IDs.

## CDK Contract (`manifest.json`)

**Location:** `resources/connect/instances/<instance-alias>/manifest.json`

**Purpose:** Defines the contract between exports and CDK deployment.

### Structure

```json
{
  "exportVersion": "1.0",
  "source": {
    "connectInstance": {
      "instanceAlias": "otr-aws-test",
      "instanceArn": "arn:aws:connect:us-east-1:647132523552:instance/...",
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
    "hours",           // 1. No dependencies
    "prompts",         // 2. No dependencies
    "queues",          // 3. May reference hours/prompts
    "routing_profiles", // 4. Depends on queues
    "modules",         // 5. May reference queues/prompts/hours
    "flows"            // 6. Depends on modules/queues/prompts/hours
  ],
  "validation": {
    "failOnUnresolvedRefs": true,
    "failOnMissingTimeoutTransitions": true
  }
}
```

### Key Fields

| Field | Purpose | CDK Usage |
|-------|---------|-----------|
| `deployOrder` | Resource creation order | CDK creates resources in this sequence |
| `target.connectInstanceRef.Ref` | CDK reference placeholder | Resolved to actual Connect instance ARN |
| `validation.failOnUnresolvedRefs` | Reference validation | CDK fails if logical names can't be resolved |
| `validation.failOnMissingTimeoutTransitions` | Flow validation | CDK fails if flows have missing timeouts |

### How CDK Uses It

1. **Reads `deployOrder`** → Creates resources in specified sequence
2. **Resolves `target.connectInstanceRef`** → Maps to CDK stack parameter
3. **Validates references** → Ensures all logical names exist
4. **Checks dependencies** → Verifies resources are created before use

---

## ARN Mapping System

### Mapping File

**Location:** `output/arn_ssm_mappings.json`

**Purpose:** Maps resource ARNs to SSM parameter paths for dynamic references.

### Structure

```json
{
  "generated_at": "2025-12-18T16:52:49.794526+00:00",
  "source": "flow_module_lex_bedrock_mappings.json",
  "arn_to_ssm_parameter": {
    "arn:aws:connect:us-east-1:647132523552:instance/.../contact-flow/...": "/connect/otr-aws-test/contact_flows/OCFO-Agent-Whisper-Flow/arn",
    "arn:aws:lex:us-east-1:647132523552:bot-alias/CVWBBRAP6T/dev": "/connect/otr-aws-test/lex/OFT-CCU-FAQ-Bot-ocfo-test/aliases/dev/arn",
    "arn:aws:lambda:us-east-1:647132523552:function:my-function": "/connect/otr-aws-test/lambdas/my-function/arn",
    "arn:aws:bedrock:us-east-1:647132523552:knowledge-base/KB...": "/connect/otr-aws-test/bedrock/knowledge-bases/KB.../arn"
  }
}
```

### SSM Path Patterns

| Resource Type | SSM Path Pattern | Example |
|--------------|------------------|---------|
| Contact Flow | `/connect/<env>/contact_flows/<flow-name>/arn` | `/connect/otr-aws-test/contact_flows/OCFO-Agent-Whisper-Flow/arn` |
| Contact Flow Module | `/connect/<env>/contact_flow_modules/<module-name>/arn` | `/connect/otr-aws-test/contact_flow_modules/MyModule/arn` |
| Queue | `/connect/<env>/queues/<queue-name>/arn` | `/connect/otr-aws-test/queues/CustomerServiceQueue/arn` |
| Hours of Operation | `/connect/<env>/hours_of_operation/<hoo-name>/arn` | `/connect/otr-aws-test/hours_of_operation/BusinessHours/arn` |
| Prompt | `/connect/<env>/prompts/<prompt-name>/arn` | `/connect/otr-aws-test/prompts/WelcomePrompt/arn` |
| Lex Bot Alias | `/connect/<env>/lex/<bot-name>/aliases/<alias-id>/arn` | `/connect/otr-aws-test/lex/OFT-CCU-FAQ-Bot-ocfo-test/aliases/dev/arn` |
| Lambda Function | `/connect/<env>/lambdas/<function-name>/arn` | `/connect/otr-aws-test/lambdas/my-function/arn` |
| Bedrock KB | `/connect/<env>/bedrock/knowledge-bases/<kb-id>/arn` | `/connect/otr-aws-test/bedrock/knowledge-bases/KB123456789/arn` |

### ARN Extraction Process

1. **From Flow/Module Content:**
   - Scans JSON content for ARN patterns
   - Extracts Connect, Lex, Lambda, Bedrock ARNs

2. **From Lex Bot References:**
   - Finds alias ARNs: `arn:aws:lex:...:bot-alias/<bot-id>/<alias-id>`
   - Parses bot ID and alias ID

3. **From Queue/Prompt/Hours:**
   - Extracts ARNs from resource definitions

4. **SSM Path Generation:**
   - Normalizes resource name (slugify)
   - Constructs SSM path using pattern
   - Maps ARN → SSM path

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

---

## Lex Bot IDs

### Where Bot IDs Are Stored

**Primary Location:** `resources/lexbots/<bot-name>/expanded/Bot.json`

```json
{
  "name": "OFT-CCU-FAQ-Bot-ocfo-test",
  "version": "1",
  "identifier": "CVWBBRAP6T",  // ← BOT ID
  "description": null,
  "errorLogSettings": {...},
  "dataPrivacy": {...}
}
```

**Key Field:** `identifier` - Unique Lex bot ID (alphanumeric, e.g., `CVWBBRAP6T`)

### How Bot IDs Are Used

#### 1. In Flow/Module Content

Lex bot references use alias ARNs containing the bot ID:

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

**Extraction:** Bot ID is parsed from alias ARN: `bot-alias/<bot-id>/<alias-id>`

#### 2. In Mapping Files

**`flow_module_lex_bedrock_mappings.json`:**

```json
{
  "lex_bots": {
    "CVWBBRAP6T": {  // ← Bot ID as key
      "bot_name": "OFT-CCU-FAQ-Bot-ocfo-test",
      "bot_directory_name": "OFT-CCU-FAQ-Bot-ocfo-test",
      "bedrock_knowledge_bases": [],
      "lambda_arns": []
    }
  }
}
```

**Usage:** Bot ID is the key to look up bot metadata.

#### 3. In Inventory

**`inventory.json`:**

```json
{
  "lex": {
    "bots": ["CVWBBRAP6T", "THDO8RSA0L"],  // ← List of bot IDs
    "referenceIndex": {
      "bySourceAliasArn": {
        "arn:aws:lex:...:bot-alias/CVWBBRAP6T/dev": {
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

### Bot ID Lookup Flow

```
1. Flow/Module contains Lex alias ARN
   ↓
2. Extract bot ID from ARN: arn:aws:lex:...:bot-alias/CVWBBRAP6T/dev
   ↓
3. Look up bot name in lex_bots mapping using bot ID
   ↓
4. Generate SSM path: /connect/<env>/lex/<bot-name>/aliases/<alias-id>/arn
```

### Example: Complete Bot ID Flow

**1. Bot Export:**
```json
// resources/lexbots/OFT-CCU-FAQ-Bot-ocfo-test/expanded/Bot.json
{
  "identifier": "CVWBBRAP6T",
  "name": "OFT-CCU-FAQ-Bot-ocfo-test"
}
```

**2. Flow References Bot:**
```json
// resources/connect/instances/otr-aws-test/flows/MyFlow.json
{
  "Parameters": {
    "LexBotAliasArn": "arn:aws:lex:us-east-1:647132523552:bot-alias/CVWBBRAP6T/dev"
  }
}
```

**3. Mapping File:**
```json
// output/flow_module_lex_bedrock_mappings.json
{
  "lex_bots": {
    "CVWBBRAP6T": {
      "bot_name": "OFT-CCU-FAQ-Bot-ocfo-test",
      "bot_directory_name": "OFT-CCU-FAQ-Bot-ocfo-test"
    }
  }
}
```

**4. ARN Mapping:**
```json
// output/arn_ssm_mappings.json
{
  "arn_to_ssm_parameter": {
    "arn:aws:lex:us-east-1:647132523552:bot-alias/CVWBBRAP6T/dev": "/connect/otr-aws-test/lex/OFT-CCU-FAQ-Bot-ocfo-test/aliases/dev/arn"
  }
}
```

**5. Replaced Export:**
```json
// flow_modules_queues_hoo_prompts_exports_replaced/otr-aws-test/flows/MyFlow.json
{
  "Parameters": {
    "LexBotAliasArn": "{{resolve:ssm:/connect/otr-aws-test/lex/OFT-CCU-FAQ-Bot-ocfo-test/aliases/dev/arn}}"
  }
}
```

---

## ID Mapping (`_export_map.json`)

**Location:** `resources/connect/instances/<instance-alias>/_export_map.json`

**Purpose:** Maps source AWS resource IDs (UUIDs) to logical names.

### Structure

```json
{
  "sourceIdToLogicalName": {
    "e058df27-9926-4644-a9b8-040312168054": {
      "logicalName": "OCFO-Agent-Whisper-Flow",
      "resourceType": "contact_flow"
    },
    "0bb057eb-347e-45ee-935a-4a6adf229a40": {
      "logicalName": "Music_Rock_EverywhereTheSunShines_Instwav",
      "resourceType": "prompt"
    }
  }
}
```

### Transformation Process

1. **Export:** Extract resource ID from AWS API (UUID)
2. **Generate Logical Name:** Sanitize resource name for CDK compatibility
3. **Store Mapping:** Save ID → logical name in `_export_map.json`
4. **Replace in Content:** Replace all ID references with logical names in flow/module JSON

### Example

**Before (Raw Export):**
```json
{
  "Parameters": {
    "QueueId": "a1b2c3d4-e5f6-7890-abcd-ef1234567890"
  }
}
```

**After (Processed Export):**
```json
{
  "Parameters": {
    "QueueId": "CustomerServiceQueue"  // ← Logical name
  }
}
```

---

## Resource Inventory (`inventory.json`)

**Location:** `resources/connect/instances/<instance-alias>/inventory.json`

**Purpose:** Complete inventory of exported resources and dependencies.

### Structure

```json
{
  "queues": [
    {"logicalName": "CustomerServiceQueue", "name": "Customer Service Queue"}
  ],
  "prompts": [
    {"logicalName": "WelcomePrompt", "name": "Welcome Prompt"}
  ],
  "hours": [],
  "modules": [],
  "flows": [
    {"logicalName": "OCFO-Agent-Whisper-Flow", "name": "OCFO-Agent-Whisper-Flow"}
  ],
  "lex": {
    "bots": ["CVWBBRAP6T", "THDO8RSA0L"],  // ← Bot IDs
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

### Key Sections

- **Resource Lists:** All exported resources with logical names
- **Lex References:** Bot IDs and alias ARN mappings
- **Lambda References:** Function names used in flows/modules

---

## Export File Formats

### Contact Flow

**Location:** `resources/connect/instances/<instance-alias>/flows/<logical-name>.json`

```json
{
  "logicalName": "OCFO-Agent-Whisper-Flow",
  "name": "OCFO-Agent-Whisper-Flow",
  "type": "CONTACT_FLOW",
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
    "StartAction": "...",
    "Actions": [...]
  }
}
```

**Key Points:**
- Uses logical names (not IDs) in content
- Dependencies tracked for validation
- ARNs may be replaced with SSM references

### Lex Bot

**Location:** `resources/lexbots/<bot-name>/expanded/Bot.json`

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

**Key Points:**
- `identifier` field contains unique bot ID
- Used as key in mapping files
- Extracted from alias ARNs in flows/modules

### Lambda Function

**Location:** `resources/lambdas/<function-name>/function.json`

```json
{
  "FunctionName": "my-lambda-function",
  "Runtime": "python3.11",
  "Role": "arn:aws:iam::...:role/MyLambdaRole",
  "Handler": "index.handler",
  "Timeout": 30,
  "MemorySize": 128
}
```

**Key Points:**
- Configuration only (code in `src/`)
- IAM role ARN may reference exported role
- Used in flow actions

---

## Quick Lookup

### Find Bot ID from Bot Name

1. Navigate to: `resources/lexbots/<bot-name>/expanded/Bot.json`
2. Read `identifier` field

### Find Bot Name from Bot ID

1. Open: `output/flow_module_lex_bedrock_mappings.json`
2. Look up bot ID in `lex_bots` section
3. Read `bot_name` field

### Find ARN Mapping

1. Open: `output/arn_ssm_mappings.json`
2. Search `arn_to_ssm_parameter` for ARN
3. Get corresponding SSM path

### Find Resource Logical Name

1. Open: `resources/connect/instances/<instance-alias>/_export_map.json`
2. Search `sourceIdToLogicalName` for resource ID
3. Read `logicalName` field

### Find All Lex Bot References

1. Open: `resources/connect/instances/<instance-alias>/inventory.json`
2. Check `lex.bots` array for bot IDs
3. Check `lex.referenceIndex.bySourceAliasArn` for details

---

## Bedrock Knowledge Base Exports

**Location:** `resources/bedrock_kb/<kb-name>/`

**Files:**
- `kb.json` - KB configuration (embedding model, vector store, KMS key)
- `datasource_s3.json` - S3 data source configuration (bucket, prefixes, chunking)

**Key Fields:**
- `knowledgeBaseName`: KB name
- `embeddingModelArn`: Bedrock embedding model ARN
- `vectorStore`: Vector store config (OpenSearch Serverless, RDS, or Pinecone)
- `roleLogicalName`: IAM role reference

---

## VPC Configuration Exports

**Location:** `resources/vpc_configs/`

**Files:**
- `lambda_vpc_configs.json` - All Lambda function VPC configurations
- `lex_lambda_vpc_configs.json` - Lex bot Lambda VPC configurations
- `all_vpc_ids.json` - Summary of unique VPC IDs

**Key Data:**
- Lambda function names with VPC IDs, subnet IDs, security group IDs
- Lex bot associations for Lambda functions in VPCs
- Complete list of unique VPC IDs used

---

## Related Documentation

- **Comprehensive Guide:** `scripts/EXPORT_FILES_README.md`
- **Resources Directory:** `scripts/resources/README.md`
- **Export Pipeline:** `scripts/main.py`

---

## Summary

1. **CDK Contract** (`manifest.json`): Defines deployment order and validation rules
2. **ARN Mapping** (`arn_ssm_mappings.json`): Maps ARNs to SSM parameter paths
3. **Lex Bot IDs** (`Bot.json` → `identifier`): Unique identifiers used as keys in mappings
4. **ID Mapping** (`_export_map.json`): Maps source IDs to logical names
5. **Inventory** (`inventory.json`): Tracks all resources and dependencies

All exports use logical names (not IDs) and ARNs are mapped to SSM paths for flexible deployment.
