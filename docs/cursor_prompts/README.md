# Cursor Prompts

This directory contains Cursor AI prompts designed to help automate and guide CDK code updates when new exports are available.

## Available Prompts

### `update_cdk_from_exports.md`

A comprehensive prompt that guides the AI model to:

1. **Analyze new exports** from `export_scripts/main.py`
2. **Identify changes** in resources (Lex bots, Lambdas, DynamoDB, flows, modules, queues, etc.)
3. **Reference appropriate documentation** from the `docs/` directory
4. **Update CDK code** accurately in `infra/` directory
5. **Maintain dependencies** correctly across all stacks
6. **Verify changes** through CDK synthesis

## How to Use

### Step 1: Run Export

First, export resources from your AWS account:

```powershell
python export_scripts/main.py --profile <profile> --region <region>
```

### Step 2: Copy Exports to Resources Folder

Copy the exported resources to the `resources/` folder following the process in `docs/EXPORT_PROCESS_DOCUMENTATION.md`.

### Step 3: Use the Cursor Prompt

In Cursor, you can:

1. **Open the prompt file**: `docs/cursor_prompts/update_cdk_from_exports.md`
2. **Copy the contents** or reference it in a Cursor chat
3. **Ask Cursor**: "Please analyze the new exports and update the CDK code following the guide in `docs/cursor_prompts/update_cdk_from_exports.md`"

Or simply ask:

> "I've run `main.py` and copied new exports to the `resources/` folder. Please analyze the changes and update the CDK code to accommodate them. Follow the comprehensive guide in `docs/cursor_prompts/update_cdk_from_exports.md`."

### Step 4: Review Changes

The AI will:
- Identify what changed
- Reference appropriate documentation
- Update CDK code files
- Verify dependencies
- Provide a summary of changes

### Step 5: Verify

Always verify the changes:

```bash
cd infra
cdk synth
```

## What the Prompt Covers

The prompt provides comprehensive guidance for:

- **Resource Change Detection**: Identifying what changed in exports
- **Dependency Analysis**: Understanding resource dependencies
- **CDK File Updates**: Specific files to modify for each resource type
- **ARN Mapping Verification**: Ensuring SSM parameter paths match
- **Stack Dependency Management**: Maintaining correct stack dependencies
- **Common Scenarios**: Step-by-step guides for specific update scenarios
- **Validation Checklist**: Comprehensive checklist before completing updates

## Documentation References

The prompt references these documentation files:

- `docs/EXPORT_PROCESS_DOCUMENTATION.md` - Export process overview
- `docs/CDK_UPDATE_GUIDE_LEX_BOTS.md` - Lex bot updates
- `docs/CDK_UPDATE_GUIDE_LAMBDAS.md` - Lambda updates
- `docs/CDK_UPDATE_GUIDE_DYNAMODB.md` - DynamoDB updates
- `docs/CDK_UPDATE_GUIDE_FLOWS_MODULES_QUEUES.md` - Connect resource updates
- `docs/CDK_UPDATE_GUIDES_INDEX.md` - Quick reference index
- `infra/README.md` - CDK infrastructure overview
- `resources/README.md` - Resource directory structure

## Tips for Best Results

1. **Run exports first**: Always run `main.py` before asking for updates
2. **Copy to resources**: Ensure exports are copied to `resources/` folder
3. **Be specific**: Mention which resources you think changed
4. **Review changes**: Always review the AI's changes before committing
5. **Verify synthesis**: Always run `cdk synth` to verify changes
6. **Check dependencies**: Verify all dependencies are correctly maintained

## Example Usage

```markdown
User: I've run main.py and copied new exports. A new Lambda function 
      "my-new-lambda" was added and is referenced by a flow. Please 
      update the CDK code following the guide in 
      docs/cursor_prompts/update_cdk_from_exports.md

AI: [Analyzes exports, references Lambda update guide, updates CDK code, 
     verifies dependencies, provides summary]
```

## Related Documentation

- [Export Process Documentation](../EXPORT_PROCESS_DOCUMENTATION.md)
- [CDK Update Guides Index](../CDK_UPDATE_GUIDES_INDEX.md)
- [Infra README](../../infra/README.md)

