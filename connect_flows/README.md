# Connect Flows

This directory contains Amazon Connect contact flow templates exported from the Connect UI. These JSON templates are processed by the CDK infrastructure to create environment-aware flows.

## Overview

Contact flows define the customer experience in Amazon Connect. This directory contains flow templates organized by domain (OFT, OFOS, OCIO, OTR) that are transformed and deployed via the CDK infrastructure.

## Directory Structure

```
connect_flows/
├── oft/                    # OFT domain flows (CCU + Unclaimed Property)
│   ├── OFT-CCU-MainFlow.json
│   ├── OFT-CCU-Customer-Queue.json
│   ├── OFT-CCU-ReferenceNumber-Popup-Flow.json
│   ├── OFT-UProperty-Main-Flow.json
│   ├── OFT-UProperty-Customer-Queue-Flow.json
│   ├── OFT-UProperty-Letter-ID-Popup-Flow.json
│   └── ... (modules and survey flows)
├── ofos/                   # OFOS domain flows (DIFS)
│   ├── OFOS-DIFS-Main-Flow.json
│   ├── OFOS-DIFS-Customer-Queue-Flow.json
│   └── ... (modules and survey flows)
├── ocio/                   # OCIO domain flows (Service Desk)
│   ├── OCIO-SD-MainFlow.json
│   ├── OCIO-SD-Customer-Queue.json
│   ├── OCIO-SD-SelfService-StatusCheck-Flow.json
│   └── ... (modules and survey flows)
├── otr/                    # OTR domain flows (shared resources)
│   └── OCFO-Agent-Whisper-Flow.json
└── *.md                    # Domain resource documentation
```

## Flow Types

### Main Flows

Main contact flows that handle initial customer interactions:

- **`OFT-CCU-MainFlow.json`**: CCU (Central Collection Unit) main flow
- **`OFT-UProperty-Main-Flow.json`**: Unclaimed Property main flow
- **`OFOS-DIFS-Main-Flow.json`**: DIFS (Department of Insurance and Financial Services) main flow
- **`OCIO-SD-MainFlow.json`**: Service Desk main flow

### Customer Queue Flows

Flows that handle queued contacts:

- **`OFT-CCU-Customer-Queue.json`**: CCU customer queue flow
- **`OFT-UProperty-Customer-Queue-Flow.json`**: Unclaimed Property customer queue flow
- **`OFOS-DIFS-Customer-Queue-Flow.json`**: DIFS customer queue flow
- **`OCIO-SD-Customer-Queue.json`**: Service Desk customer queue flow

### Popup Flows

Flows invoked from other flows for specific tasks:

- **`OFT-CCU-ReferenceNumber-Popup-Flow.json`**: Collects reference numbers
- **`OFT-UProperty-Letter-ID-Popup-Flow.json`**: Collects letter IDs
- **`OCIO-SD-TicketDetails-Popup-Flow.json`**: Collects ticket details

### Self-Service Flows

Flows for customer self-service:

- **`OCIO-SD-SelfService-StatusCheck-Flow.json`**: Ticket status check flow

### Shared Flows

Flows used across multiple domains:

- **`OCFO-Agent-Whisper-Flow.json`**: Agent whisper flow (used by all domains)

### Survey Flows

Post-call survey flows:

- **`OFT-CCU-Survey-Flow.json`**: CCU survey flow
- **`OFT-UProperty-Survey-Flow.json`**: Unclaimed Property survey flow
- **`OFOS-DIFS-Survey-Flow.json`**: DIFS survey flow
- **`OCIO-SD-Survey-Flow.json`**: Service Desk survey flow

## Modules

Reusable flow components that can be invoked from multiple flows:

### Broadcast Modules

- **`OFT-CCU-BroadcastModule.json`**: CCU broadcast announcements
- **`OFT-UProperty-Broadcast-Module.json`**: Unclaimed Property broadcast announcements
- **`OFOS-DIFS-Broadcast-Module.json`**: DIFS broadcast announcements
- **`OCIO-SD-BroadcastModule.json`**: Service Desk broadcast announcements

### Emergency/Weather Modules

- **`OFT-CCU-Emergency-Weather Module.json`**: CCU emergency/weather announcements
- **`OFT-UProperty-Emergency-Weather-Module.json`**: Unclaimed Property emergency/weather announcements
- **`OFOS-DIFS-Emergency-Weather-Module.json`**: DIFS emergency/weather announcements
- **`OCIO-SD-Emergency-Weather Module.json`**: Service Desk emergency/weather announcements

### SMS Modules

- **`OFT-CCU-SMS-Module.json`**: CCU SMS sending
- **`OFT-UProperty-SMS-Module.json`**: Unclaimed Property SMS sending
- **`OFOS-DIFS-SMS-Module.json`**: DIFS SMS sending
- **`OCIO-SD-SMS-Module.json`**: Service Desk SMS sending

### Specialized Modules

- **`OFT-CCU-ReferenceNumberModule.json`**: CCU reference number collection
- **`OFT-UProperty-GetLetterID-Module.json`**: Unclaimed Property letter ID collection
- **`OCIO-SD-Zendesk-Ticket-Creation-Module.json`**: Service Desk Zendesk ticket creation

## Flow Processing

Flows are processed by the CDK infrastructure using the flow processing pipeline (`infra/flows/`):

1. **ARN Replacement**: Hardcoded ARNs are replaced with SSM dynamic references
2. **Attribute Rewriting**: Queue, module, and Lex bot references are updated
3. **Prompt Rewriting**: Prompt text is replaced with SSM parameter references
4. **Hours Rewriting**: Hours of operation ARNs are replaced with SSM references
5. **Action Normalization**: Action identifiers are sanitized
6. **Metadata Cleaning**: Editor-specific metadata is removed

See `infra/flows/README.md` for detailed documentation.

## Domain Mapping

Flows are mapped to domains in `infra/config/domain_resources.py`:

### OFT Domain (`oft/`)

**Flows**:
- `OCFO-CCU-MainFlow` → `OFT-CCU-MainFlow.json`
- `OCFO-CCU-Customer-Queue` → `OFT-CCU-Customer-Queue.json`
- `OCFO-CCU-ReferenceNumber-Popup-Flow` → `OFT-CCU-ReferenceNumber-Popup-Flow.json`
- `OCFO-OFT-Unclaimed-Property-Flow` → `OFT-UProperty-Main-Flow.json`
- `OCFO-OFT-Unclaimed-Property-Customer-Queue` → `OFT-UProperty-Customer-Queue-Flow.json`
- `OCFO-OFT-Unclaimed-Property-Letter-ID-Popup-Flow` → `OFT-UProperty-Letter-ID-Popup-Flow.json`
- `OCFO-Agent-Whisper-Flow` → `otr/OCFO-Agent-Whisper-Flow.json` (shared)

**Modules**:
- `BroadcastModule` → `OFT-CCU-BroadcastModule.json` or `OFT-UProperty-Broadcast-Module.json`
- `Emergency-Weather Module` → `OFT-CCU-Emergency-Weather Module.json` or `OFT-UProperty-Emergency-Weather-Module.json`
- `SMS-Module` → `OFT-CCU-SMS-Module.json` or `OFT-UProperty-SMS-Module.json`
- `OFT-CCU-ReferenceNumberModule` → `OFT-CCU-ReferenceNumberModule.json`
- `OFT-Unclaimed-Property-GetLetterID-Module` → `OFT-UProperty-GetLetterID-Module.json`

**Survey Template**: `OFT-UProperty-Survey-Flow.json`

### OFOS Domain (`ofos/`)

**Flows**:
- `OCFO-DIFS-Customer-Queue` → `OFOS-DIFS-Customer-Queue-Flow.json`
- `OCFO-Agent-Whisper-Flow` → `otr/OCFO-Agent-Whisper-Flow.json` (shared)

**Modules**:
- `BroadcastModule` → `OFOS-DIFS-Broadcast-Module.json`
- `Emergency-Weather Module` → `OFOS-DIFS-Emergency-Weather-Module.json`
- `SMS-Module` → `OFOS-DIFS-SMS-Module.json`

**Survey Template**: `OFOS-DIFS-Survey-Flow.json`

### OCIO Domain (`ocio/`)

**Flows**:
- `OCFO-OCIO-Service-Desk-Flow` → `OCIO-SD-MainFlow.json`
- `OCFO-OCIO-SD-SelfService-StatusCheck` → `OCIO-SD-SelfService-StatusCheck-Flow.json`
- `OCFO-Service-Desk-Customer-Queue` → `OCIO-SD-Customer-Queue.json`
- `OCFO-Agent-Whisper-Flow` → `otr/OCFO-Agent-Whisper-Flow.json` (shared)

**Modules**:
- `BroadcastModule` → `OCIO-SD-BroadcastModule.json`
- `Emergency-Weather Module` → `OCIO-SD-Emergency-Weather Module.json`
- `SMS-Module` → `OCIO-SD-SMS-Module.json`
- `OCIO-SD-Zendesk-Ticket-Creation-Module` → `OCIO-SD-Zendesk-Ticket-Creation-Module.json`

**Survey Template**: `OCIO-SD-Survey-Flow.json`

### OTR Domain (`otr/`)

**Flows**:
- `OCFO-Agent-Whisper-Flow` → `OCFO-Agent-Whisper-Flow.json` (shared across all domains)

## Adding New Flows

### Exporting from Connect UI

1. Open flow in Connect UI
2. Click "Export flow" (or use API)
3. Save as JSON file

### Adding to Repository

1. Place flow JSON in appropriate domain directory:
   - `connect_flows/oft/` for OFT flows
   - `connect_flows/ofos/` for OFOS flows
   - `connect_flows/ocio/` for OCIO flows
   - `connect_flows/otr/` for shared flows

2. Update `infra/config/domain_resources.py`:
   ```python
   DomainResources(
       slug="oft",
       flow_files={
           "YourNewFlow": "connect_flows/oft/YourNewFlow.json",
           # ... existing flows
       },
       # ...
   )
   ```

3. Update `infra/config/project_profiles.py` if flow should be conditionally deployed:
   ```python
   FlowFeatureSet(
       extra_flow_whitelist=frozenset({"YourNewFlow"}),
       # ...
   )
   ```

4. Deploy via CDK

## Flow Dependencies

Flows can reference:

- **Lambda Functions**: Via SSM parameters (e.g., `/connect/proj/env/lambda/faq-content/arn`)
- **Lex Bots**: Via SSM parameters (e.g., `/connect/proj/env/lex/main-menu/alias`)
- **Queues**: Via SSM parameters (e.g., `/connect/proj/env/queue/basic`)
- **Hours of Operation**: Via SSM parameters (e.g., `/connect/proj/env/hours/ccu`)
- **Modules**: Via SSM parameters (e.g., `/connect/proj/env/module/broadcast`)
- **Other Flows**: Via SSM parameters (e.g., `/connect/proj/env/flow/main`)

All references are resolved at deployment time via the flow processing pipeline.

## Flow Naming Conventions

- **Main Flows**: `{Domain}-{Service}-MainFlow.json` (e.g., `OFT-CCU-MainFlow.json`)
- **Customer Queue Flows**: `{Domain}-{Service}-Customer-Queue.json` (e.g., `OFT-CCU-Customer-Queue.json`)
- **Popup Flows**: `{Domain}-{Service}-{Purpose}-Popup-Flow.json` (e.g., `OFT-CCU-ReferenceNumber-Popup-Flow.json`)
- **Modules**: `{Domain}-{Service}-{ModuleType}Module.json` (e.g., `OFT-CCU-BroadcastModule.json`)
- **Survey Flows**: `{Domain}-{Service}-Survey-Flow.json` (e.g., `OFT-CCU-Survey-Flow.json`)
- **OCIO Service Desk**: Amazon Connect exports the main flow as `OCIO-SD-MainFlow` (without the extra hyphen). The configuration files use that exact name.

## Resource Documentation

Each domain has resource documentation files:

- **`OFT - CCU Connect Resources.md`**: CCU resources (flows, modules, queues, Lex bots, hours)
- **`OFT - UProperty Connect Resources.md`**: Unclaimed Property resources
- **`OFOS - DIFS Connect Resources.md`**: DIFS resources
- **`OCIO - SD Connect Resources.md`**: Service Desk resources

These files document:
- Flows and customer queues
- Modules
- Queues and routing profiles
- Security profiles
- Tags
- Lex bots
- Hours of operation
- Lambda functions

## Troubleshooting

### Flow Not Deployed

- Verify flow is listed in `domain_resources.py` `flow_files`
- Check flow is included in project profile's `FlowFeatureSet`
- Ensure flow JSON is valid and in correct directory

### ARNs Not Replaced

- Check flow processing pipeline logs
- Verify ARN mappings exist in `contact_flows_stack.py`
- Ensure SSM parameters exist for referenced resources

### Flow References Missing Resources

- Verify dependent resources are deployed first
- Check SSM parameter names match expected pattern
- Ensure resources are in project profile whitelists

## Related Documentation

- **Flow Processing Pipeline**: See `infra/flows/README.md`
- **Domain Configuration**: See `infra/config/README.md`
- **Stack Deployment**: See `infra/stacks/README.md`
- **Lambda Functions**: See `../lambda/README.md`
- **Lex Bots**: See `../lex_bots/README.md`

