# Configuration Module

> **See also**: [Infrastructure README](../README.md) for overview of the entire infrastructure module.

This directory contains declarative configuration that defines how Amazon Connect resources are organized and deployed across different domains and projects.

## Overview

The `config` module provides centralized configuration for:
- **Domain Resources**: Maps Connect domains (oft, ofos, ocio, otr) to their associated flow templates, modules, Lex bots, and knowledge bases
- **Project Profiles**: Defines deployment profiles for logical projects with feature flags, whitelists, and dependencies
- **Lex Bot Specifications**: Central catalog of Lex V2 bot and alias metadata

## Files

### `domain_resources.py`

**Purpose**: Declarative mapping that ties Connect domains to flow and module templates, Lex bots, and knowledge bases.

**Key Components**:

- **`KnowledgeBaseSpec`**: Dataclass describing a Bedrock knowledge base required for a domain
  - `slug`: Unique identifier for the knowledge base
  - `description`: Human-readable description
  - `source_prefix`: S3 prefix for knowledge base sources
  - `embedding_model_arn`: ARN of the embedding model to use

- **`DomainResources`**: Dataclass mapping a domain to its resources
  - `slug`: Domain identifier (oft, ofos, ocio, otr)
  - `flow_root`: Base path to flow templates (relative to repo root)
  - `module_files`: Mapping of module logical names to JSON template paths
  - `flow_files`: Mapping of flow logical names to JSON template paths
  - `survey_template`: Optional path to survey flow template
  - `lex_folder_prefixes`: Tuple of prefixes used to identify Lex bot folders for this domain
  - `knowledge_bases`: Tuple of KnowledgeBaseSpec instances
  - `legacy_kb_arn_map`: Mapping of legacy knowledge base ARNs to new slugs

- **`DOMAIN_RESOURCES`**: Dictionary mapping domain slugs to DomainResources instances

**Domains Configured**:

1. **`oft`** (Office of Finance and Treasury)
   - CCU (Central Collection Unit) and Unclaimed Property workloads
   - Flow templates: Main flows, customer queues, popup flows
   - Modules: Broadcast, Emergency/Weather, SMS, Reference Number, Get Letter ID
   - Lex bots: CCU menu, FAQ, language selection, OFT menu, reference number, callback, survey
   - Knowledge base: `oft-faq` (Titan Embed Text v2)

2. **`ofos`** (Office of Finance and Operations Support)
   - DIFS (Department of Insurance and Financial Services) workload
   - Flow templates: Customer queue, agent whisper
   - Modules: Broadcast, Emergency/Weather, SMS
   - Lex bots: DIFS menu, FAQ, callback, survey, SMS
   - Knowledge base: `ofos-faq` (Titan Embed Text v2)

3. **`ocio`** (Office of the Chief Information Officer)
   - Service Desk workload
   - Flow templates: Main flow, self-service status check, customer queue
   - Modules: Broadcast, Emergency/Weather, SMS, Zendesk ticket creation
   - Lex bots: Service Desk menu, FAQ, ticket details, other help, callback, survey, SMS
   - Knowledge base: `ocio-faq` (Titan Embed Text v2)

4. **`otr`** (Office of Technology Resources)
   - Shared resources placeholder
   - Flow templates: Agent whisper flow only
   - No modules or Lex bots configured

**Functions**:

- `get_domain_resources(domain: str) -> DomainResources`: Retrieves domain resources for a given domain slug
- `infer_domain_from_lex_folder(folder_name: str) -> str | None`: Best-effort inference of domain from Lex export folder name

**Usage Example**:
```python
from config.domain_resources import get_domain_resources

# Get resources for OFT domain
oft_resources = get_domain_resources("oft")
print(oft_resources.flow_files)  # Dictionary of flow name -> file path
print(oft_resources.lex_folder_prefixes)  # Tuple of prefixes
```

---

### `project_profiles.py`

**Purpose**: Defines complete deployment profiles for logical projects (ofos, oft, ocio, otr) with feature flags and resource whitelists.

**Key Components**:

- **`FlowFeatureSet`**: Flags describing which logical flow families should be deployed
  - `include_ccu`: Deploy CCU main flow
  - `include_ccu_customer_queue`: Deploy CCU customer queue flow
  - `include_oft`: Deploy OFT Unclaimed Property flow
  - `include_oft_customer_queue`: Deploy OFT customer queue flow
  - `include_service_desk`: Deploy Service Desk flows
  - `dependency_flows`: Set of flow names that must be deployed as dependencies
  - `extra_flow_whitelist`: Set of additional flow names to deploy

- **`ProjectProfile`**: Complete deployment profile for a project
  - `project_name`: Logical project name (e.g., "oft.aws")
  - `flow_features`: FlowFeatureSet instance
  - `queue_whitelist`: Set of queue names to deploy
  - `hours_whitelist`: Set of hours of operation names to deploy
  - `lex_alias_whitelist`: Set of Lex alias names to deploy
  - `lambda_whitelist`: Set of Lambda function names to deploy
  - `description`: Human-readable description

- **`CORE_LAMBDAS`**: Set of Lambda functions required for all projects
  - `faq-content-retrieval-function`
  - `ocfo-prompts-lambda`

- **`PROJECT_PROFILES`**: Dictionary mapping project names to ProjectProfile instances

**Projects Configured**:

1. **`ofos.aws`** - DIFS workload
   - Flows: DIFS customer queue, agent whisper
   - Queues: DIFSGeneralQueue, DIFS_CallbackQueue, BasicQueue
   - Hours: ccu, ccu_callback
   - Lex: lex_qic_difs, lex_callback_alias
   - Lambdas: Core + connect-qic-dynamic-agent

2. **`oft.aws`** - OFT + CCU workloads
   - Flows: CCU main, CCU customer queue, OFT main, OFT customer queue, reference number popup, letter ID popup
   - Queues: CarBootQueue, DMVQueue, OtherQueue, SearchQueue, ClaimsPropertyQueue, HolderReportQueue, AuditLetterQueue, OtherLettersQueue, OFT_UnclaimedProperty_CallbackQueue, BasicQueue
   - Hours: ccu, ccu_callback, oft, oft_callback
   - Lex: Multiple aliases for CCU menu (EN/ES), FAQ (EN/ES), language selection, OFT menu, letter ID, reference number (EN/ES), callback
   - Lambdas: Core + connect-qic-dynamic-agent

3. **`ocio.aws`** - OCIO Service Desk workloads
   - Flows: Service Desk main, self-service status check, customer queue
   - Queues: OCFO_SD_ApplicationRequest, OCFO_SD_EquipmentRequest, OCFO_SD_OtherRequests, OCFO_SD_VIPQueue, OCFO_SD_VPNQuery, OCFO_SD_StatusCheck, ServiceDeskDefaultQueue, OFT_UnclaimedProperty_CallbackQueue, BasicQueue
   - Hours: ocio, ocio_callback
   - Lex: lex_qic_service_desk, lex_sd_main_menu, lex_sd_other_help, lex_sd_ticket_details, lex_callback_alias
   - Lambdas: Core + connect-qic-dynamic-agent, vip-check-lambda, zendesk-ticket-status-check-lambda

4. **`otr.aws`** - OTR shared resources placeholder
   - Minimal configuration (core lambdas only)

**Functions**:

- `require_profile(project_name: str) -> ProjectProfile`: Retrieves project profile, raising ValueError if not found

**Usage Example**:
```python
from config.project_profiles import require_profile

# Get profile for OFT project
oft_profile = require_profile("oft.aws")
print(oft_profile.flow_features.include_ccu)  # True
print(oft_profile.queue_whitelist)  # Set of queue names
```

---

### `lex_specs.py`

**Purpose**: Central catalog for Lex V2 bot and alias metadata used across all domains.

**Key Components**:

- **`LexAliasSpec`**: Represents an alias that should be created for a Lex bot
  - `key`: Logical key for referencing the alias (used in SSM parameter names)
  - `param_suffix`: SSM parameter path suffix (e.g., "lex/ccu/mainmenu/aliasOrBot")
  - `alias_name`: Physical alias name in Lex (e.g., "ccu-mainmenu-en")
  - `attribute_keys`: Tuple of Connect attribute keys that reference this alias
  - `legacy_arns`: Tuple of legacy Lex alias ARNs for migration

- **`LexBotSpec`**: Represents a Lex bot definition
  - `logical_name`: Logical name for the bot (e.g., "CcuMainMenu")
  - `bot_id`: Optional bot ID (if bot already exists)
  - `bot_name_suffix`: Suffix for bot name (e.g., "ccu-main-menu")
  - `alias_specs`: Tuple of LexAliasSpec instances
  - `locales`: Tuple of supported locales (default: ("en_US",))
  - `idle_session_ttl`: Idle session timeout in seconds (default: 300)

- **`LEX_BOT_SPECS`**: Tuple of all LexBotSpec instances

**Bots Configured**:

1. **CCU Main Menu** (English + Spanish)
   - Bot ID: `00XJ0SQDIM`
   - Aliases: `lex_ccu_main_menu` (EN), `lex_ccu_main_menu_es` (ES)

2. **CCU FAQ** (English + Spanish)
   - Bot ID: `47RGPFICWG`
   - Aliases: `lex_ccu_faq_alias` (EN), `lex_ccu_faq_es_alias` (ES)

3. **Language Selection**
   - Bot ID: `J0UZRSYJYF`
   - Alias: `lex_language_selection`

4. **OFT Menu**
   - Bot ID: `GMDZOTMTJI`
   - Alias: `lex_oft_menu_alias`

5. **Get Letter ID**
   - Bot ID: `LGMWUQBUQ3`
   - Alias: `lex_get_letter_id`

6. **CCU Reference Number** (English + Spanish)
   - Bot ID: `EQE9XDVGCZ`
   - Aliases: `lex_reference_number_en`, `lex_reference_number_es`

7. **QiC Service Desk**
   - Bot ID: `WONQ6G3M35`
   - Alias: `lex_qic_service_desk`

8. **Service Desk Main Menu**
   - Bot ID: `FVQ3ZTNMMO`
   - Alias: `lex_sd_main_menu`

9. **Service Desk Other Help**
   - Bot ID: `SOVM3TGXHB`
   - Alias: `lex_sd_other_help`

10. **Zendesk Ticket Details**
    - Bot ID: `WDO1IM5KLI`
    - Alias: `lex_sd_ticket_details`

11. **Global Callback Bot**
    - Bot ID: `T2IBMPC1MG`
    - Alias: `lex_callback_alias`

12. **QiC DIFS**
    - Bot ID: `TENC0GAVYV`
    - Alias: `lex_qic_difs`

13. **SMS Bot** (future use)
    - Bot ID: `PJ9IGDOXOY`
    - Alias: `lex_sms_bot`

**Functions**:

- `iter_alias_specs() -> Iterator[tuple[LexBotSpec, LexAliasSpec]]`: Iterates over every alias while preserving bot context

**Usage Example**:
```python
from config.lex_specs import LEX_BOT_SPECS, iter_alias_specs

# Iterate over all bot/alias combinations
for bot_spec, alias_spec in iter_alias_specs():
    print(f"Bot: {bot_spec.logical_name}, Alias: {alias_spec.alias_name}")

# Find a specific bot
ccu_main_menu = next(bot for bot in LEX_BOT_SPECS if bot.logical_name == "CcuMainMenu")
print(ccu_main_menu.bot_id)  # "00XJ0SQDIM"
```

---

## Design Principles

1. **Declarative Configuration**: All configuration is data-driven, making it easy to add new domains, projects, or bots without code changes
2. **Domain Isolation**: Each domain has its own set of flows, modules, and Lex bots
3. **Legacy ARN Mapping**: Supports migration from hardcoded ARNs to SSM parameter references
4. **Type Safety**: Uses dataclasses with type hints for better IDE support and runtime validation

## Adding New Resources

### Adding a New Domain

1. Add a new `DomainResources` entry to `DOMAIN_RESOURCES` in `domain_resources.py`
2. Define flow files, module files, Lex folder prefixes, and knowledge bases
3. Update `infer_domain_from_lex_folder()` if needed

### Adding a New Project Profile

1. Add a new `ProjectProfile` entry to `PROJECT_PROFILES` in `project_profiles.py`
2. Configure flow features, queue/hours/Lex/lambda whitelists
3. Ensure required dependencies are included

### Adding a New Lex Bot

1. Add a new `LexBotSpec` entry to `LEX_BOT_SPECS` in `lex_specs.py`
2. Define bot metadata and alias specifications
3. Include legacy ARNs if migrating from existing bots

## Related Documentation

- See `../flows/README.md` for how domain resources are used in flow processing
- See `../stacks/README.md` for how project profiles are used in stack deployment
- See `../../lex_bots/README.md` for Lex bot export structure

