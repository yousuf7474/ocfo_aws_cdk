# SSM Parameters Reference Guide

This document catalogs all AWS Systems Manager (SSM) Parameter Store parameters created and used by the CDK infrastructure for Lex bots, Lambda functions, Contact Flows, Queues, Modules, Hours of Operation, and related resources.

## Parameter Naming Convention

All SSM parameters follow the pattern:
```
/connect/{project}/{environment_name}/{resource_type}/{resource_name}/{attribute}
```

Where:
- `{project}` - Project identifier (e.g., `dc-ocfo`, `sc-ocfo`)
- `{environment_name}` - Environment name (e.g., `dev`, `prod`)
- `{resource_type}` - Type of resource (e.g., `lambda`, `lex`, `flow`, `queue`, `module`, `hours`)
- `{resource_name}` - Specific resource identifier
- `{attribute}` - Optional attribute (e.g., `arn`, `id`)

---

## 1. Lambda Function Parameters

Lambda functions publish their ARNs to SSM for use in Contact Flows and other resources.

### Required Lambda Functions

| Lambda Function | SSM Parameter Path | Created By | Description |
|----------------|-------------------|------------|-------------|
| `faq-content-retrieval-function` | `/connect/{project}/{environment_name}/lambda/faq-content/arn` | `LambdaStack` | FAQ content retrieval from DynamoDB/S3 |
| `ocfo-prompts-lambda` | `/connect/{project}/{environment_name}/lambda/ocfo-prompts/arn` | `LambdaStack` | Dynamic greeting prompts |

### Optional Lambda Functions

| Lambda Function | SSM Parameter Path | Created By | Description |
|----------------|-------------------|------------|-------------|
| `ad-integration-api` | `/connect/{project}/{environment_name}/lambda/ad-integration/arn` | `LambdaStack` | Active Directory/Oomnitza integration |
| `vip-check-lambda` | `/connect/{project}/{environment_name}/lambda/vip-check/arn` | `LambdaStack` | VIP status validation for routing |
| `zendesk-ticket-status-check-lambda` | `/connect/{project}/{environment_name}/lambda/zendesk-status/arn` | `LambdaStack` | Zendesk ticket status queries |
| `connect-qic-dynamic-agent` | `/connect/{project}/{environment_name}/lambda/qic-dynamic-agent/arn` | `LambdaStack` | Query Intent Classification |
| `{custom-name}` | `/connect/{project}/{environment_name}/lambda/{custom-name}/arn` | `LambdaStack` | Additional discovered Lambda functions |

### Lambda ARN Mapping in Contact Flows

Contact flows map legacy Lambda ARNs to SSM parameters. The following legacy ARNs are automatically replaced:

**Account 648867426675 (us-west-2) - Legacy:**
- `arn:aws:lambda:us-west-2:648867426675:function:dc-ocfo-faq-content-retrieval-function`
- `arn:aws:lambda:us-west-2:648867426675:function:dc-ocfo-dev-faq-content-retrieval-function`
- `arn:aws:lambda:us-west-2:648867426675:function:dc-ocfo-dev-vip-check-lambda`
- `arn:aws:lambda:us-west-2:648867426675:function:vip-check-lambda`
- `arn:aws:lambda:us-west-2:648867426675:function:connect-qic-dynamic-agent`
- `arn:aws:lambda:us-west-2:648867426675:function:dc-ocfo-dev-zendesk-ticket-status-check-lambda`
- `arn:aws:lambda:us-west-2:648867426675:function:zendesk-ticket-status-check-lambda`
- `arn:aws:lambda:us-west-2:648867426675:function:ocfo-prompts-lambda`
- `arn:aws:lambda:us-west-2:648867426675:function:ad-integration-api`

**Account 538393771272 (us-east-1) - New:**
- `arn:aws:lambda:us-east-1:538393771272:function:dc-ocfo-callrecording-controls*`
- `arn:aws:lambda:us-east-1:538393771272:function:dc-ocfo-zendesk-ticket-creation-lambda-test*`
- `arn:aws:lambda:us-east-1:538393771272:function:DCSendSMS-MultipleInstances*`
- `arn:aws:lambda:us-east-1:538393771272:function:ocfo-dc-cdk-dev-zendesk-ticket-status-check-lambda*`
- `arn:aws:lambda:us-east-1:538393771272:function:sc-ocfo-dev-vip-check-lambda*`
- `arn:aws:lambda:us-east-1:538393771272:function:ocfo-phone-number-validation*`
- `arn:aws:lambda:us-east-1:538393771272:function:ocfo-phone-number-validation-SMS*`

---

## 2. Lex Bot Parameters

Lex bots are deployed separately via `deploy-lex-bots.ps1` script, which creates SSM parameters. The CDK infrastructure looks up these parameters.

### Lex Bot Alias Parameters

Lex bot aliases are stored with the pattern:
```
/connect/{project}/{environment_name}/lex/{domain}/{bot_type}/{alias_type}/alias
```

### OFT Domain (CCU + Unclaimed Property) Lex Bots

| Bot Name | Alias Key | SSM Parameter Path | Description |
|----------|-----------|-------------------|-------------|
| OFT-CCU-FAQ-Bot | `lex_oft_ccu_faq` | `/connect/{project}/{env}/lex/oft/ccu/faq/alias` | CCU FAQ bot |
| OFT-CCU-GetReferenceNumber | `lex_oft_ccu_reference_number` | `/connect/{project}/{env}/lex/oft/ccu/reference-number/alias` | Reference number collection |
| OFT-CCU-Language-Selection | `lex_oft_ccu_language` | `/connect/{project}/{env}/lex/oft/ccu/language/alias` | Language selection |
| OFT-CCU-MenuSelection | `lex_oft_ccu_menu` | `/connect/{project}/{env}/lex/oft/ccu/menu/alias` | CCU menu navigation |
| CallBack-Bot-CCU | `lex_oft_ccu_callback` | `/connect/{project}/{env}/lex/oft/ccu/callback/alias` | CCU callback bot |
| PostCall-SurveyBot-CCU | `lex_oft_ccu_survey` | `/connect/{project}/{env}/lex/oft/ccu/survey/alias` | CCU survey bot |
| OFT-CCU-SMS-Bot | `lex_oft_ccu_sms` | `/connect/{project}/{env}/lex/oft/ccu/sms/alias` | CCU SMS bot |
| OFT-UProperty-MenuSelection | `lex_oft_uproperty_menu` | `/connect/{project}/{env}/lex/oft/uproperty/menu/alias` | UProperty menu navigation |
| OFT-UProperty-LettersSubMenu | `lex_oft_uproperty_letters_submenu` | `/connect/{project}/{env}/lex/oft/uproperty/letters-submenu/alias` | UProperty letters submenu |
| OFT-UProperty-GetLetterID | `lex_oft_uproperty_getletterid` | `/connect/{project}/{env}/lex/oft/uproperty/getletterid/alias` | Letter ID collection |
| CallBack-Bot-UProperty | `lex_oft_uproperty_callback` | `/connect/{project}/{env}/lex/oft/uproperty/callback/alias` | UProperty callback bot |
| PostCall-SurveyBot-UProperty | `lex_oft_uproperty_survey` | `/connect/{project}/{env}/lex/oft/uproperty/survey/alias` | UProperty survey bot |
| SendSMS-Bot-UProperty | `lex_oft_uproperty_sms` | `/connect/{project}/{env}/lex/oft/uproperty/sms/alias` | UProperty SMS bot |
| OFT-UProperty-SMS-ConnectAgent | `lex_oft_uproperty_sms_agent` | `/connect/{project}/{env}/lex/oft/uproperty/sms-agent/alias` | UProperty SMS agent bot |

### OFOS Domain (DIFS) Lex Bots

| Bot Name | Alias Key | SSM Parameter Path | Description |
|----------|-----------|-------------------|-------------|
| DIFS-Menu-Selection | `lex_ofos_difs_menu` | `/connect/{project}/{env}/lex/ofos/difs/menu/alias` | DIFS menu navigation |
| DIFS-FAQ-Bot | `lex_ofos_difs_faq` | `/connect/{project}/{env}/lex/ofos/difs/faq/alias` | DIFS FAQ bot |
| CallBack-Bot-DIFS | `lex_ofos_difs_callback` | `/connect/{project}/{env}/lex/ofos/difs/callback/alias` | DIFS callback bot |
| PostCall-SurveyBot-DIFS | `lex_ofos_difs_survey` | `/connect/{project}/{env}/lex/ofos/difs/survey/alias` | DIFS survey bot |
| SendSMS-Bot-DIFS | `lex_ofos_difs_sms` | `/connect/{project}/{env}/lex/ofos/difs/sms/alias` | DIFS SMS bot |

### OCIO Domain (Service Desk) Lex Bots

| Bot Name | Alias Key | SSM Parameter Path | Description |
|----------|-----------|-------------------|-------------|
| SD-Menu-Selection | `lex_ocio_sd_menu` | `/connect/{project}/{env}/lex/ocio/sd/menu/alias` | Service Desk menu navigation |
| ServiceDesk-FAQ-Bot | `lex_ocio_sd_faq` | `/connect/{project}/{env}/lex/ocio/sd/faq/alias` | Service Desk FAQ bot |
| ServiceDesk-CollectTicketDetails | `lex_ocio_sd_ticket_details` | `/connect/{project}/{env}/lex/ocio/sd/ticket-details/alias` | Ticket details collection |
| OCIO-ServiceDesk-OtherHelp | `lex_ocio_sd_other_help` | `/connect/{project}/{env}/lex/ocio/sd/other-help/alias` | Other help bot |
| SDTicketNumberStatus | `lex_ocio_sd_ticket_status` | `/connect/{project}/{env}/lex/ocio/sd/ticket-status/alias` | Ticket status bot |
| CallBack-Bot-SD | `lex_ocio_sd_callback` | `/connect/{project}/{env}/lex/ocio/sd/callback/alias` | Service Desk callback bot |
| PostCall-SurveyBot-SD | `lex_ocio_sd_survey` | `/connect/{project}/{env}/lex/ocio/sd/survey/alias` | Service Desk survey bot |
| SendSMS-Bot-SD | `lex_ocio_sd_sms` | `/connect/{project}/{env}/lex/ocio/sd/sms/alias` | Service Desk SMS bot |

### Legacy Lex Bot ARN Mapping

Contact flows map legacy Lex bot alias ARNs to SSM parameters. These mappings are defined in `contact_flows_stack.py`:

**OFT-CCU Legacy ARNs:**
- `arn:aws:lex:us-east-1:538393771272:bot-alias/EBZUUG7QU1/8N1UUOB4MQ` → `lex_oft_ccu_faq`
- `arn:aws:lex:us-east-1:538393771272:bot-alias/JYDODLAIMJ/Q1AM5A1KWS` → `lex_oft_ccu_reference_number`
- `arn:aws:lex:us-east-1:538393771272:bot-alias/FZOUWZ3OBT/U1VM8TEYXX` → `lex_oft_ccu_language`
- `arn:aws:lex:us-east-1:538393771272:bot-alias/VMQL66LJ1Q/PO5L2BLSSQ` → `lex_oft_ccu_menu`
- `arn:aws:lex:us-east-1:538393771272:bot-alias/DHIAD2IQP0/4YBZLRKDGU` → `lex_oft_ccu_callback`
- `arn:aws:lex:us-east-1:538393771272:bot-alias/RKKYRBHO3C/LWKBOJDK1X` → `lex_oft_ccu_survey`

**OFT-UProperty Legacy ARNs:**
- `arn:aws:lex:us-east-1:538393771272:bot-alias/RUMDJHHY8E/S5IKG3JLK1` → `lex_oft_uproperty_menu`
- `arn:aws:lex:us-east-1:538393771272:bot-alias/XRAO5U6NY9/03KQXUAUX1` → `lex_oft_uproperty_letters_submenu`
- `arn:aws:lex:us-east-1:538393771272:bot-alias/PAOEZXTWEZ/DMVGXJNBVT` → `lex_oft_uproperty_getletterid`
- `arn:aws:lex:us-east-1:538393771272:bot-alias/JROQA5VMRU/BCS7O3RECV` → `lex_oft_uproperty_callback`
- `arn:aws:lex:us-east-1:538393771272:bot-alias/VX1UN8ZPSN/TYPWCBQODD` → `lex_oft_uproperty_survey`
- `arn:aws:lex:us-east-1:538393771272:bot-alias/U5YPWR3TV3/5WXUKMSYER` → `lex_oft_uproperty_sms`
- `arn:aws:lex:us-east-1:538393771272:bot-alias/MIEIQGSSFH/APKQAWRII1` → `lex_oft_uproperty_sms_agent`

**OFOS-DIFS Legacy ARNs:**
- `arn:aws:lex:us-east-1:538393771272:bot-alias/IIFGFCQ42E/M7CEGZJCOL` → `lex_ofos_difs_menu`
- `arn:aws:lex:us-east-1:538393771272:bot-alias/DHJHLAJ1R5/WHPLOB607W` → `lex_ofos_difs_faq`
- `arn:aws:lex:us-east-1:538393771272:bot-alias/UYGWYHFRSO/W1OMOZSAOV` → `lex_ofos_difs_callback`
- `arn:aws:lex:us-east-1:538393771272:bot-alias/4WWAWIX4MI/0GATF3CLIY` → `lex_ofos_difs_survey`
- `arn:aws:lex:us-east-1:538393771272:bot-alias/FEFGEGT0HF/RBTITAQEK8` → `lex_ofos_difs_sms`

**OCIO-SD Legacy ARNs:**
- `arn:aws:lex:us-east-1:538393771272:bot-alias/IG5YKJBP1G/99BBIJ9ID6` → `lex_ocio_sd_menu`
- `arn:aws:lex:us-east-1:538393771272:bot-alias/UNT6CD7H9C/XJAE7F66ML` → `lex_ocio_sd_faq`
- `arn:aws:lex:us-east-1:538393771272:bot-alias/JHCTNEFWWF/RIRCLBM02T` → `lex_ocio_sd_ticket_details`
- `arn:aws:lex:us-east-1:538393771272:bot-alias/YIBNJZMLQE/KAVLZXST67` → `lex_ocio_sd_callback`

---

## 3. Contact Flow Parameters

Contact flows publish their ARNs to SSM for cross-flow references and dynamic resolution.

### Main Contact Flows

| Flow Name | SSM Parameter Path | Created By | Description |
|-----------|-------------------|------------|-------------|
| In-Queue Flow | `/connect/{project}/{environment_name}/flow/inqueue` | `InQueueFlowStack` | Default customer queue flow |
| CCU Customer Queue | `/connect/{project}/{environment_name}/flow/ccu/customer-queue` | `ContactFlowsStack` | CCU customer queue flow |
| OFT Customer Queue | `/connect/{project}/{environment_name}/flow/oft/customer-queue` | `ContactFlowsStack` | OFT Unclaimed Property customer queue |
| SD Customer Queue | `/connect/{project}/{environment_name}/flow/sd/customer-queue` | `ContactFlowsStack` | Service Desk customer queue |
| SD Status Check | `/connect/{project}/{environment_name}/flow/sd/statuscheck` | `ContactFlowsStack` | Service Desk status check flow |
| SD Main Flow | `/connect/{project}/{environment_name}/flow/sd/main` | `ContactFlowsStack` | Service Desk main flow |
| Survey Flow | `/connect/{project}/{environment_name}/flow/survey` | `ExternalRefsStack` | Post-contact survey flow |

### Dependency Contact Flows

| Flow Name | SSM Parameter Path | Created By | Description |
|-----------|-------------------|------------|-------------|
| OCFO-Agent-Whisper-Flow | `/connect/{project}/{env}/flow/ocfoagentwhisperflow` | `ContactFlowsStack` | Agent whisper flow |
| OCFO-CCU-ReferenceNumber-Popup-Flow | `/connect/{project}/{env}/flow/ocfoccureferencenumberpopupflow` | `ContactFlowsStack` | CCU reference number popup |
| OFT-CCU-ReferenceNumber-Popup-Flow | `/connect/{project}/{env}/flow/oftccureferencenumberpopupflow` | `ContactFlowsStack` | CCU reference number popup (OFT) |
| OCFO-OFT-Unclaimed-Property-Letter-ID-Popup-Flow | `/connect/{project}/{env}/flow/ocfooftunclaimedpropertyletteridpopupflow` | `ContactFlowsStack` | UProperty letter ID popup |
| OFT-UProperty-Letter-ID-Popup-Flow | `/connect/{project}/{env}/flow/oftupropertyletteridpopupflow` | `ContactFlowsStack` | UProperty letter ID popup |
| OCFO-DIFS-Customer-Queue | `/connect/{project}/{env}/flow/ocfodifscustomerqueue` | `ContactFlowsStack` | DIFS customer queue |
| OFOS-DIFS-Customer-Queue-Flow | `/connect/{project}/{env}/flow/ofosdifscustomerqueueflow` | `ContactFlowsStack` | DIFS customer queue (OFOS) |
| OFT-CCU-MainFlow | `/connect/{project}/{env}/flow/oftccumainflow` | `ContactFlowsStack` | CCU main flow |
| OFT-CCU-Customer-Queue | `/connect/{project}/{env}/flow/oftccucustomerqueue` | `ContactFlowsStack` | CCU customer queue |
| OFT-CCU-Survey-Flow | `/connect/{project}/{env}/flow/oftccusurveyflow` | `ContactFlowsStack` | CCU survey flow |
| OFT-UProperty-Main-Flow | `/connect/{project}/{env}/flow/oftupropertymainflow` | `ContactFlowsStack` | UProperty main flow |
| OFT-UProperty-Customer-Queue-Flow | `/connect/{project}/{env}/flow/oftupropertycustomerqueueflow` | `ContactFlowsStack` | UProperty customer queue |
| OFT-UProperty-Survey-Flow | `/connect/{project}/{env}/flow/oftupropertysurveyflow` | `ContactFlowsStack` | UProperty survey flow |
| OCIO-SD-TicketDetails-Popup-Flow | `/connect/{project}/{env}/flow/ociosdticketdetailspopupflow` | `ContactFlowsStack` | SD ticket details popup |

### Legacy Contact Flow ARN Mapping

Contact flows map legacy flow ARNs to SSM parameters. These mappings are defined in `contact_flows_stack.py`:

**Account 648867426675 (us-west-2) - Legacy:**
- `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/contact-flow/b51f956e-d914-443b-85c3-08bb9d66363a` → Agent Whisper Flow
- `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/contact-flow/64b7fe6e-1209-4363-ac3b-1d346201e096` → CCU Reference Number Popup
- `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/contact-flow/283f582d-f830-4258-a2da-ca9607e6ff0f` → UProperty Letter ID Popup
- `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/contact-flow/b4972278-d905-47f8-89be-2f55e4faa029` → DIFS Customer Queue
- `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/contact-flow/90e43bb1-6616-4230-ab74-9215e4fe8011` → CCU Customer Queue
- `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/contact-flow/a544fe98-c7a5-4db1-b8bb-7917f9ee50b1` → OFT Customer Queue
- `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/contact-flow/5f9e2722-6f32-4d04-a99f-6120176803d8` → SD Customer Queue
- `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/contact-flow/507ff117-48cb-4617-8d82-f238dcb308c5` → SD Status Check

**Account 538393771272 (us-east-1) - New:**
- `arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/contact-flow/035a521b-c93a-4efb-b9eb-8f191f24c211` → Agent Whisper Flow
- `arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/contact-flow/578cbb07-b08d-4064-9b1a-073b2c3b69d1` → CCU Reference Number Popup
- `arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/contact-flow/74d0c021-adff-49d1-bea7-78f55738320b` → UProperty Letter ID Popup
- `arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/contact-flow/1746468f-71ab-4114-bc52-42853c0c48a5` → DIFS Customer Queue
- `arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/contact-flow/53f2287e-1d91-41eb-8716-b80ba68428a9` → CCU Main Flow
- `arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/contact-flow/6ac65a33-6c89-4e3f-a0bc-ac2445a2063f` → CCU Customer Queue
- `arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/contact-flow/8d4ced2d-81b0-487b-8024-e1838c3ec9a5` → CCU Survey Flow
- `arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/contact-flow/bd4148ff-ac28-433a-a981-f6373fcaf295` → UProperty Main Flow
- `arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/contact-flow/c3861dad-ff02-49ab-af78-2c4a9abd08bd` → UProperty Customer Queue
- `arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/contact-flow/c8e42cc7-62c2-4f21-86fd-56fc310a6aaa` → UProperty Survey Flow
- `arn:aws:connect:us-east-1:538393771272:instance/bcc47b53-ac2d-417e-9222-61ccfa515875/contact-flow/eb618594-413d-4cbe-af59-9feeeca7afe1` → SD Ticket Details Popup

---

## 4. Queue Parameters

Queues publish their ARNs to SSM for use in Contact Flows and Modules.

### Queue SSM Parameter Pattern

```
/connect/{project}/{environment_name}/queue/{queue_name}
```

### OFT Domain Queues

| Queue Key | SSM Parameter Path | Description |
|-----------|-------------------|-------------|
| `SearchQueue` | `/connect/{project}/{env}/queue/search` | Search property queue |
| `ClaimsPropertyQueue` | `/connect/{project}/{env}/queue/claims-property` | Claims property queue |
| `HolderReportQueue` | `/connect/{project}/{env}/queue/holder-report` | Holder reporting queue |
| `AuditLetterQueue` | `/connect/{project}/{env}/queue/audit-letter` | Audit letter queue |
| `OtherLettersQueue` | `/connect/{project}/{env}/queue/other-letters` | Other letters queue |
| `OFT_UnclaimedProperty_CallbackQueue` | `/connect/{project}/{env}/queue/oft-callback` | OFT callback queue |

### CCU Domain Queues

| Queue Key | SSM Parameter Path | Description |
|-----------|-------------------|-------------|
| `CarBootQueue` | `/connect/{project}/{env}/queue/car-boot` | Car boot queue |
| `DMVQueue` | `/connect/{project}/{env}/queue/dmv` | DMV queue |
| `OtherQueue` | `/connect/{project}/{env}/queue/other` | Other queue |
| `OFT_CCU_CallbackQueue` | `/connect/{project}/{env}/queue/oft-callback` | CCU callback queue (alias) |

### OCIO Service Desk Queues

| Queue Key | SSM Parameter Path | Description |
|-----------|-------------------|-------------|
| `OCFO_SD_ApplicationRequest` | `/connect/{project}/{env}/queue/sd/application-request` | Application request queue |
| `OCFO_SD_EquipmentRequest` | `/connect/{project}/{env}/queue/sd/equipment-request` | Equipment request queue |
| `OCFO_SD_OtherRequests` | `/connect/{project}/{env}/queue/sd/other-requests` | Other requests queue |
| `OCFO_SD_VIPQueue` | `/connect/{project}/{env}/queue/sd/vip` | VIP queue |
| `OCFO_SD_VPNQuery` | `/connect/{project}/{env}/queue/sd/vpn` | VPN query queue |
| `OCFO_SD_StatusCheck` | `/connect/{project}/{env}/queue/sd/status-check` | Status check queue |
| `ServiceDeskDefaultQueue` | `/connect/{project}/{env}/queue/sd/default` | Service Desk default queue |

### DIFS Domain Queues

| Queue Key | SSM Parameter Path | Description |
|-----------|-------------------|-------------|
| `DIFSGeneralQueue` | `/connect/{project}/{env}/queue/difs/general` | DIFS general queue |
| `DIFS_CallbackQueue` | `/connect/{project}/{env}/queue/difs/callback` | DIFS callback queue |

### Shared Queues

| Queue Key | SSM Parameter Path | Description |
|-----------|-------------------|-------------|
| `BasicQueue` | `/connect/{project}/{env}/queue/basic` | General purpose queue (pre-created) |

### Legacy Queue ARN Mapping

Contact flows map legacy queue ARNs to SSM parameters. These mappings are defined in `contact_flows_stack.py`:

**OFT-UProperty Queues:**
- `arn:aws:connect:us-west-2:648867426675:instance/.../queue/58ec3f5c-3296-42e9-9995-56d56429a301` → `OFT_UnclaimedProperty_CallbackQueue`
- `arn:aws:connect:us-east-1:538393771272:instance/.../queue/fa7270af-e658-44ca-91ba-a3dd90a1e342` → `OFT_UnclaimedProperty_CallbackQueue`
- `arn:aws:connect:us-east-1:538393771272:instance/.../queue/d7e37f81-5bd9-40be-8880-e980073db327` → `SearchQueue`
- `arn:aws:connect:us-east-1:538393771272:instance/.../queue/cb2f7550-9779-4022-92ec-36de6650992f` → `ClaimsPropertyQueue`
- `arn:aws:connect:us-east-1:538393771272:instance/.../queue/dedf4a14-b826-4817-9af6-e6948d2d637b` → `HolderReportQueue`
- `arn:aws:connect:us-east-1:538393771272:instance/.../queue/d1e1373b-c076-4b7e-bc4f-a268ae6e3cd7` → `AuditLetterQueue`
- `arn:aws:connect:us-east-1:538393771272:instance/.../queue/f89452e9-e244-427c-848f-3775971cfae0` → `OtherLettersQueue`

**OCIO-SD Queues:**
- `arn:aws:connect:us-east-1:538393771272:instance/.../queue/077a23ed-512d-48cc-8648-41363e3dc4b4` → `OCFO_SD_ApplicationRequest`
- `arn:aws:connect:us-east-1:538393771272:instance/.../queue/07c83ac6-9c9b-4d21-889f-8e0e1e55e9d3` → `OCFO_SD_EquipmentRequest`
- `arn:aws:connect:us-east-1:538393771272:instance/.../queue/0f024c92-9349-4d49-9b7b-7b6614aea0fa` → `OCFO_SD_OtherRequests`
- `arn:aws:connect:us-east-1:538393771272:instance/.../queue/17cab1fa-c1f6-488c-b9d4-34cffc78d19f` → `OCFO_SD_VIPQueue`
- `arn:aws:connect:us-east-1:538393771272:instance/.../queue/1e848fae-2d3c-4eec-8881-3e67264c6bef` → `OCFO_SD_VPNQuery`
- `arn:aws:connect:us-east-1:538393771272:instance/.../queue/2130f699-0346-4293-b492-4f177aebb30d` → `OCFO_SD_StatusCheck`
- `arn:aws:connect:us-east-1:538393771272:instance/.../queue/428dc808-38c3-4a4b-ab37-852f466563ff` → `ServiceDeskDefaultQueue`

**DIFS Queues:**
- `arn:aws:connect:us-east-1:538393771272:instance/.../queue/61f8afd7-dcc9-463f-a39e-b266ccb42e9c` → `DIFSGeneralQueue`
- `arn:aws:connect:us-east-1:538393771272:instance/.../queue/6f7b76a4-942e-481f-8f84-b376317d64c4` → `DIFS_CallbackQueue`

---

## 5. Module Parameters

Contact Flow Modules publish both ARN and ID parameters for use in Contact Flows.

### Module SSM Parameter Pattern

```
/connect/{project}/{environment_name}/module/{module_name}        # ARN
/connect/{project}/{environment_name}/module/{module_name}/id     # ID
```

### Standard Modules

| Module Name | ARN Parameter | ID Parameter | Created By | Description |
|-------------|--------------|--------------|------------|-------------|
| BroadcastModule | `/connect/{project}/{env}/module/broadcast` | `/connect/{project}/{env}/module/broadcast/id` | `ModulesStack` | Broadcast announcements module |
| Emergency-Weather Module | `/connect/{project}/{env}/module/emergency` | `/connect/{project}/{env}/module/emergency/id` | `ModulesStack` | Emergency/Weather module |
| SMS-Module | `/connect/{project}/{env}/module/sms` | `/connect/{project}/{env}/module/sms/id` | `ModulesStack` | SMS module (if provided) |

### Extra Modules

Extra modules follow the same pattern:
- ARN: `/connect/{project}/{env}/module/{safe_name}`
- ID: `/connect/{project}/{env}/module/{safe_name}/id`

Where `{safe_name}` is the sanitized module name.

### Legacy Module ARN Mapping

Contact flows map legacy module ARNs to SSM parameters. These mappings are defined in `contact_flows_stack.py`:

**OFT-CCU Modules:**
- `arn:aws:connect:us-east-1:538393771272:instance/.../flow-module/02466981-7d36-4d5e-906e-2db846982689` → `broadcast`
- `arn:aws:connect:us-east-1:538393771272:instance/.../flow-module/1a4e281b-6fee-4b3d-9af4-ae58190bbf7a` → `emergency`
- `arn:aws:connect:us-east-1:538393771272:instance/.../flow-module/27ede882-d8b5-44c5-9586-6d75b9f83864` → `sms`
- `arn:aws:connect:us-east-1:538393771272:instance/.../flow-module/2b3ef9c4-8f60-4fbf-b7a1-8ab98bf60bbf` → `reference_number`

**OFT-UProperty Modules:**
- `arn:aws:connect:us-east-1:538393771272:instance/.../flow-module/2d9c0cef-05b0-4813-a890-6cf17c989b21` → `broadcast`
- `arn:aws:connect:us-east-1:538393771272:instance/.../flow-module/4a60bfed-0826-462e-b204-0518ddf43cdc` → `emergency`
- `arn:aws:connect:us-east-1:538393771272:instance/.../flow-module/70de1881-0ee8-4a74-8d10-75441246c1c2` → `sms`
- `arn:aws:connect:us-east-1:538393771272:instance/.../flow-module/87d3a207-cba4-4a39-8df3-4b729b041aa5` → `get_letter_id`

**OFOS-DIFS Modules:**
- `arn:aws:connect:us-east-1:538393771272:instance/.../flow-module/afefa77e-f3d4-4705-af00-172097008cd5` → `broadcast`
- `arn:aws:connect:us-east-1:538393771272:instance/.../flow-module/bab6e858-61d9-4e46-96d0-b882d179064a` → `emergency`
- `arn:aws:connect:us-east-1:538393771272:instance/.../flow-module/d1900fd2-2216-4af6-b3ef-a0b525da86c6` → `sms`

**OCIO-SD Modules:**
- `arn:aws:connect:us-east-1:538393771272:instance/.../flow-module/d93c05eb-50aa-4892-a991-ce493299abcd` → `broadcast`
- `arn:aws:connect:us-east-1:538393771272:instance/.../flow-module/f28f12c8-5e55-497e-b781-2cbe6f660d89` → `emergency`

---

## 6. Hours of Operation Parameters

Hours of Operation publish both ARN and ID parameters.

### Hours SSM Parameter Pattern

```
/connect/{project}/{environment_name}/hours/{hours_key}        # ARN
/connect/{project}/{environment_name}/hours/{hours_key}/id    # ID
```

### Hours Parameters

| Hours Key | ARN Parameter | ID Parameter | Created By | Description |
|-----------|--------------|--------------|------------|-------------|
| `ccu` | `/connect/{project}/{env}/hours/ccu` | `/connect/{project}/{env}/hours/ccu/id` | `HoursStack` | CCU weekday hours (08:15–16:30 ET) |
| `ccu_callback` | `/connect/{project}/{env}/hours/ccu/callback` | `/connect/{project}/{env}/hours/ccu/callback/id` | `HoursStack` | CCU callback hours |
| `oft` | `/connect/{project}/{env}/hours/oft` | `/connect/{project}/{env}/hours/oft/id` | `HoursStack` | OFT weekday hours (08:00–16:30 ET) |
| `oft_callback` | `/connect/{project}/{env}/hours/oft/callback` | `/connect/{project}/{env}/hours/oft/callback/id` | `HoursStack` | OFT callback hours |
| `ocio` | `/connect/{project}/{env}/hours/ocio` | `/connect/{project}/{env}/hours/ocio/id` | `HoursStack` | OCIO Service Desk hours (08:00–17:00 ET) |
| `ocio_callback` | `/connect/{project}/{env}/hours/ocio/callback` | `/connect/{project}/{env}/hours/ocio/callback/id` | `HoursStack` | OCIO callback hours |
| `difs` | `/connect/{project}/{env}/hours/difs` | `/connect/{project}/{env}/hours/difs/id` | `HoursStack` | DIFS weekday hours (08:30–16:30 ET) |
| `difs_callback` | `/connect/{project}/{env}/hours/difs/callback` | `/connect/{project}/{env}/hours/difs/callback/id` | `HoursStack` | DIFS callback hours |
| `sd_callback` | `/connect/{project}/{env}/hours/sd/callback` | `/connect/{project}/{env}/hours/sd/callback/id` | `HoursStack` | Service Desk callback hours (alias for ocio_callback) |

### Legacy Hours ARN Mapping

Contact flows map legacy hours ARNs to SSM parameters. These mappings are defined in `contact_flows_stack.py`:

**Account 648867426675 (us-west-2) - Legacy:**
- `arn:aws:connect:us-west-2:648867426675:instance/.../operating-hours/4ffbeac6-f33c-4edb-9082-a05db3bc255b` → `ccu`
- `arn:aws:connect:us-west-2:648867426675:instance/.../operating-hours/5833173c-bb16-4143-a250-48464d89120c` → `oft`
- `arn:aws:connect:us-west-2:648867426675:instance/.../operating-hours/abb170c0-dde8-46bd-8349-1be9205752f8` → `ocio`
- `arn:aws:connect:us-west-2:648867426675:instance/.../operating-hours/1b824d7b-0a3a-4fca-9e5e-6ba2141ee81e` → `oft_callback`
- `arn:aws:connect:us-west-2:648867426675:instance/.../operating-hours/2e76f0c9-01ad-450f-a1b9-05b7668adb99` → `ccu_callback`
- `arn:aws:connect:us-west-2:648867426675:instance/.../operating-hours/19b9141f-5038-46b9-8bd2-d2633a9413f7` → `sd_callback`

**Account 538393771272 (us-east-1) - New:**
- `arn:aws:connect:us-east-1:538393771272:instance/.../operating-hours/aca4d26a-2c1d-49bb-be8b-354593a0498b` → `ccu`
- `arn:aws:connect:us-east-1:538393771272:instance/.../operating-hours/ed6add91-5a78-457d-99c8-0f28412f77a4` → `ccu`
- `arn:aws:connect:us-east-1:538393771272:instance/.../operating-hours/b5e1299d-1c9f-464d-ab39-9ca47e2b08df` → `ccu_callback`
- `arn:aws:connect:us-east-1:538393771272:instance/.../operating-hours/a6c9b111-9df0-4316-83db-c13dec12fcf6` → `oft`
- `arn:aws:connect:us-east-1:538393771272:instance/.../operating-hours/610b0d98-eb35-499c-9ff0-76531535dc4c` → `oft_callback`
- `arn:aws:connect:us-east-1:538393771272:instance/.../operating-hours/7e7f9441-437d-4c65-8ac8-86180fa5627f` → `difs`
- `arn:aws:connect:us-east-1:538393771272:instance/.../operating-hours/d432132f-4e39-4205-b20f-529ee90a7105` → `difs_callback`

**Hours Name Mappings:**
- `OFT-Unclaimed Property` → `oft`
- `OFT-UProperty` → `oft`
- `OFT-UProperty-Callback` → `oft_callback`
- `CCU-Central Collection Unit` → `ccu`
- `OFT-CCU` → `ccu`
- `OFT-CCU-Callback` → `ccu_callback`
- `Service Desk` → `ocio`
- `OCIO-SD` → `ocio`
- `OCIO-SD-Callback` → `sd_callback`
- `OFOS-DIFS` → `difs`
- `OFOS-DIFS-Callback` → `difs_callback`

---

## 7. Prompt Parameters

Prompts (audio files) publish their ARNs to SSM.

### Prompt Parameters

| Prompt Name | SSM Parameter Path | Created By | Description |
|-------------|-------------------|------------|-------------|
| ShortMusicPrompt | `/connect/{project}/{environment_name}/prompt/shortmusic/arn` | `ExternalRefsStack` | Short music prompt (60 seconds) |

### Legacy Prompt ARN Mapping

Contact flows map legacy prompt ARNs to SSM parameters:

**Account 538393771272 (us-east-1):**
- `arn:aws:connect:us-east-1:538393771272:instance/.../prompt/725bfe40-131e-48d8-ba72-b7776bce6bac` → ShortMusicPrompt
- `arn:aws:connect:us-east-1:538393771272:instance/.../prompt/b898333a-d06b-4e86-9557-6aeb70dd7e86` → ShortMusicPrompt
- `725bfe40-131e-48d8-ba72-b7776bce6bac` → ShortMusicPrompt (ID only)
- `b898333a-d06b-4e86-9557-6aeb70dd7e86` → ShortMusicPrompt (ID only)
- `shortmusic60sec` → ShortMusicPrompt (alias)

---

## 8. Bedrock Knowledge Base Parameters

Bedrock Knowledge Bases publish their ARNs to SSM for Lex bot integration.

### Knowledge Base SSM Parameter Pattern

```
/connect/{project}/{environment_name}/bedrock/kb/{kb_slug}/arn
```

### Knowledge Base Parameters

| KB Slug | SSM Parameter Path | Created By | Description |
|---------|-------------------|------------|-------------|
| `oft` | `/connect/{project}/{env}/bedrock/kb/oft/arn` | `BedrockKnowledgeBaseStack` | OFT / CCU knowledge base |
| `ofos` | `/connect/{project}/{env}/bedrock/kb/ofos/arn` | `BedrockKnowledgeBaseStack` | OFOS / DIFS knowledge base |
| `ocio` | `/connect/{project}/{env}/bedrock/kb/ocio/arn` | `BedrockKnowledgeBaseStack` | OCIO Service Desk knowledge base |
| `otr` | `/connect/{project}/{env}/bedrock/kb/otr/arn` | `BedrockKnowledgeBaseStack` | OTR knowledge base |

### Additional Bedrock Parameters

| Parameter Name | SSM Parameter Path | Created By | Description |
|----------------|-------------------|------------|-------------|
| KB Bucket Name | `/connect/{project}/{env}/bedrock/kb/bucket` | `BedrockKnowledgeBaseStack` | S3 bucket for KB documents |
| KB Index ARN | `/connect/{project}/{env}/bedrock/kb/index/arn` | External (env var) | OpenSearch Serverless index ARN |
| KB Index Name | `/connect/{project}/{env}/bedrock/kb/index/name` | External (env var) | OpenSearch Serverless index name |

### Legacy Knowledge Base ARN Mapping

Knowledge base ARNs are mapped in `domain_resources.py`:

- `arn:aws:bedrock:us-east-1:538393771272:knowledge-base/MZ0GKXFUU4` → `oft`
- `arn:aws:bedrock:us-east-1:538393771272:knowledge-base/MSGZZGISQ1` → `ofos`
- `arn:aws:bedrock:us-east-1:538393771272:knowledge-base/EYNRIAGU2R` → `ocio`

---

## 9. DynamoDB Parameters

DynamoDB tables publish their names and ARNs to SSM.

### DynamoDB SSM Parameter Pattern

```
/connect/{project}/{environment_name}/ddb/faq-content/name    # Table name
/connect/{project}/{environment_name}/ddb/faq-content/arn    # Table ARN
```

### DynamoDB Parameters

| Parameter Type | SSM Parameter Path | Created By | Description |
|----------------|-------------------|------------|-------------|
| Table Name | `/connect/{project}/{env}/ddb/faq-content/name` | `DynamoDBStack` | FAQ content table name |
| Table ARN | `/connect/{project}/{env}/ddb/faq-content/arn` | `DynamoDBStack` | FAQ content table ARN |

---

## 10. Other Parameters

### Connect Instance Parameters

| Parameter Type | SSM Parameter Path | Created By | Description |
|----------------|-------------------|------------|-------------|
| Instance ARN | `/connect/{project}/{env}/instance/arn` | External (pre-created) | Connect instance ARN |
| Instance ID | `/connect/{project}/{env}/instance/id` | External (pre-created) | Connect instance ID |

### Artifacts Bucket Parameters

| Parameter Type | SSM Parameter Path | Created By | Description |
|----------------|-------------------|------------|-------------|
| Artifacts Bucket | `/connect/{project}/{env}/artifacts/bucket` | `ExternalRefsStack` | S3 bucket for Connect artifacts (audio prompts) |

### Pipeline Parameters

| Parameter Type | SSM Parameter Path | Created By | Description |
|----------------|-------------------|------------|-------------|
| Pipeline Artifacts Bucket | `/connect/{project}/{env}/pipeline/artifacts-bucket` | `PipelineStack` | CodePipeline artifacts bucket |

---

## SSM Parameter Usage in Contact Flows

Contact flows use SSM dynamic references to resolve ARNs at runtime. The format is:

```
{{resolve:ssm:/connect/{project}/{environment_name}/{resource_path}}}
```

Example:
```
{{resolve:ssm:/connect/dc-ocfo/dev/lambda/faq-content/arn}}
```

---

## Parameter Dependencies

### Lex Bots → Contact Flows
- Lex bot alias parameters must exist before Contact Flows can reference them
- Deploy Lex bots first using `deploy-lex-bots.ps1`

### Lambda Functions → Contact Flows
- Lambda ARN parameters must exist before Contact Flows can invoke them
- Deploy Lambda stack before Contact Flows stack

### Queues → Contact Flows & Modules
- Queue ARN parameters must exist before Contact Flows and Modules can reference them
- Deploy Queues stack before Contact Flows and Modules stacks

### Hours → Queues
- Hours ARN parameters must exist before Queues can be created
- Deploy Hours stack before Queues stack

### Modules → Contact Flows
- Module ARN/ID parameters must exist before Contact Flows can reference them
- Deploy Modules stack before Contact Flows stack

### Contact Flows → Other Contact Flows
- Some Contact Flows reference other Contact Flows
- Dependency flows must be deployed before flows that reference them

---

## Verification Commands

### List All SSM Parameters for a Project/Environment

```powershell
# List all parameters for a project/environment
aws ssm get-parameters-by-path --path "/connect/{project}/{environment_name}" --recursive --region {region}
```

### Get a Specific Parameter Value

```powershell
# Get parameter value
aws ssm get-parameter --name "/connect/{project}/{environment_name}/{resource_path}" --region {region}

# Get parameter value (decrypted)
aws ssm get-parameter --name "/connect/{project}/{environment_name}/{resource_path}" --with-decryption --region {region}
```

### Verify Lex Bot Parameters Exist

```powershell
# Check if a specific Lex bot alias parameter exists
aws ssm get-parameter --name "/connect/{project}/{env}/lex/{domain}/{bot_type}/{alias_type}/alias" --region {region}
```

### Verify Lambda Parameters Exist

```powershell
# Check if a specific Lambda ARN parameter exists
aws ssm get-parameter --name "/connect/{project}/{env}/lambda/{lambda_name}/arn" --region {region}
```

---

## Troubleshooting

### Missing Lex Bot Parameters

If Lex bot parameters are missing:
1. Ensure Lex bots are deployed using `deploy-lex-bots.ps1`
2. Verify the script creates SSM parameters with the correct paths
3. Check that the project and environment names match between Lex deployment and CDK

### Missing Lambda Parameters

If Lambda parameters are missing:
1. Verify Lambda stack deployment completed successfully
2. Check CloudFormation stack outputs for Lambda ARN parameters
3. Ensure Lambda function names match expected patterns

### Missing Queue Parameters

If Queue parameters are missing:
1. Verify Queues stack deployment completed successfully
2. Check that queue whitelist includes required queues
3. Ensure Hours stack is deployed before Queues stack

### Parameter Not Found Errors

If you see "ParameterNotFound" errors:
1. Verify the parameter path matches exactly (case-sensitive)
2. Check that the parameter exists in the correct AWS account and region
3. Ensure the parameter was created in a previous stack deployment

---

## Related Documentation

- [Contact Flows Stack README](stacks/README.md)
- [Flows Processing README](../flows/README.md)
- [Config README](../config/README.md)
- [Lambda Stack](../stacks/lambda_stack.py)
- [External Refs Stack](../stacks/external_refs_stack.py)


