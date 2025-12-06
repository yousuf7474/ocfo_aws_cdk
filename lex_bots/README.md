# Lex Bot Exports

This directory contains Amazon Lex V2 bot export files used for deploying Lex bots to Amazon Connect.

## Overview

Lex bots are exported from the Lex V2 console and stored in this directory. Each bot export is organized in a folder following the naming pattern:

```
{BotName}-{Version}-{BotId}-LexJson/
├── Manifest.json
└── {BotName}/
    ├── Bot.json
    └── BotLocales/
        ├── {locale}/
        │   ├── BotLocale.json
        │   ├── Intents/
        │   ├── Slots/
        │   └── ...
```

## Directory Structure

The directory contains exports for multiple bot types organized by domain:

### CCU (Central Collection Unit) Bots

- **`OFT_CCU_MenuSelectionBot-10-J2IKAFJLCT-LexJson/`**
  - CCU main menu selection bot
  - Supports English and Spanish locales
  - Used in CCU main flow

- **`OFT_CCU_FAQ_Bot-9-4XOK5YAHB9-LexJson/`**
  - CCU FAQ bot for answering frequently asked questions
  - Integrates with Bedrock knowledge base
  - Supports English and Spanish locales

- **`OFT_CCU_GetReferenceNumber-14-VWPN1QBB0D-LexJson/`**
  - Bot for collecting reference numbers
  - Supports English and Spanish locales
  - Used in CCU reference number popup flow

- **`OFT-CCU-Language_Selection-5-CSZ1I9J3EN-LexJson/`**
  - Language selection bot (English/Spanish)
  - First bot in CCU flow to determine language preference

- **`CallBack-Bot-CCU-1-F1KPJIRNPC-LexJson/`**
  - Callback scheduling bot for CCU
  - Used for scheduling callbacks during off-hours

- **`PostCall-SurveyBot-CCU-1-QRTAO4QPGD-LexJson/`**
  - Post-call survey bot for CCU
  - Collects customer feedback after calls

### OFT (Office of Finance and Treasury) Unclaimed Property Bots

- **`OFT_Unclaimed_Property_MenuSelection-11-LCJPE4HVIA-LexJson/`**
  - Unclaimed Property main menu selection bot
  - Routes to different unclaimed property queues

- **`OFT_Unclaimed_Property_GetLetterID-3-TAK9CADSII-LexJson/`**
  - Bot for collecting letter IDs
  - Used in letter ID popup flow

- **`OFT_UProperty_LettersSubMenuSelection-2-KMPBHHWOVF-LexJson/`**
  - Letters submenu selection bot
  - Routes to specific letter type queues

- **`OFT_Unclaimed_Property_SMS_ConnectAgent-2-GDA0XODLYH-LexJson/`**
  - SMS bot for unclaimed property
  - Used for sending SMS notifications

- **`CallBack-Bot-UProperty-5-J2I0KCOLKX-LexJson/`**
  - Callback scheduling bot for Unclaimed Property

- **`PostCall-SurveyBot-UProperty-5-VCHA05DGEC-LexJson/`**
  - Post-call survey bot for Unclaimed Property

- **`SendSMS-Bot-UProperty-4-2KVYTTCAE7-LexJson/`**
  - SMS sending bot for Unclaimed Property

### DIFS (Department of Insurance and Financial Services) Bots

- **`DIFS_Menu_Selection_Bot-15-DD3G5XN8GJ-LexJson/`**
  - DIFS main menu selection bot
  - Routes to DIFS queues

- **`DIFS-FAQ-Bot-6-GBYUCU5HCJ-LexJson/`**
  - DIFS FAQ bot
  - Integrates with Bedrock knowledge base

- **`CallBack-Bot-DIFS-2-EKVUANJUPN-LexJson/`**
  - Callback scheduling bot for DIFS

- **`PostCall-SurveyBot-DIFS-1-CUDGGICVGV-LexJson/`**
  - Post-call survey bot for DIFS

- **`SendSMS-Bot-DIFS-3-IACDG1UW4S-LexJson/`**
  - SMS sending bot for DIFS

### Service Desk (OCIO) Bots

- **`OCIO_ServiceDesk_MenuSelection-14-R1RFWCVGJY-LexJson/`**
  - Service Desk main menu selection bot
  - Routes to service desk queues

- **`OCIO_ServiceDesk_OtherHelp-8-S7DOVBPNCT-LexJson/`**
  - Other help bot for service desk
  - Handles miscellaneous requests

- **`ServiceDesk-FAQ-Bot-4-977VPXUUFU-LexJson/`**
  - Service Desk FAQ bot
  - Integrates with Bedrock knowledge base

- **`ServiceDesk-CollectTicketDetails-3-WLYMEKVISJ-LexJson/`**
  - Ticket details collection bot
  - Collects information for Zendesk ticket creation

- **`SDTicketNumberStatus-9-2UTL8HJOI9-LexJson/`**
  - Ticket status check bot
  - Used in self-service status check flow

- **`CallBack-Bot-SD-1-9BTITIMHCG-LexJson/`**
  - Callback scheduling bot for Service Desk

- **`PostCall-SurveyBot-SD-1-3BVM0IGCZW-LexJson/`**
  - Post-call survey bot for Service Desk

- **`SendSMS-Bot-SD-2-HTQ1XGS3ZP-LexJson/`**
  - SMS sending bot for Service Desk

## Export Format

Each bot export follows the Lex V2 export format:

### Manifest.json

Contains metadata about the export:

```json
{
  "schemaVersion": "1.0",
  "exportType": "LEX",
  "exportFormat": "JSON",
  "exportDate": "2024-01-01T00:00:00Z",
  "exportedResources": [...]
}
```

### Bot.json

Contains bot-level configuration:

```json
{
  "botId": "...",
  "botName": "...",
  "description": "...",
  "roleArn": "...",
  "dataPrivacy": {...},
  "idleSessionTTLInSeconds": 300,
  "botStatus": "Available"
}
```

### BotLocales/{locale}/

Contains locale-specific configuration:

- **BotLocale.json**: Locale configuration (language code, voice settings)
- **Intents/**: Intent definitions
- **Slots/**: Slot type definitions
- **CustomVocabulary/**: Custom vocabulary items

## Bot Deployment

Bots are deployed via the Lex stack (`infra/stacks/lex_stack.py`) which:

1. Reads bot exports from this directory
2. Creates Lex V2 bots using CDK
3. Creates bot aliases as specified in `config/lex_specs.py`
4. Publishes bot/alias ARNs to SSM Parameter Store

## Bot-to-Domain Mapping

Bots are mapped to domains using `config/domain_resources.py`:

- **OFT domain**: CCU and Unclaimed Property bots
- **OFOS domain**: DIFS bots
- **OCIO domain**: Service Desk bots

The mapping uses `lex_folder_prefixes` to identify which bots belong to which domain.

## Bot Alias Configuration

Bot aliases are configured in `config/lex_specs.py`:

- Each bot can have multiple aliases (e.g., English and Spanish)
- Aliases are published to SSM Parameter Store
- Contact flows reference aliases via SSM parameters

## Adding New Bots

To add a new bot:

1. **Export from Lex Console**:
   - Go to Lex V2 console
   - Select bot → Export
   - Choose JSON format
   - Download export

2. **Add to Repository**:
   - Create folder: `{BotName}-{Version}-{BotId}-LexJson/`
   - Place export files in folder
   - Follow existing structure

3. **Update Configuration**:
   - Add bot spec to `config/lex_specs.py`
   - Add alias specs if needed
   - Update domain resources if bot belongs to a specific domain

4. **Update Project Profile**:
   - Add alias to `lex_alias_whitelist` in `config/project_profiles.py` if needed

## Bot Versioning

Bot exports include version numbers in the folder name. When updating a bot:

1. Export new version from Lex console
2. Create new folder with updated version number
3. Update bot spec in `config/lex_specs.py` if bot ID changed
4. Deploy via CDK (old version will be replaced)

## Bot Locales

Most bots support multiple locales:

- **en_US**: English (United States)
- **es_US**: Spanish (United States)

Locale-specific configurations are in `BotLocales/{locale}/` directories.

## Integration with Contact Flows

Bots are integrated into contact flows via:

1. **Lex Invoke Action**: Contact flows use "Invoke Amazon Lex" action
2. **SSM Parameter References**: Bot alias ARNs are resolved from SSM Parameter Store
3. **Attribute Mapping**: Bot responses are mapped to contact attributes

Example flow action:

```json
{
  "Type": "InvokeAmazonLex",
  "Parameters": {
    "BotAliasArn": "{{resolve:ssm:/connect/proj/env/lex/main-menu/alias}}",
    "InputAttributes": {
      "CustomerName": "{{ $.Attributes.CustomerName }}"
    }
  }
}
```

## Knowledge Base Integration

FAQ bots integrate with Bedrock knowledge bases:

- **OFT FAQ Bot**: Uses `oft-faq` knowledge base
- **DIFS FAQ Bot**: Uses `ofos-faq` knowledge base
- **Service Desk FAQ Bot**: Uses `ocio-faq` knowledge base

Knowledge bases are configured in `config/domain_resources.py` and deployed via `infra/stacks/bedrock_kb_stack.py`.

## Troubleshooting

### Bot Not Found

- Verify bot export folder exists in `lex_bots/`
- Check folder naming matches expected pattern
- Verify bot spec exists in `config/lex_specs.py`

### Alias Not Created

- Check alias spec exists in `config/lex_specs.py`
- Verify alias is in project profile's `lex_alias_whitelist`
- Check SSM parameter was created

### Bot Deployment Fails

- Verify bot JSON is valid
- Check IAM permissions for Lex bot creation
- Verify bot name doesn't conflict with existing bots

### Locale Issues

- Verify locale folder exists in `BotLocales/`
- Check locale code matches expected format (e.g., `en_US`)
- Verify locale configuration is valid

## How Lex Bots Are Used in Contact Flows

### Integration Pattern

Lex bots are invoked from contact flows using the "Invoke Amazon Lex" action. The flow processing pipeline (`infra/flows/`) automatically replaces hardcoded Lex bot/alias ARNs with SSM dynamic references.

### Flow Integration Example

```json
{
  "Type": "InvokeAmazonLex",
  "Parameters": {
    "BotAliasArn": "{{resolve:ssm:/connect/dc-ocfo/dev/lex/main-menu/alias}}",
    "InputAttributes": {
      "CustomerName": "{{ $.Attributes.CustomerName }}",
      "Language": "{{ $.Attributes.Language }}"
    }
  },
  "Transitions": {
    "NextAction": "HandleLexResponse",
    "Errors": [
      {
        "ErrorType": "LexError",
        "NextAction": "FallbackAction"
      }
    ]
  }
}
```

### SSM Parameter References

All Lex bot/alias ARNs are published to SSM Parameter Store under:
```
/connect/{project}/{environment}/lex/{bot-name}/alias
```

The flow processing pipeline automatically replaces hardcoded ARNs in flow templates with these SSM references.

### Bot Deployment Process

1. **Bot Export**: Bots are exported from Lex V2 console as JSON
2. **Repository Storage**: Exports stored in `lex_bots/` directory
3. **Configuration**: Bot specs defined in `infra/config/lex_specs.py`
4. **Domain Mapping**: Bots mapped to domains in `infra/config/domain_resources.py`
5. **CDK Deployment**: Bots deployed via Lex stack (if exists) or external references stack
6. **Alias Creation**: Aliases created per `LexAliasSpec` configuration
7. **SSM Publishing**: Alias ARNs published to SSM Parameter Store

### Bot Usage by Domain

#### OFT Domain (CCU + Unclaimed Property)

**CCU Bots**:
- **`CcuMainMenu`** (`lex_ccu_main_menu`): Main menu selection (English)
- **`CcuMainMenuEs`** (`lex_ccu_main_menu_es`): Main menu selection (Spanish)
- **`CcuFaq`** (`lex_ccu_faq_alias`, `lex_ccu_faq_es_alias`): FAQ bot (English/Spanish)
- **`LanguageSelection`** (`lex_language_selection`): Language selection
- **`CcuReferenceNumber`** (`lex_reference_number_en`, `lex_reference_number_es`): Reference number collection (English/Spanish)
- **`CallbackBot`** (`lex_callback_alias`): Callback scheduling

**Unclaimed Property Bots**:
- **`OftMenu`** (`lex_oft_menu_alias`): Unclaimed Property menu selection
- **`GetLetterId`** (`lex_get_letter_id`): Letter ID collection
- **`CallbackBot`** (`lex_callback_alias`): Callback scheduling

**Used In**:
- `OFT-CCU-MainFlow.json`: Language selection, main menu, FAQ
- `OFT-CCU-ReferenceNumber-Popup-Flow.json`: Reference number collection
- `OFT-UProperty-Main-Flow.json`: Menu selection, letter ID collection

#### OFOS Domain (DIFS)

**DIFS Bots**:
- **`QicDifs`** (`lex_qic_difs`): Query Intent Classification for DIFS
- **`CallbackBot`** (`lex_callback_alias`): Callback scheduling

**Used In**:
- `OFOS-DIFS-Main-Flow.json`: Intent classification

#### OCIO Domain (Service Desk)

**Service Desk Bots**:
- **`QicServiceDesk`** (`lex_qic_service_desk`): Query Intent Classification for Service Desk
- **`SdMainMenu`** (`lex_sd_main_menu`): Service Desk main menu
- **`SdOtherHelp`** (`lex_sd_other_help`): Other help bot
- **`SdTicketDetails`** (`lex_sd_ticket_details`): Ticket details collection
- **`CallbackBot`** (`lex_callback_alias`): Callback scheduling

**Used In**:
- `OCIO-SD-MainFlow.json`: Intent classification, main menu, other help
- `OCIO-SD-TicketDetails-Popup-Flow.json`: Ticket details collection

### Knowledge Base Integration

FAQ bots integrate with Bedrock knowledge bases:

- **OFT FAQ Bot**: Uses `oft-faq` knowledge base (Titan Embed Text v2)
- **DIFS FAQ Bot**: Uses `ofos-faq` knowledge base (Titan Embed Text v2)
- **Service Desk FAQ Bot**: Uses `ocio-faq` knowledge base (Titan Embed Text v2)

Knowledge bases are:
- Configured in `infra/config/domain_resources.py`
- Deployed via `infra/stacks/bedrock_kb_stack.py`
- Linked to Lex bots via `lambda/lex_kb_linker/` custom resource

### Bot Invocation Flow

```
Contact Flow
    ↓
[Invoke Amazon Lex Action]
    ↓
Lex Bot (synchronous)
    ↓
[Process User Input]
    ↓
[Return Intent/Slots]
    ↓
Contact Flow (routes based on intent)
```

### Bot Response Handling

Contact flows handle Lex bot responses via:

- **Intent Matching**: Routes based on detected intent
- **Slot Filling**: Collects required slots via prompts
- **Error Handling**: Handles Lex errors (no match, timeout, etc.)
- **Confirmation**: Handles intent confirmation if configured

### Bot Locales

Most bots support multiple locales:

- **`en_US`**: English (United States) - Primary locale
- **`es_US`**: Spanish (United States) - Secondary locale for CCU flows

Locale-specific configurations are in `BotLocales/{locale}/` directories.

### Bot Alias Configuration

Bot aliases are configured in `infra/config/lex_specs.py`:

- **Alias Names**: Physical alias names in Lex (e.g., `ccu-mainmenu-en`)
- **SSM Keys**: Logical keys for SSM parameters (e.g., `lex_ccu_main_menu`)
- **Attribute Keys**: Connect attribute keys that reference aliases
- **Legacy ARNs**: Legacy alias ARNs for migration support

### Bot Versioning

- **Bot Versions**: Bots use `DRAFT` version during development
- **Alias Versions**: Aliases point to specific bot versions
- **Export Format**: Bot exports include version numbers in folder names
- **Deployment**: CDK deploys bots and creates aliases pointing to latest versions

### Monitoring and Debugging

- **CloudWatch Logs**: Bot conversations logged to CloudWatch
- **CloudWatch Metrics**: Bot invocations, errors, fulfillment
- **Lex Console**: Test bots directly in Lex console
- **SSM Parameters**: Bot/alias ARNs published for flow reference

## Related Documentation

- See `infra/config/lex_specs.py` for bot and alias specifications
- See `infra/config/domain_resources.py` for domain-to-bot mapping
- See `infra/stacks/README.md` for bot deployment logic
- See `infra/flows/README.md` for flow processing pipeline
- See `lambda/lex_kb_linker/` for knowledge base linking
- See AWS Lex V2 documentation for bot export/import format

