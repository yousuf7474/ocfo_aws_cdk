# Resources Directory - Export Files Reference

This directory contains all exported AWS resources organized by resource type. This README provides detailed information about each resource type, their export format, and how they relate to the CDK contract and ARN mapping system.

## Directory Structure

```
resources/
├── connect/          # Amazon Connect resources (flows, queues, prompts, etc.)
├── lexbots/         # Amazon Lex V2 bot definitions
├── lambdas/         # AWS Lambda functions (code + config)
└── iam/             # IAM roles and policies
```

---

## 1. Connect Resources (`connect/`)

**Location:** `resources/connect/instances/<instance-alias>/`

**Export Script:** `export_connect_resources_cdk.py`

### Structure

Each Connect instance has its own directory containing:

```
<instance-alias>/
├── manifest.json              # CDK contract - deployment order & validation
├── _export_map.json           # Source ID → Logical name mapping
├── inventory.json             # Complete resource inventory
├── flows/                     # Contact flows (JSON files)
├── contact_flow_modules/      # Flow modules (JSON files)
├── queues/                     # Queue definitions (JSON files)
├── prompts/                   # Prompt definitions (JSON files)
├── hours_of_operation/        # Hours of operation (JSON files)
├── routing_profiles/          # Routing profiles (JSON files)
├── connect_assets/            # Binary assets (audio files)
│   └── prompts/               # WAV files for prompts
└── raw/                       # Original exports (with IDs)
    └── flows/                 # Raw flow exports for debugging
```

### CDK Contract: `manifest.json`

**Purpose:** Defines the deployment contract between exports and CDK.

**Key Components:**

1. **Deployment Order** (`deployOrder`):
   ```json
   [
     "hours",           # No dependencies
     "prompts",         # No dependencies
     "queues",          # May reference hours/prompts
     "routing_profiles", # Depends on queues
     "modules",         # May reference queues/prompts/hours
     "flows"            # Depends on modules/queues/prompts/hours
   ]
   ```

2. **Source Metadata** (`source`):
   - Connect instance information (alias, ARN, region)
   - Export timestamp

3. **Target Configuration** (`target`):
   - CDK reference placeholder: `{"Ref": "ConnectInstanceArn"}`
   - Logical name for the instance

4. **Validation Rules** (`validation`):
   - `failOnUnresolvedRefs`: Fail deployment if references can't be resolved
   - `failOnMissingTimeoutTransitions`: Fail if flows have missing timeout transitions

**CDK Usage:** The CDK stack reads this file to:
- Determine the order in which to create resources
- Validate that all dependencies are satisfied
- Map logical names to CDK constructs

### ID Mapping: `_export_map.json`

**Purpose:** Maps source AWS resource IDs (UUIDs) to logical names used in CDK.

**Format:**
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

**Usage:**
- During export: Replaces IDs in flow/module content with logical names
- During CDK deployment: Maps logical names back to resource references

**Transformation Process:**
1. Export script extracts resource IDs from AWS API responses
2. Generates logical names from resource names (sanitized for CDK compatibility)
3. Stores mapping in `_export_map.json`
4. Replaces all ID references in flow/module JSON content with logical names

### Resource Inventory: `inventory.json`

**Purpose:** Complete inventory of all exported resources and their dependencies.

**Format:**
```json
{
  "queues": [
    {
      "logicalName": "CustomerServiceQueue",
      "name": "Customer Service Queue"
    }
  ],
  "prompts": [
    {
      "logicalName": "WelcomePrompt",
      "name": "Welcome Prompt"
    }
  ],
  "hours": [],
  "modules": [],
  "flows": [
    {
      "logicalName": "OCFO-Agent-Whisper-Flow",
      "name": "OCFO-Agent-Whisper-Flow"
    }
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

**Key Sections:**
- **Resource Lists:** All exported resources with logical names
- **Lex References:** Lex bots referenced in flows/modules
  - `bots`: List of bot IDs found
  - `referenceIndex`: Detailed mapping of Lex alias ARNs to bot information
- **Lambda References:** Lambda function names used in flows/modules

**Lex Bot ID Tracking:**
- Bot IDs are extracted from Lex alias ARNs found in flow/module content
- Format: `arn:aws:lex:<region>:<account>:bot-alias/<bot-id>/<alias-id>`
- Bot IDs are stored in the `lex.bots` array
- Full reference details are in `referenceIndex.bySourceAliasArn`

### Resource Files

Each resource type is exported as individual JSON files:

#### Contact Flows (`flows/`)

**File Naming:** `<logical-name>.json`

**Format:**
```json
{
  "Name": "OCFO-Agent-Whisper-Flow",
  "Type": "AGENT_WHISPER",
  "Content": "{...}",  // Flow definition JSON (with logical names, not IDs)
  "Arn": "arn:aws:connect:...",
  "dependencies": {
    "queues": [],
    "prompts": [],
    "hours": [],
    "modules": [],
    "flows": [],
    "lambdas": [],
    "lex_bots": []
  }
}
```

**Key Transformations:**
- **IDs → Logical Names:** All resource IDs in `Content` replaced with logical names
- **ARNs → Placeholders:** ARNs replaced with CDK references or SSM placeholders
- **Dependencies Tracked:** All referenced resources listed in `dependencies`

**Content Field:**
- Contains the full Connect flow definition as JSON
- Resource references use logical names (e.g., `"QueueId": "CustomerServiceQueue"`)
- External ARNs (Lex, Lambda) may use SSM parameter references

#### Contact Flow Modules (`contact_flow_modules/`)

**Format:** Same as flows, but `Type` is `"MODULE"`

#### Queues (`queues/`)

**Format:**
```json
{
  "Name": "Customer Service Queue",
  "QueueId": "CustomerServiceQueue",  // Logical name
  "QueueArn": "arn:aws:connect:...",
  "HoursOfOperationId": "BusinessHours",  // Logical name reference
  "Description": "..."
}
```

#### Prompts (`prompts/`)

**Format:**
```json
{
  "Name": "Welcome Prompt",
  "PromptId": "WelcomePrompt",  // Logical name
  "PromptARN": "arn:aws:connect:...",
  "Description": "..."
}
```

**Associated Assets:** Audio files stored in `connect_assets/prompts/`

#### Hours of Operation (`hours_of_operation/`)

**Format:**
```json
{
  "Name": "Business Hours",
  "HoursOfOperationId": "BusinessHours",  // Logical name
  "HoursOfOperationArn": "arn:aws:connect:...",
  "Config": [...]
}
```

#### Routing Profiles (`routing_profiles/`)

**Format:**
```json
{
  "Name": "Basic Routing Profile",
  "RoutingProfileId": "Basic_Routing_Profile",  // Logical name
  "DefaultOutboundQueueId": "DefaultQueue",  // Logical name reference
  "QueueConfigs": [...]
}
```

---

## 2. Lex Bots (`lexbots/`)

**Location:** `resources/lexbots/<bot-name>/`

**Export Script:** `export_lex_bots_latest.py`

### Structure

```
<bot-name>/
├── export.zip              # Authoritative export (Lex JSON format)
└── expanded/              # Human-readable, diffable version
    ├── Bot.json           # Bot configuration (contains bot ID)
    ├── BotLocales/
    │   └── en_US/
    │       ├── BotLocale.json
    │       ├── Intents/
    │       │   └── <intent-name>/
    │       │       └── Intent.json
    │       └── Slots/
    │           └── <slot-name>/
    │               └── Slot.json
    └── ...
```

### Bot.json - Lex Bot ID

**Purpose:** Contains bot configuration including the unique bot ID.

**Format:**
```json
{
  "name": "OFT-CCU-FAQ-Bot-ocfo-test",
  "version": "1",
  "description": null,
  "identifier": "CVWBBRAP6T",  // ← LEX BOT ID
  "errorLogSettings": {
    "enabled": false
  },
  "dataPrivacy": {
    "childDirected": false
  },
  "idleSessionTTLInSeconds": 300
}
```

**Key Field: `identifier`**
- **Format:** Alphanumeric string (e.g., `CVWBBRAP6T`)
- **Uniqueness:** Unique per AWS account/region
- **Usage:** Used as the key in mapping files to identify bots

**How Bot IDs Are Used:**

1. **In Flow/Module Content:**
   - Lex bot references use alias ARNs: `arn:aws:lex:...:bot-alias/<bot-id>/<alias-id>`
   - Bot ID is extracted from the ARN

2. **In Mapping Files:**
   - `flow_module_lex_bedrock_mappings.json` uses bot ID as key:
     ```json
     "lex_bots": {
       "CVWBBRAP6T": {
         "bot_name": "OFT-CCU-FAQ-Bot-ocfo-test",
         "bot_directory_name": "OFT-CCU-FAQ-Bot-ocfo-test",
         "bedrock_knowledge_bases": [],
         "lambda_arns": []
       }
     }
     ```

3. **In Inventory:**
   - `inventory.json` lists bot IDs in `lex.bots` array
   - `referenceIndex` maps alias ARNs to bot IDs

### Bot Export Format

**export.zip:**
- Authoritative export from AWS Lex V2 `create-export` API
- Lex JSON format (as specified by AWS)
- Used for importing bots to other accounts/environments

**expanded/:**
- Extracted and organized version of the ZIP
- Human-readable and diffable
- Used for code review and understanding bot structure

### Bot Version Selection

The export script selects bot versions in this order:
1. Version `1` (preferred)
2. `DRAFT` (if version 1 not available)
3. Highest available version (fallback)

This ensures consistent exports across runs.

---

## 3. Lambda Functions (`lambdas/`)

**Location:** `resources/lambdas/<function-name>/`

**Export Script:** `export_lambdas.py`

### Structure

```
<function-name>/
├── function.json        # Lambda configuration
├── requirements.txt     # Python dependencies (generated)
└── src/                 # Source code
    ├── index.py
    ├── utils.py
    └── ...
```

### function.json

**Purpose:** Lambda function deployment configuration.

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
    "Variables": {
      "ENV_VAR": "value"
    }
  },
  "VpcConfig": {
    "SubnetIds": [...],
    "SecurityGroupIds": [...]
  },
  "Layers": [
    "arn:aws:lambda:...:layer:my-layer:1"
  ]
}
```

**Key Fields:**
- `FunctionName`: Lambda function name
- `Runtime`: Runtime environment (Python, Node.js, etc.)
- `Role`: IAM role ARN (may reference exported IAM role)
- `Handler`: Entry point function
- `Environment`: Environment variables
- `VpcConfig`: VPC configuration (if applicable)
- `Layers`: Lambda layer ARNs

**IAM Role Reference:**
- The `Role` field contains an ARN
- The associated IAM role is exported to `resources/iam/`
- Role name is derived from ARN and exported as `<role-name>.json`

### requirements.txt

**Purpose:** Python package dependencies.

**Generated By:** `generate_lambda_requirements.py`

**Format:** Standard Python requirements.txt:
```
boto3==1.28.0
requests==2.31.0
```

**Generation Process:**
1. Scans Lambda source code (`src/`)
2. Analyzes import statements
3. Generates requirements.txt with version pins

### src/ Directory

**Purpose:** Lambda function source code.

**Contents:**
- All Python files from the Lambda deployment package
- Preserves directory structure
- Includes all dependencies (if packaged)

---

## 4. IAM Roles (`iam/`)

**Location:** `resources/iam/<role-name>.json`

**Export Script:** `iam_role_exporter.py` (called by various export scripts)

### Format

```json
{
  "RoleName": "MyLambdaRole",
  "AssumeRolePolicyDocument": {
    "Version": "2012-10-17",
    "Statement": [
      {
        "Effect": "Allow",
        "Principal": {
          "Service": "lambda.amazonaws.com"
        },
        "Action": "sts:AssumeRole"
      }
    ]
  },
  "Policies": [
    {
      "PolicyName": "MyInlinePolicy",
      "PolicyDocument": {
        "Version": "2012-10-17",
        "Statement": [...]
      }
    }
  ],
  "ManagedPolicyArns": [
    "arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole"
  ]
}
```

**Key Fields:**
- `RoleName`: IAM role name
- `AssumeRolePolicyDocument`: Trust policy (who can assume the role)
- `Policies`: Inline policies attached to the role
- `ManagedPolicyArns`: AWS managed policy ARNs

**Export Triggers:**
- Lambda functions export their execution roles
- Lex bots export their IAM roles (if configured)
- Other resources that reference IAM roles

---

## ARN Mapping System

### How ARNs Are Mapped

The export pipeline creates ARN-to-SSM parameter mappings for dynamic references:

1. **ARN Extraction:**
   - From flow/module content (embedded in JSON)
   - From Lex bot alias ARNs
   - From Lambda ARNs in flow actions
   - From Bedrock KB ARNs
   - From queue, prompt, and hours of operation ARNs

2. **SSM Path Generation:**
   - Pattern: `/connect/<env-name>/<resource-type>/<resource-name>/arn`
   - Examples:
     - Flow: `/connect/otr-aws-test/contact_flows/OCFO-Agent-Whisper-Flow/arn`
     - Lex Bot: `/connect/otr-aws-test/lex/OFT-CCU-FAQ-Bot-ocfo-test/aliases/dev/arn`
     - Lambda: `/connect/otr-aws-test/lambdas/my-function/arn`

3. **Mapping File:**
   - Location: `scripts/output/arn_ssm_mappings.json`
   - Format:
     ```json
     {
       "arn_to_ssm_parameter": {
         "arn:aws:connect:...": "/connect/.../contact_flows/.../arn",
         "arn:aws:lex:...:bot-alias/CVWBBRAP6T/dev": "/connect/.../lex/.../aliases/dev/arn"
       }
     }
     ```

### Lex Bot ARN Mapping

**Process:**
1. Extract alias ARN from flow/module: `arn:aws:lex:...:bot-alias/<bot-id>/<alias-id>`
2. Parse bot ID and alias ID from ARN
3. Look up bot name from `lex_bots` mapping using bot ID
4. Generate SSM path: `/connect/<env>/lex/<bot-name>/aliases/<alias-id>/arn`

**Example:**
```
Source ARN: arn:aws:lex:us-east-1:647132523552:bot-alias/CVWBBRAP6T/dev
Bot ID: CVWBBRAP6T
Bot Name: OFT-CCU-FAQ-Bot-ocfo-test (from lex_bots mapping)
SSM Path: /connect/otr-aws-test/lex/OFT-CCU-FAQ-Bot-ocfo-test/aliases/dev/arn
```

---

## CDK Contract Integration

### How Resources Relate to CDK

1. **Logical Names:**
   - All resources use logical names (not IDs)
   - Logical names are CDK-friendly (no special characters)
   - Mapped in `_export_map.json`

2. **Deployment Order:**
   - Defined in `manifest.json` → `deployOrder`
   - CDK stack reads this to create resources in correct order
   - Ensures dependencies are created before dependents

3. **Reference Resolution:**
   - CDK resolves logical names to construct references
   - SSM parameters resolved at runtime
   - Lex bot IDs resolved to bot ARNs

4. **Validation:**
   - CDK validates all references can be resolved
   - Checks for missing timeout transitions
   - Validates dependency chains

### Resource Dependencies

**Flow Dependencies:**
- Queues (referenced by queue actions)
- Prompts (referenced by play prompt actions)
- Hours of Operation (referenced by queue configurations)
- Modules (referenced by invoke module actions)
- Other Flows (referenced by transfer actions)
- Lambda Functions (referenced by invoke function actions)
- Lex Bots (referenced by get customer input actions)

**Module Dependencies:**
- Similar to flows, but modules cannot reference other modules

**Queue Dependencies:**
- Hours of Operation (for queue hours)
- Prompts (for queue prompts)

**Routing Profile Dependencies:**
- Queues (for queue configurations)

---

## File Naming Conventions

### Logical Names

**Generation Rules:**
1. Start with resource name from AWS
2. Replace spaces with underscores or hyphens
3. Remove special characters (keep alphanumeric, underscore, hyphen)
4. Ensure CDK-compatible (no leading numbers, valid identifier)

**Examples:**
- `"OCFO Agent Whisper Flow"` → `OCFO-Agent-Whisper-Flow`
- `"Music_Rock_EverywhereTheSunShines_Inst.wav"` → `Music_Rock_EverywhereTheSunShines_Instwav`
- `"Customer Service Queue"` → `CustomerServiceQueue` or `Customer_Service_Queue`

### Directory Names

- **Connect Instances:** Instance alias (sanitized)
- **Lex Bots:** Bot name (sanitized)
- **Lambda Functions:** Function name (sanitized)
- **IAM Roles:** Role name (sanitized)

---

## Data Flow

```
AWS Resources (IDs, ARNs)
    ↓
Export Scripts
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

## Key Identifiers Reference

### Lex Bot IDs
- **Location:** `lexbots/<bot-name>/expanded/Bot.json` → `identifier` field
- **Format:** Alphanumeric (e.g., `CVWBBRAP6T`)
- **Usage:** Key in `lex_bots` mapping, extracted from alias ARNs

### Connect Resource IDs
- **Source:** AWS resource IDs (UUIDs)
- **Mapped To:** Logical names in `_export_map.json`
- **Usage:** Replaced with logical names in exported content

### ARNs
- **Format:** `arn:aws:<service>:<region>:<account>:<resource-type>/<resource-id>`
- **Mapped To:** SSM parameter paths in `arn_ssm_mappings.json`
- **Usage:** Replaced with SSM dynamic references for deployment flexibility

---

## Troubleshooting

### Missing Lex Bot References

**Check:**
1. `inventory.json` → `lex.bots` array
2. `flow_module_lex_bedrock_mappings.json` → `lex_bots` section
3. Bot ID matches `identifier` in `Bot.json`
4. Bot is in same AWS account (cross-account bots may be filtered)

### Unresolved ARNs

**Check:**
1. `arn_ssm_mappings.json` for the ARN
2. SSM path follows naming convention
3. ARN is from same account (may be filtered if cross-account)

### Missing Dependencies

**Check:**
1. `inventory.json` for resource lists
2. `dependencies` section in flow/module files
3. `deployOrder` in `manifest.json`
4. `_export_map.json` for ID mappings

---

## Related Files

- **Main README:** `scripts/EXPORT_FILES_README.md` - Comprehensive documentation
- **Mapping Files:** `scripts/output/` - ARN mappings and resource relationships
- **Export Scripts:** `scripts/export_*.py` - Individual export scripts
- **Pipeline:** `scripts/main.py` - Orchestrates all exports

---

## Summary

The `resources/` directory contains all exported AWS resources organized by type:

1. **Connect Resources:** Flows, modules, queues, prompts, hours, routing profiles
   - CDK contract in `manifest.json`
   - ID mappings in `_export_map.json`
   - Inventory in `inventory.json`

2. **Lex Bots:** Bot definitions with bot IDs in `Bot.json`
   - Bot IDs used as keys in mapping files
   - Exported as ZIP and expanded JSON

3. **Lambda Functions:** Code, config, and dependencies
   - Configuration in `function.json`
   - Source code in `src/`
   - Dependencies in `requirements.txt`

4. **IAM Roles:** Role policies and trust relationships
   - Exported when referenced by other resources

All resources use logical names (not IDs) and ARNs are mapped to SSM parameter paths for flexible deployment across environments.
