# Amazon Connect Flows, Queues, and Modules Documentation

This directory contains Amazon Connect contact flow definitions, customer queue flows, and reusable flow modules for the OCFO (Office of the Chief Financial Officer) Connect instance.

**Connect Instance:** `1db2c54e-ded6-4806-9dde-bb207f151025` (us-west-2)

**Connect Instance ARN:** `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025`

**AWS Account:** `648867426675`

**Region:** `us-west-2` (Oregon)

## Directory Structure

```
connect_flows/
├── modules/                                    # Reusable flow modules
│   ├── BroadcastModule.json
│   ├── BroadcastModule-OFT-Unclaimed-Property.json
│   ├── Emergency-Weather Module.json
│   ├── GreetingModule.json
│   ├── OCIO-SD-Zendesk-Ticket-Creation-Module.json
│   ├── OFT-CCU-ReferenceNumberModule.json
│   ├── OFT-Unclaimed-Property-GetLetterID-Module.json
│   ├── SMS-Module.json
│   └── UserAuthentication.json
├── OCFO-Agent-Whisper-Flow.json               # Agent whisper flow
├── OCFO-CCU-Customer-Queue.json               # CCU customer queue flow
├── OCFO-CCU-MainFlow.json                     # CCU main contact flow
├── OCFO-CCU-ReferenceNumber-Popup-Flow.json   # CCU reference number popup
├── OCFO-DIFS-Customer-Queue.json              # DIFS customer queue flow
├── OCFO-DIFS-Flow.json                        # DIFS main contact flow
├── OCFO-OFT-Unclaimed-Property-Customer-Queue.json  # OFT customer queue flow
├── OCFO-OFT-Unclaimed-Property-Flow.json     # OFT main contact flow
├── OCFO-OFT-Unclaimed-Property-Letter-ID-Popup-Flow.json  # OFT letter ID popup
├── OCFO-Service Desk-Customer-Queue.json      # Service Desk customer queue flow
├── OCFO-Survey-Flow.json                      # Post-call survey flow
├── OCFO_OCIO_SD_SelfService_StatusCheck.json  # Service Desk status check flow
├── OCFO_OCIO_Service Desk_Flow.json          # Service Desk main contact flow
├── OCIO-SD-Zendesk-Ticket-Creation-Flow.json  # Zendesk ticket creation flow
└── README.md                                   # This file
```

## Table of Contents

- [Comprehensive Summary: All Flows, Queues, and Modules](#comprehensive-summary-all-flows-queues-and-modules)
- [Contact Flows](#contact-flows)
- [Flow-to-Queue Routing Matrix](#flow-to-queue-routing-matrix)
- [Customer Queue Flows](#customer-queue-flows)
- [Flow-to-Module Usage Matrix](#flow-to-module-usage-matrix)
- [Flow Modules](#flow-modules)
- [AWS Resource ARNs](#aws-resource-arns)
  - [Lambda Functions](#lambda-functions)
  - [Lex V2 Bots](#lex-v2-bots)
  - [Lex Bot Quick Reference Table](#lex-bot-quick-reference-table)
  - [Wisdom Assistants](#wisdom-assistants)
  - [Queues](#queues)
  - [Flow Modules](#flow-modules-arns)
  - [Prompts](#prompts)
  - [Hours of Operation](#hours-of-operation)
  - [Agent Workspace Views](#agent-workspace-views)
- [Flow Interaction Patterns](#flow-interaction-patterns)
- [Contact Event Hooks Configuration](#contact-event-hooks-configuration)
- [Contact Attributes Reference](#contact-attributes-reference)
- [Flow Dependencies](#flow-dependencies)
- [File Naming Conventions](#file-naming-conventions)
- [Deployment](#deployment)
- [Troubleshooting and Best Practices](#troubleshooting-and-best-practices)
- [Quick Reference](#quick-reference)
- [Complete ARN Reference](#complete-arn-reference)

---

## Contact Flows

### CCU (Central Collection Unit) Flows

#### OCFO-CCU-MainFlow.json
- **Type:** CONTACT_FLOW
- **Flow ID:** `[To be populated from Connect instance]`
- **Purpose:** Main entry point for CCU customer calls with comprehensive routing and self-service options
- **Key Features:**
  - **Language Selection:** Bilingual support (English/Spanish) via Language Selection Bot (`J0UZRSYJYF/0VHJUWHX1Z`)
  - **Main Menu Navigation:** Lex bot-based menu system with 6 options:
    - Option 1: Car Boot/Towed (CarBootIntent)
    - Option 2: Haris and Haris (HarisAndHarisIntent) - External transfer
    - Option 3: DMV-related (DMVIntent)
    - Option 4: Other queries (AllOtherIntents/OtherIntent)
    - Option 5: FAQ (FAQ intent) - Self-service via Wisdom
    - Option 6: Repeat menu (RepeatMenu)
  - **FAQ Assistance:** Wisdom/Amazon Q integration with Lambda content retrieval before FAQ bot interaction
  - **Reference Number Collection:** Get Reference Bot module invoked before queue routing for CarBoot, DMV, and Other intents
  - **External Transfer:** HarisAndHarisIntent routes to external phone number (`+14752806265`) via `TransferParticipantToThirdParty`
  - **Hours of Operation:** Checks CCU business hours before processing calls
  - **Call Recording:** Full recording enabled (Agent + Customer) with analytics
  - **Contact Event Hooks:** Configures whisper flow (before agent connection) and survey flow (after call)
  - **Popup Flow Integration:** Configures DefaultAgentUI event hook to display reference numbers to agents
  - **Error Handling:** Retry logic with Loop actions (2-3 attempts) for menu navigation failures
- **Used By:** CCU phone number routing (assigned to CCU phone number in Connect instance)
- **Routes To Queues:**
  - `CarBootQueue` (`85ce88c4-8ef7-4696-acd7-e2cef7fa08a3`) - When customer selects CarBootIntent (after reference number collection)
  - `DMVQueue` (`73487929-0309-4903-8948-9d994849d62b`) - When customer selects DMVIntent (after reference number collection)
  - `OtherQueue` (`7b993cac-2ac1-47ed-a200-df268b515d7c`) - When customer selects AllOtherIntents/OtherIntent (after reference number collection or error handling)
  - **External Transfer:** HarisAndHarisIntent routes to external number `+14752806265` (no queue routing)
  - Routes to `OCFO-CCU-Customer-Queue` flow when transferring to queues
- **Flow Sequence:**
  1. Enable flow logging
  2. Set TTS voice (Matthew, Generative)
  3. Configure survey and agent whisper event hooks
  4. Set contact attributes (prompts, ARNs, queue IDs)
  5. Invoke GreetingModule (via Lambda prompt retrieval)
  6. Invoke BroadcastModule
  7. Check hours of operation
  8. Invoke EmergencyWeatherModule
  9. Language selection (Language Selection Bot)
  10. Main menu (Main Menu Bot - English or Spanish)
  11. Intent handling:
      - CarBootIntent → Reference number collection → Queue routing
      - HarisAndHarisIntent → External transfer
      - DMVIntent → Reference number collection → Queue routing
      - OtherIntent → Reference number collection → Queue routing
      - FAQ → Lambda FAQ content → FAQ Bot → Wisdom session
      - RepeatMenu → Return to main menu
- **Dependencies:**
  - **Lex bots:** 
    - Main Menu Bot English (`00XJ0SQDIM/NTOMK17ZY1`)
    - Main Menu Bot Spanish (`00XJ0SQDIM/OMUBGBAB0S`)
    - FAQ Bot English (`47RGPFICWG/QJ3ZE2YYKV`)
    - FAQ Bot Spanish (`47RGPFICWG/JEBWUMGF05`)
    - Language Selection Bot (`J0UZRSYJYF/0VHJUWHX1Z`)
    - Get Reference Bot English (`EQE9XDVGCZ/QODLFKPGS1`)
    - Get Reference Bot Spanish (`EQE9XDVGCZ/DZKJKIZBQG`)
  - **Lambda Functions:**
    - FAQ content retrieval (`dc-ocfo-faq-content-retrieval-function`) - Retrieves FAQ content with tags (Department: CCU, Category: faq, Language: en/es)
    - Intent classification (`connect-qic-dynamic-agent`) - Used for Spanish FAQ path
  - **Wisdom Assistant:** FAQ queries (`cbff5dd7-cdbe-4dbd-809c-51c71dc1599d`)
  - **Modules:** 
    - GreetingModule (via `$.Attributes.GreetingModule`)
    - EmergencyWeatherModule (`7dab7330-21c1-4e20-994f-bb48bbdd3316`)
    - BroadcastModule (`41a60df2-de61-4413-a2b8-cac624966270`)
    - GetReferenceNumberModule (`57a215e2-8083-409e-b2a1-eae4c91e9ef8`)
  - **Hours of Operation:** CCU-Central Collection Unit (`4ffbeac6-f33c-4edb-9082-a05db3bc255b`)
  - **Popup Flow:** OCFO-CCU-ReferenceNumber-Popup-Flow (configured via DefaultAgentUI event hook)
  - **Contact Attributes:** 
    - `HarrisExternalNumber` - External phone number for HarisAndHarisIntent (`+14752806265`)
    - `MainMenuBotEnglish`, `MainMenuBotSpanish` - Bot ARNs
    - `FAQBotEnglish`, `FAQBotSpanish` - FAQ bot ARNs
    - `GetReferenceBotEnglish`, `GetReferenceBotSpanish` - Reference bot ARNs
    - `CarBootQueue`, `DMVQueue`, `OtherQueue` - Queue ARNs
    - `OCFOCustomerQueue` - Customer queue flow ARN
    - `CCU_ReferenceNumber_Popup_Flow` - Popup flow ARN
    - `OCFOAgentWhisperFlow` - Whisper flow ARN
    - `SurveyFlow` - Survey flow ARN
    - `ocfo-faq-lambda` - FAQ Lambda ARN
    - `referenceNumber` - Collected reference number
    - `AgentWhisper` - Queue-specific whisper message (CCU_CarBootQueue, CCU_DMVQueue, CCU_OtherQueue)
    - `language` - Customer language preference (English/Spanish/Other)
    - `IsHarrisExternalTransfer` - Flag for external transfer tracking

#### OCFO-CCU-ReferenceNumber-Popup-Flow.json
- **Type:** CONTACT_FLOW
- **Purpose:** Popup flow for displaying customer reference numbers to agents in their workspace
- **Key Features:**
  - Displays reference number in agent workspace view
  - Shows reference number collected from customer during call
  - Agent workspace integration via ShowView action
- **Used By:** Referenced from CCU Main Flow when reference number is needed
- **Dependencies:**
  - Agent workspace view: ReferenceNumber-AgentWorkspace
  - Contact attribute: referenceNumber

### OFT (Office of Financial Transactions) Flows

#### OCFO-OFT-Unclaimed-Property-Flow.json
- **Type:** CONTACT_FLOW
- **Flow ID:** `[To be populated from Connect instance]`
- **Purpose:** Main flow for Unclaimed Property inquiries with multi-level menu navigation and letter ID collection
- **Key Features:**
  - **Main Menu Navigation:** OFT Menu Bot with 5 options:
    - Option 1: Search for unclaimed property (option1)
    - Option 2: Questions regarding claim for property (option2)
    - Option 3: Inquiries regarding holder reporting (option3)
    - Option 4: Letter regarding holder compliance (option4)
    - Option 5: Other inquiries (option5) - Defaults to SearchQueue
  - **Sub-Menu Navigation:** 
    - **Search Sub-Menu (Option 1):** 
      - Option 1: Receive website link via SMS
      - Option 2: Speak with representative
    - **Claims Sub-Menu (Option 2):**
      - Option 1: Receive website link via SMS for claim status check
      - Option 2: Speak with representative (collects letter ID)
    - **Letters Sub-Menu (Option 4):**
      - Option 1: Letter regarding claims property (collects letter ID)
      - Option 2: Letter regarding holder reports (collects letter ID)
      - Option 3: Letter regarding audit (collects letter ID)
      - Option 4: Outreach letter (no letter ID collection)
      - Option 5: Any other letter (collects letter ID)
  - **Letter ID Collection:** Get Letter ID module invoked for:
    - Claims Property (option2 → option2)
    - Claims Property Letters (option4 → option1)
    - Holder Report Letters (option4 → option2)
    - Audit Letters (option4 → option3)
    - Other Letters (option4 → option5)
  - **SMS Notification:** SMS module used for:
    - Search website link (option1 → option1)
    - Claims status check link (option2 → option1)
  - **Queue Routing:** Dynamic queue routing based on menu selections with queue-specific agent whisper messages
  - **Hours of Operation:** Checks OFT business hours before processing calls
  - **Call Recording:** Full recording enabled with real-time analytics
  - **Contact Event Hooks:** Configures whisper flow and survey flow
  - **Popup Flow Integration:** Configures DefaultAgentUI event hook to display letter IDs to agents
  - **Error Handling:** Retry logic with Loop actions (2-3 attempts) for menu navigation failures
- **Used By:** OFT Unclaimed Property phone number routing (assigned to OFT phone number in Connect instance)
- **Routes To Queues:**
  - `SearchQueue` (`ab35bee3-2e50-4120-ae1b-1b9d2c2e0eff`) - When customer selects option1 (Search) or option5 (Other/Default)
  - `ClaimsPropertyQueue` (`a2b18e0b-aa93-4f4f-84cd-584669928683`) - When customer selects option2 (Claims) or option4 → option1 (Claims letters)
  - `HolderReportQueue` (`c5cee1ed-9692-476e-8a3d-5053978c3822`) - When customer selects option3 (Holder Reports) or option4 → option2 (Holder report letters)
  - `AuditLetterQueue` (`f115e198-eb8e-425e-9e25-e0f023679326`) - When customer selects option4 → option3 (Audit letters)
  - `OtherLettersQueue` (`9c0d2d86-f986-44e4-976b-b7fd0553f66a`) - When customer selects option4 → option5 (Other letters)
  - Routes to `OCFO-OFT-Unclaimed-Property-Customer-Queue` flow when transferring to queues
- **Flow Sequence:**
  1. Enable flow logging
  2. Set TTS voice (Matthew, Generative)
  3. Set contact attributes (prompts, ARNs, queue IDs)
  4. Invoke GreetingModule (via prompt attribute)
  5. Invoke BroadcastModule (OFT-specific)
  6. Configure survey and agent whisper event hooks
  7. Check hours of operation
  8. Invoke EmergencyWeatherModule
  9. Main menu (OFT Menu Bot)
  10. Sub-menu navigation (if applicable)
  11. SMS module (if selected)
  12. Letter ID collection module (if applicable)
  13. Queue routing with agent whisper configuration
- **Dependencies:**
  - **Lex bots:**
    - OFT Menu Bot (`GMDZOTMTJI/W2PGSZTMBW`) - Main menu and sub-menus
    - Get Letter ID Bot (`LGMWUQBUQ3/RIDZLO90JV`) - Letter ID collection
  - **Modules:**
    - GreetingModule (via prompt attribute)
    - EmergencyWeatherModule (`7dab7330-21c1-4e20-994f-bb48bbdd3316`)
    - BroadcastModule-OFT (`1ea73546-93d1-4781-a603-ccd2e660633b`)
    - SMSModule (`add9614d-2b07-433c-85bf-cdd79807e288`)
    - GetLetterId_Module (`e8254080-f49e-4dab-83d6-0351512fbf14`)
  - **Hours of Operation:** OFT-Unclaimed Property (`5833173c-bb16-4143-a250-48464d89120c`)
  - **Popup Flow:** OCFO-OFT-Unclaimed-Property-Letter-ID-Popup-Flow (configured via DefaultAgentUI event hook)
  - **Contact Attributes:**
    - `OFT_LexBot` - OFT Menu Bot ARN
    - `GetLetterID_LexBot` - Get Letter ID Bot ARN
    - `SearchQueue`, `ClaimsPropertyQueue`, `HolderReportQueue`, `AuditLetterQueue`, `OtherLettersQueue` - Queue ARNs
    - `OCFOCustomerQueue` - Customer queue flow ARN
    - `LetterID_Popup_Flow` - Popup flow ARN
    - `OCFOAgentWhisperFlow` - Whisper flow ARN
    - `SurveyFlow` - Survey flow ARN
    - `SMSModule` - SMS module ARN
    - `LetterID` - Collected letter ID
    - `AgentWhisper` - Queue-specific whisper message (OFT_UP_Search, OFT_UP_Claims, OFT_UP_OutreachClaims, OFT_UP_HolderReport, OFT_UP_Audit, OFT_UP_OtherLetters)
    - `LOB` - Line of Business identifier
    - `CustomerSMSNumber` - SMS destination number

#### OCFO-OFT-Unclaimed-Property-Letter-ID-Popup-Flow.json
- **Type:** CONTACT_FLOW
- **Purpose:** Popup flow for displaying letter IDs to agents in their workspace
- **Key Features:**
  - Displays letter ID in agent workspace view
  - Shows letter ID collected from customer during call
  - Agent workspace integration via ShowView action
- **Used By:** Referenced from OFT Main Flow when letter ID is collected
- **Dependencies:**
  - Agent workspace view: ClaimsID
  - Contact attribute: LetterID

### DIFS (Department of Insurance and Financial Services) Flows

#### OCFO-DIFS-Flow.json
- **Type:** CONTACT_FLOW
- **Purpose:** Main flow for DIFS customer inquiries
- **Key Features:**
  - FAQ assistance via Wisdom assistant with CreateWisdomSession
  - Intent classification via Lambda function for dynamic routing
  - Menu interactions via DIFS Menu Bot
  - Queue routing to DIFS General Queue
  - Callback scheduling capability
- **Used By:** DIFS phone number routing (assigned to DIFS phone number)
- **Routes To Queues:**
  - `DIFSGeneralQueue` - Primary queue for all DIFS inquiries after intent classification
  - Routes to `OCFO-DIFS-Customer-Queue` flow when transferring to queue
- **Dependencies:**
  - Lex bots: DIFS Menu Bot (`WVBWY072XC/9DI2QUQBQT`), DIFS Intent Classification (`TENC0GAVYV/UYGYQNNVXF`)
  - Lambda: Intent classification (`connect-qic-dynamic-agent`)
  - Wisdom Assistant: FAQ queries (`cbff5dd7-cdbe-4dbd-809c-51c71dc1599d`)
  - Modules: Greeting, Emergency/Weather, Broadcast

### OCIO Service Desk Flows

#### OCFO_OCIO_Service Desk_Flow.json
- **Type:** CONTACT_FLOW
- **Purpose:** Main Service Desk flow for IT support requests
- **Key Features:**
  - VIP customer detection via Lambda function (`dc-ocfo-dev-vip-check-lambda`)
  - Intent classification for request routing via Lambda (`connect-qic-dynamic-agent`)
  - Queue routing based on request type (Application, Equipment, VPN, Other, VIP)
  - Self-service FAQ via Wisdom assistant
  - Status check flow integration (transfers to `OCFO_OCIO_SD_SelfService_StatusCheck`)
  - SMS notification capability
  - Hours of operation checking
  - Zendesk ticket creation flow integration
- **Used By:** Service Desk phone number routing (assigned to Service Desk phone number)
- **Routes To Queues:**
  - `OCFO_SD_ApplicationRequest` - For application-related requests
  - `OCFO_SD_EquipmentRequest` - For equipment-related requests
  - `OCFO_SD_VPNQuery` - For VPN-related queries
  - `OCFO_SD_OtherRequests` - For other IT support requests
  - `OCFO_SD_VIPQueue` - For VIP customers
  - `Service Desk Default Queue` - Fallback/default queue
  - Routes to `OCFO-Service Desk-Customer-Queue` flow when transferring to queues
- **Dependencies:**
  - Lex bots: Main Menu Bot (`WONQ6G3M35/I4TAFD7TDM`), VIP Self-Service Bot (`FVQ3ZTNMMO/YFQUZQ3VCV`), Other Help Bot (`SOVM3TGXHB/OBIPUPCHM4`)
  - Lambda: VIP check (`dc-ocfo-dev-vip-check-lambda`), Intent classification (`connect-qic-dynamic-agent`)
  - Wisdom Assistant: FAQ queries (`cbff5dd7-cdbe-4dbd-809c-51c71dc1599d`)
  - Modules: Greeting, Emergency/Weather, Broadcast, SMS
  - Hours of Operation: Service Desk (`abb170c0-dde8-46bd-8349-1be9205752f8`)
  - Sub-flows: OCFO_OCIO_SD_SelfService_StatusCheck, OCIO-SD-Zendesk-Ticket-Creation-Flow

#### OCFO_OCIO_SD_SelfService_StatusCheck.json
- **Type:** CONTACT_FLOW
- **Purpose:** Self-service flow for checking ticket status via Zendesk
- **Key Features:**
  - Ticket ID collection via voice or DTMF input
  - Zendesk API integration for status lookup via Lambda
  - Ticket status announcement to customer
  - Queue routing to Status Check Queue for agent assistance if needed
  - Error handling for invalid ticket IDs
  - Retry logic for ticket ID collection
- **Used By:** Referenced from Service Desk Main Flow via `TransferToFlow` action
- **Routes To Queues:**
  - `OCFO_SD_StatusCheck` - Routes to this queue if customer needs agent assistance after status check
  - Routes to `OCFO-Service Desk-Customer-Queue` flow when transferring to queue
- **Dependencies:**
  - Lambda: Zendesk ticket status check (`dc-ocfo-dev-zendesk-ticket-status-check-lambda`)
  - Queue: OCFO_SD_StatusCheck (`9336cd06-e052-4dbc-a205-f7ca3f49a0e9`)
  - Contact attribute: ticketId (stores collected ticket ID)

#### OCIO-SD-Zendesk-Ticket-Creation-Flow.json
- **Type:** CONTACT_FLOW
- **Purpose:** Flow for creating Zendesk tickets via voice interaction
- **Key Features:**
  - Ticket details collection via Get Ticket Details Bot (issueDescription, firstName, lastName, priority, email)
  - Zendesk API integration via Lambda function
  - Ticket confirmation to customer
  - Error handling for ticket creation failures
  - Call recording and logging configuration
- **Used By:** Service Desk ticket creation workflows (can be invoked from Service Desk Main Flow or standalone)
- **Routes To Queues:**
  - May route to Service Desk queues if ticket creation fails and agent assistance needed
- **Dependencies:**
  - Lex bots: Get Ticket Details Bot (`WDO1IM5KLI/WA9G2D5XRH`)
  - Lambda: Zendesk ticket creation (`dc-ocfo-zendesk-create-ticket-lambda`)
  - Contact attributes: Ticket details stored in attributes before Lambda invocation

#### OCFO-Survey-Flow.json
- **Type:** CONTACT_FLOW
- **Purpose:** Post-call survey flow for collecting customer feedback
- **Key Features:**
  - Customer satisfaction rating collection
  - Voice input for survey responses
  - Survey data collection and storage
- **Used By:** Referenced after call completion via contact event hooks
- **Dependencies:**
  - Contact attributes for survey data storage

#### OCFO-Agent-Whisper-Flow.json
- **Type:** CONTACT_FLOW
- **Purpose:** Agent whisper flow providing context and information to agents before call connection
- **Key Features:**
  - Pre-connection agent briefing with queue-specific messages
  - Dynamic whisper messages based on target queue (CCU, OFT, DIFS, Service Desk queues)
  - Customer information and call context display
  - Queue-specific context for improved agent preparedness
- **Used By:** Agent experience enhancement via contact event hooks (configured via `UpdateContactEventHooks`)
- **Dependencies:**
  - Contact attributes: Target queue information, customer data
  - Contact event hooks configuration in parent flows

---

## Flow-to-Queue Routing Matrix

### Complete Flow Routing Overview

| Flow Name | Routes To Queues | Customer Queue Flow | Callback Queue |
|-----------|-----------------|---------------------|----------------|
| **OCFO-CCU-MainFlow** | CarBootQueue, DMVQueue, OtherQueue | OCFO-CCU-Customer-Queue | OFT_CCU_CallbackQueue |
| **OCFO-OFT-Unclaimed-Property-Flow** | SearchQueue, ClaimsPropertyQueue, HolderReportQueue, AuditLetterQueue, OtherLettersQueue | OCFO-OFT-Unclaimed-Property-Customer-Queue | OFT_UnclaimedProperty_CallbackQueue |
| **OCFO-DIFS-Flow** | DIFSGeneralQueue | OCFO-DIFS-Customer-Queue | DIFS_CallbackQueue |
| **OCFO_OCIO_Service Desk_Flow** | OCFO_SD_ApplicationRequest, OCFO_SD_EquipmentRequest, OCFO_SD_VPNQuery, OCFO_SD_OtherRequests, OCFO_SD_VIPQueue, Service Desk Default Queue | OCFO-Service Desk-Customer-Queue | OFT_UnclaimedProperty_CallbackQueue |
| **OCFO_OCIO_SD_SelfService_StatusCheck** | OCFO_SD_StatusCheck | OCFO-Service Desk-Customer-Queue | N/A |
| **OCIO-SD-Zendesk-Ticket-Creation-Flow** | May route to Service Desk queues on error | OCFO-Service Desk-Customer-Queue | N/A |

### Queue Routing Logic

#### CCU Queue Routing
- **CarBootIntent** → `CarBootQueue` → `OCFO-CCU-Customer-Queue`
- **DMVIntent** → `DMVQueue` → `OCFO-CCU-Customer-Queue`
- **HarisAndHarisIntent** → Special routing (may use external number transfer or specialized queue handling)
- **AllOtherIntents (EN) / OtherIntent (ES)** → `OtherQueue` → `OCFO-CCU-Customer-Queue`
- **FAQ Intent** → Self-service via Wisdom (no queue routing, uses FAQ Bot with Lambda content retrieval)
- **RepeatMenu** → Returns to main menu (no queue routing)

#### OFT Queue Routing
- **option1** → `SearchQueue` → `OCFO-OFT-Unclaimed-Property-Customer-Queue`
- **option2** → `ClaimsPropertyQueue` → `OCFO-OFT-Unclaimed-Property-Customer-Queue`
- **option3** → `HolderReportQueue` → `OCFO-OFT-Unclaimed-Property-Customer-Queue`
- **option4** → `AuditLetterQueue` → `OCFO-OFT-Unclaimed-Property-Customer-Queue`
- **Other Letters** → `OtherLettersQueue` → `OCFO-OFT-Unclaimed-Property-Customer-Queue`

#### Service Desk Queue Routing
- **Application Request** → `OCFO_SD_ApplicationRequest` → `OCFO-Service Desk-Customer-Queue`
- **Equipment Request** → `OCFO_SD_EquipmentRequest` → `OCFO-Service Desk-Customer-Queue`
- **VPN Query** → `OCFO_SD_VPNQuery` → `OCFO-Service Desk-Customer-Queue`
- **Other Requests** → `OCFO_SD_OtherRequests` → `OCFO-Service Desk-Customer-Queue`
- **VIP Customer** → `OCFO_SD_VIPQueue` → `OCFO-Service Desk-Customer-Queue`
- **Status Check** → `OCFO_SD_StatusCheck` → `OCFO-Service Desk-Customer-Queue`
- **Default/Fallback** → `Service Desk Default Queue` → `OCFO-Service Desk-Customer-Queue`

#### DIFS Queue Routing
- **All Inquiries** → `DIFSGeneralQueue` → `OCFO-DIFS-Customer-Queue` (after intent classification)

---

## Customer Queue Flows

### OCFO-CCU-Customer-Queue.json
- **Type:** CUSTOMER_QUEUE
- **Purpose:** Handles customers waiting in CCU queues with callback options and queue-specific messaging
- **Key Features:**
  - Queue-specific welcome messages based on target queue
  - Callback scheduling via Callback Bot (collects callback number and preferred time)
  - Music on hold using Short Music Prompt
  - Queue position updates and estimated wait time
  - Callback confirmation and scheduling
  - Error handling for callback failures
- **Used By:** CCU Main Flow when routing to queues via `TransferContactToQueue`
- **Handles These Queues:**
  - `CarBootQueue` (`85ce88c4-8ef7-4696-acd7-e2cef7fa08a3`) - Car boot-related inquiries
  - `DMVQueue` (`73487929-0309-4903-8948-9d994849d62b`) - DMV-related inquiries
  - `OtherQueue` (`7b993cac-2ac1-47ed-a200-df268b515d7c`) - Other CCU inquiries
- **Callback Queue:**
  - `OFT_CCU_CallbackQueue` (`25b67abc-5bac-4736-92e9-9457eecef662`) - Handles scheduled callbacks
- **Dependencies:**
  - Lex bots: Callback Bot (`T2IBMPC1MG/B5BLWZELJS`)
  - Prompts: Short Music Prompt (`4b363246-983d-43b0-a9f0-3164c3898abf`)
  - Contact attributes: Queue name, callback preferences

### OCFO-OFT-Unclaimed-Property-Customer-Queue.json
- **Type:** CUSTOMER_QUEUE
- **Purpose:** Handles customers waiting in OFT Unclaimed Property queues with callback options
- **Key Features:**
  - Queue-specific welcome messages based on target queue (Search, Claims, Holder Reports, Audit Letters, Other Letters)
  - Callback scheduling via Callback Bot
  - Music on hold
  - Queue position and wait time updates
  - Callback confirmation
- **Used By:** OFT Main Flow when routing to queues via `TransferContactToQueue`
- **Handles These Queues:**
  - `SearchQueue` (`ab35bee3-2e50-4120-ae1b-1b9d2c2e0eff`) - Search-related inquiries
  - `ClaimsPropertyQueue` (`a2b18e0b-aa93-4f4f-84cd-584669928683`) - Property claims inquiries
  - `HolderReportQueue` (`c5cee1ed-9692-476e-8a3d-5053978c3822`) - Holder report inquiries
  - `AuditLetterQueue` (`f115e198-eb8e-425e-9e25-e0f023679326`) - Audit letter inquiries
  - `OtherLettersQueue` (`9c0d2d86-f986-44e4-976b-b7fd0553f66a`) - Other letter inquiries
- **Callback Queue:**
  - `OFT_UnclaimedProperty_CallbackQueue` (`58ec3f5c-3296-42e9-9995-56d56429a301`) - Handles scheduled callbacks
- **Dependencies:**
  - Lex bots: Callback Bot (`T2IBMPC1MG/B5BLWZELJS`)
  - Prompts: Short Music Prompt
  - Hours of Operation: OFT Callback Hours (`1b824d7b-0a3a-4fca-9e5e-6ba2141ee81e`) for callback scheduling

### OCFO-DIFS-Customer-Queue.json
- **Type:** CUSTOMER_QUEUE
- **Purpose:** Handles customers waiting in DIFS queues with callback options
- **Key Features:**
  - Queue-specific welcome messages for DIFS General Queue
  - Callback scheduling via Callback Bot
  - Music on hold
  - Queue position updates
  - Callback confirmation
- **Used By:** DIFS Main Flow when routing to queues via `TransferContactToQueue`
- **Handles These Queues:**
  - `DIFSGeneralQueue` (`2835ed56-9737-4b1d-bd73-4474d2f4fef5`) - General DIFS inquiries
- **Callback Queue:**
  - `DIFS_CallbackQueue` (`6907384a-570f-4e80-a578-60245196d5c3`) - Handles scheduled callbacks
- **Dependencies:**
  - Lex bots: Callback Bot (`T2IBMPC1MG/B5BLWZELJS`)
  - Prompts: Short Music Prompt

### OCFO-Service Desk-Customer-Queue.json
- **Type:** CUSTOMER_QUEUE
- **Purpose:** Handles customers waiting in Service Desk queues with callback options and queue-specific messaging
- **Key Features:**
  - Queue-specific welcome messages based on request type (Application, Equipment, VPN, Other, VIP, Status Check)
  - Callback scheduling via Callback Bot
  - Music on hold
  - Queue position and wait time updates
  - VIP queue prioritization messaging
  - Callback confirmation
- **Used By:** Service Desk Main Flow and Status Check Flow when routing to queues via `TransferContactToQueue`
- **Handles These Queues:**
  - `OCFO_SD_ApplicationRequest` (`f87f6aba-7775-409e-ac3c-3941d8cd458c`) - Application request inquiries
  - `OCFO_SD_EquipmentRequest` (`2c8bb91b-3345-4586-b3a9-7051eb44d24d`) - Equipment request inquiries
  - `OCFO_SD_OtherRequests` (`81a3fd0b-a932-4ea9-909e-e5105052e115`) - Other request inquiries
  - `OCFO_SD_VIPQueue` (`fcef8b6a-2b56-440a-af39-e6e24aec0bee`) - VIP customer inquiries
  - `OCFO_SD_VPNQuery` (`0b04380b-1e3b-4861-b509-6b1b4bc2997f`) - VPN query inquiries
  - `OCFO_SD_StatusCheck` (`9336cd06-e052-4dbc-a205-f7ca3f49a0e9`) - Status check inquiries
- **Callback Queue:**
  - `OFT_UnclaimedProperty_CallbackQueue` (`58ec3f5c-3296-42e9-9995-56d56429a301`) - Shared callback queue (also used by OFT)
- **Dependencies:**
  - Lex bots: Callback Bot (`T2IBMPC1MG/B5BLWZELJS`)
  - Prompts: Short Music Prompt
  - Hours of Operation: Service Desk Callback Hours (`19b9141f-5038-46b9-8bd2-d2633a9413f7`) for callback scheduling

---

## Flow-to-Module Usage Matrix

### Complete Module Usage Overview

| Flow Name | Modules Used | Module Purpose in Flow |
|-----------|--------------|------------------------|
| **OCFO-CCU-MainFlow** | GreetingModule, EmergencyWeatherModule, BroadcastModule, GetReferenceNumberModule | Greeting → Emergency check → Broadcast → Reference number collection |
| **OCFO-OFT-Unclaimed-Property-Flow** | GreetingModule, EmergencyWeatherModule, BroadcastModule-OFT, SMSModule, GetLetterId_Module | Greeting → Emergency check → OFT broadcast → SMS option → Letter ID collection |
| **OCFO-DIFS-Flow** | GreetingModule, EmergencyWeatherModule, BroadcastModule | Greeting → Emergency check → Broadcast |
| **OCFO_OCIO_Service Desk_Flow** | GreetingModule, EmergencyWeatherModule, BroadcastModule, SMSModule, ZendeskTicketCreationModule | Greeting → Emergency check → Broadcast → SMS option → Ticket creation |
| **OCFO-CCU-Customer-Queue** | None (uses prompts and Lex bots directly) | N/A |
| **OCFO-OFT-Unclaimed-Property-Customer-Queue** | None (uses prompts and Lex bots directly) | N/A |
| **OCFO-DIFS-Customer-Queue** | None (uses prompts and Lex bots directly) | N/A |
| **OCFO-Service Desk-Customer-Queue** | None (uses prompts and Lex bots directly) | N/A |

### Module Invocation Order in Main Flows

#### Standard Flow Pattern
1. **GreetingModule** - First module invoked in all main flows
2. **EmergencyWeatherModule** - Second module (checks for alerts)
3. **BroadcastModule** - Third module (plays announcements)
4. **Specialized Modules** - Department-specific modules (Reference Number, Letter ID, SMS, Ticket Creation)

#### CCU Flow Module Sequence
```
OCFO-CCU-MainFlow
├── GreetingModule (bilingual greeting)
├── EmergencyWeatherModule (emergency/weather alerts)
├── BroadcastModule (general announcements)
└── GetReferenceNumberModule (reference number collection, if needed)
```

#### OFT Flow Module Sequence
```
OCFO-OFT-Unclaimed-Property-Flow
├── GreetingModule (bilingual greeting)
├── EmergencyWeatherModule (emergency/weather alerts)
├── BroadcastModule-OFT (OFT-specific announcements)
├── SMSModule (SMS notification option)
└── GetLetterId_Module (letter ID collection, if needed)
```

#### Service Desk Flow Module Sequence
```
OCFO_OCIO_Service Desk_Flow
├── GreetingModule (bilingual greeting)
├── EmergencyWeatherModule (emergency/weather alerts)
├── BroadcastModule (general announcements)
├── SMSModule (SMS notification option)
└── ZendeskTicketCreationModule (ticket creation, if needed)
```

---

## Flow Modules

Flow modules are reusable components that can be invoked from multiple flows using the `InvokeFlowModule` action. Modules help maintain consistency and reduce duplication across flows.

### Module Usage Summary

| Module Name | Module ID | Used By Flows | Primary Purpose |
|-------------|-----------|---------------|-----------------|
| GreetingModule | `a1b2c3d4-e5f6-7890-abcd-ef1234567890` | All main flows (CCU, OFT, DIFS, Service Desk) | Bilingual greeting prompts |
| BroadcastModule | `41a60df2-de61-4413-a2b8-cac624966270` | CCU, DIFS, Service Desk flows | General announcements |
| BroadcastModule-OFT | `1ea73546-93d1-4781-a603-ccd2e660633b` | OFT Main Flow | OFT-specific announcements |
| EmergencyWeatherModule | `7dab7330-21c1-4e20-994f-bb48bbdd3316` | All main flows | Emergency/weather alerts |
| SMSModule | `add9614d-2b07-433c-85bf-cdd79807e288` | OFT, Service Desk flows | SMS notifications |
| GetReferenceNumberModule | `57a215e2-8083-409e-b2a1-eae4c91e9ef8` | CCU Main Flow | Reference number collection |
| GetLetterId_Module | `e8254080-f49e-4dab-83d6-0351512fbf14` | OFT Main Flow | Letter ID collection |
| ZendeskTicketCreationModule | `[Module ID]` | Service Desk flows | Zendesk ticket creation |
| UserAuthentication | `[Module ID]` | Various flows | User authentication |

---

### GreetingModule.json
- **Type:** FLOW_MODULE
- **Module ID:** `a1b2c3d4-e5f6-7890-abcd-ef1234567890`
- **Purpose:** Provides bilingual greeting prompts with dynamic language detection
- **Key Features:**
  - Language detection and selection (English/Spanish)
  - Dynamic prompt retrieval via Lambda function
  - Bilingual support with language-specific prompts
  - TTS voice configuration based on language
  - Contact data storage for language preference
- **Used By:** 
  - `OCFO-CCU-MainFlow.json`
  - `OCFO-OFT-Unclaimed-Property-Flow.json`
  - `OCFO-DIFS-Flow.json`
  - `OCFO_OCIO_Service Desk_Flow.json`
- **Dependencies:**
  - Lambda: `ocfo-prompts-lambda` (for prompt content retrieval)
  - Contact attributes: Language preference stored in contact data
- **Input Attributes:** None (uses Lambda for prompt retrieval)
- **Output Attributes:** Language preference stored in contact data
- **Flow Logic:**
  1. Invokes Lambda to retrieve greeting prompt based on language
  2. Plays greeting message to customer
  3. Sets contact data with language preference
  4. Returns control to parent flow

### BroadcastModule.json
- **Type:** FLOW_MODULE
- **Module ID:** `41a60df2-de61-4413-a2b8-cac624966270`
- **Purpose:** Broadcasts general announcements and messages to callers
- **Key Features:**
  - Configurable announcement messages
  - Conditional message playback based on configuration
  - Error handling for missing announcements
- **Used By:**
  - `OCFO-CCU-MainFlow.json`
  - `OCFO-DIFS-Flow.json`
  - `OCFO_OCIO_Service Desk_Flow.json`
- **Dependencies:**
  - Contact attributes: Broadcast configuration (may use dynamic attributes)
- **Input Attributes:** Broadcast message configuration
- **Output Attributes:** None
- **Flow Logic:**
  1. Checks for broadcast message configuration
  2. Plays announcement if configured
  3. Returns control to parent flow (continues even if no broadcast)

### BroadcastModule-OFT-Unclaimed-Property.json
- **Type:** FLOW_MODULE
- **Module ID:** `1ea73546-93d1-4781-a603-ccd2e660633b`
- **Purpose:** OFT-specific broadcast module for unclaimed property announcements
- **Key Features:**
  - OFT-specific announcement messages
  - Unclaimed property context-aware messaging
  - Conditional playback based on OFT configuration
- **Used By:**
  - `OCFO-OFT-Unclaimed-Property-Flow.json`
- **Dependencies:**
  - Contact attributes: OFT-specific broadcast configuration
- **Input Attributes:** OFT broadcast message configuration
- **Output Attributes:** None
- **Flow Logic:**
  1. Checks for OFT-specific broadcast configuration
  2. Plays OFT announcement if configured
  3. Returns control to parent flow

### Emergency-Weather Module.json
- **Type:** FLOW_MODULE
- **Module ID:** `7dab7330-21c1-4e20-994f-bb48bbdd3316`
- **Purpose:** Handles emergency and weather-related announcements
- **Key Features:**
  - Emergency alert detection and playback
  - Weather notification messages
  - Priority messaging (emergency alerts override other messages)
  - Conditional logic for alert activation
- **Used By:**
  - `OCFO-CCU-MainFlow.json`
  - `OCFO-OFT-Unclaimed-Property-Flow.json`
  - `OCFO-DIFS-Flow.json`
  - `OCFO_OCIO_Service Desk_Flow.json`
- **Dependencies:**
  - Contact attributes: Emergency/weather alert configuration
- **Input Attributes:** Emergency/weather alert status
- **Output Attributes:** None
- **Flow Logic:**
  1. Checks for active emergency/weather alerts
  2. Plays alert message if active
  3. Returns control to parent flow (continues even if no alerts)

### SMS-Module.json
- **Type:** FLOW_MODULE
- **Module ID:** `add9614d-2b07-433c-85bf-cdd79807e288`
- **Purpose:** Collects customer phone numbers and sends SMS messages
- **Key Features:**
  - Phone number collection from customer endpoint or manual entry
  - Phone number validation and formatting
  - SMS delivery via `MessageParticipant` action
  - Error handling for invalid numbers with retry logic
  - Dynamic SMS number attribute management
  - LOB-based routing logic for different departments
- **Used By:**
  - `OCFO-OFT-Unclaimed-Property-Flow.json`
  - `OCFO_OCIO_Service Desk_Flow.json`
- **Dependencies:**
  - Contact attributes: `CustomerSMSNumber` (stores SMS destination), `LOB` (Line of Business) for routing logic
- **Input Attributes:**
  - `CustomerSMSNumber` - Phone number for SMS (may be from customer endpoint or collected)
  - `LOB` - Line of Business identifier
- **Output Attributes:**
  - `CustomerSMSNumber` - Validated and formatted phone number
- **Flow Logic:**
  1. Checks if `CustomerSMSNumber` exists from customer endpoint
  2. If not present, prompts customer for phone number
  3. Validates phone number format
  4. Stores validated number in `CustomerSMSNumber` attribute
  5. Sends SMS message using `MessageParticipant` action
  6. Handles errors with retry logic (max attempts configured)
  7. Returns control to parent flow

### OFT-CCU-ReferenceNumberModule.json
- **Type:** FLOW_MODULE
- **Module ID:** `57a215e2-8083-409e-b2a1-eae4c91e9ef8`
- **Purpose:** Collects customer reference numbers via Lex bot interaction
- **Key Features:**
  - English and Spanish Lex bot integration (dynamic bot selection)
  - Reference number collection via Get Reference Bot
  - Reference number validation and confirmation
  - Intent handling (GetReferenceNumber, ConfirmNumber, Press2)
  - Error handling for bot failures
  - Stores reference number in contact attributes
- **Used By:**
  - `OCFO-CCU-MainFlow.json`
- **Dependencies:**
  - Lex bots: Get Reference Bot English (`EQE9XDVGCZ/QODLFKPGS1`), Get Reference Bot Spanish (`EQE9XDVGCZ/DZKJKIZBQG`)
  - Contact attributes: `GetReferenceBotEnglish`, `GetReferenceBotSpanish` (bot ARNs), `language` (for bot selection)
- **Input Attributes:**
  - `language` - Customer language preference (determines which bot to use)
  - `GetReferenceBotEnglish` - ARN for English bot alias
  - `GetReferenceBotSpanish` - ARN for Spanish bot alias
- **Output Attributes:**
  - `referenceNumber` - Collected reference number from Lex bot slot
- **Flow Logic:**
  1. Determines language preference from contact attributes
  2. Selects appropriate Lex bot (English or Spanish)
  3. Connects customer to Get Reference Bot
  4. Collects reference number via bot slot (`ReferenceNumber`)
  5. Validates reference number format
  6. Stores reference number in `referenceNumber` attribute
  7. Returns control to parent flow

### OFT-Unclaimed-Property-GetLetterID-Module.json
- **Type:** FLOW_MODULE
- **Module ID:** `e8254080-f49e-4dab-83d6-0351512fbf14`
- **Purpose:** Collects letter IDs for unclaimed property inquiries via Lex bot
- **Key Features:**
  - Letter ID collection via Get Letter ID Bot
  - Integration with OFT Menu Bot for confirmation
  - Letter ID validation and confirmation flow
  - Intent handling (GetCustomerLetterID, option1/option2 for confirmation)
  - Error handling for bot failures
  - Stores letter ID in contact attributes
- **Used By:**
  - `OCFO-OFT-Unclaimed-Property-Flow.json`
- **Dependencies:**
  - Lex bots: Get Letter ID Bot (`LGMWUQBUQ3/RIDZLO90JV`), OFT Menu Bot (`GMDZOTMTJI/W2PGSZTMBW`)
  - Contact attributes: `GetLetterID_LexBot`, `OFT_LexBot` (bot ARNs)
- **Input Attributes:**
  - `GetLetterID_LexBot` - ARN for Get Letter ID Bot alias
  - `OFT_LexBot` - ARN for OFT Menu Bot alias
- **Output Attributes:**
  - `LetterID` - Collected letter ID from Lex bot slot
- **Flow Logic:**
  1. Prompts customer to enter letter ID
  2. Connects customer to Get Letter ID Bot
  3. Collects letter ID via bot slot (`LetterID`)
  4. Stores letter ID in `LetterID` attribute
  5. Confirms letter ID with customer via OFT Menu Bot
  6. Returns control to parent flow

### OCIO-SD-Zendesk-Ticket-Creation-Module.json
- **Type:** FLOW_MODULE
- **Module ID:** `[To be added from ARN table]`
- **Purpose:** Module for creating Zendesk tickets via voice interaction
- **Key Features:**
  - Ticket details collection via Get Ticket Details Bot
  - Collects multiple ticket fields (issueDescription, firstName, lastName, priority, email)
  - Zendesk API integration via Lambda function
  - Ticket confirmation to customer
  - Error handling for ticket creation failures
  - Stores ticket details in contact attributes before Lambda invocation
- **Used By:**
  - `OCFO_OCIO_Service Desk_Flow.json`
  - `OCIO-SD-Zendesk-Ticket-Creation-Flow.json` (may use module or standalone flow)
- **Dependencies:**
  - Lex bots: Get Ticket Details Bot (`WDO1IM5KLI/WA9G2D5XRH`)
  - Lambda: Zendesk ticket creation (`dc-ocfo-zendesk-create-ticket-lambda`)
  - Contact attributes: Ticket details stored before Lambda call
- **Input Attributes:**
  - None (collects all data via Lex bot)
- **Output Attributes:**
  - `issueDescription` - Issue description from bot slot
  - `firstName` - Customer first name from bot slot
  - `lastName` - Customer last name from bot slot
  - `priority` - Ticket priority from bot slot
  - `email` - Customer email from bot slot
  - `ticketId` - Created ticket ID (from Lambda response)
- **Flow Logic:**
  1. Connects customer to Get Ticket Details Bot
  2. Collects ticket details via bot slots (issueDescription, firstName, lastName, priority, email)
  3. Stores ticket details in contact attributes
  4. Invokes Lambda function to create Zendesk ticket
  5. Receives ticket ID from Lambda response
  6. Confirms ticket creation to customer
  7. Handles errors with appropriate error messages
  8. Returns control to parent flow

### UserAuthentication.json
- **Type:** FLOW_MODULE
- **Module ID:** `[To be added from ARN table]`
- **Purpose:** Handles user authentication and verification
- **Key Features:**
  - User authentication verification
  - Authentication credentials collection
  - Queue routing for authenticated users
  - Error handling for authentication failures
  - Retry logic for failed authentication attempts
- **Used By:**
  - Various flows requiring authentication (specific flows to be documented)
- **Dependencies:**
  - Queue: User Authentication Queue (`1f3b66e0-dcb3-4240-81b8-21a3d67cf0e3`)
  - Contact attributes: Authentication credentials
- **Input Attributes:**
  - Authentication credentials (collected via input or passed from parent flow)
- **Output Attributes:**
  - Authentication status
  - User information (if authenticated)
- **Flow Logic:**
  1. Collects authentication credentials from customer
  2. Validates credentials
  3. Routes authenticated users to User Authentication Queue
  4. Handles authentication failures with retry logic
  5. Returns control to parent flow

---

### Module Invocation Pattern

Modules are invoked using the `InvokeFlowModule` action:

```json
{
  "Type": "InvokeFlowModule",
  "Parameters": {
    "FlowModuleId": "$.Attributes.{ModuleARNAttribute}"
  },
  "Transitions": {
    "NextAction": "ContinueAfterModule",
    "Errors": [
      {
        "NextAction": "HandleModuleError",
        "ErrorType": "NoMatchingError"
      }
    ]
  }
}
```

**Key Points:**
- Module ARNs are stored in contact attributes (e.g., `GreetingModule`, `BroadcastModule`)
- Modules can return control via `EndFlowModuleExecution` action
- Error handling should be implemented for module invocation failures
- Modules can access and modify contact attributes from parent flow
- Modules can invoke other modules (nested module calls)

---

## AWS Resource ARNs

### Lambda Functions

#### Lambda ARN Format
Lambda functions use the format: `arn:aws:lambda:{region}:{account-id}:function:{function-name}`

#### Function Details

| Function Name | Function ARN | Region | Account ID | Used By | Purpose | Invocation Pattern |
|--------------|--------------|--------|------------|---------|---------|-------------------|
| FAQ Content Retrieval | `arn:aws:lambda:us-west-2:648867426675:function:dc-ocfo-faq-content-retrieval-function` | us-west-2 | 648867426675 | OCFO-CCU-MainFlow | Retrieves FAQ content from knowledge base | Synchronous invocation before Lex FAQ bot |
| VIP Check | `arn:aws:lambda:us-west-2:648867426675:function:dc-ocfo-dev-vip-check-lambda` | us-west-2 | 648867426675 | OCFO_OCIO_Service Desk_Flow | Checks if caller phone number has VIP status | Synchronous invocation for routing decision |
| Intent Classification | `arn:aws:lambda:us-west-2:648867426675:function:connect-qic-dynamic-agent` | us-west-2 | 648867426675 | OCFO_OCIO_Service Desk_Flow, OCFO-DIFS-Flow, OCFO-CCU-MainFlow | Classifies customer intent for routing (QiC - Query Intent Classification) | Synchronous invocation for dynamic intent classification |
| Zendesk Ticket Status Check | `arn:aws:lambda:us-west-2:648867426675:function:dc-ocfo-dev-zendesk-ticket-status-check-lambda` | us-west-2 | 648867426675 | OCFO_OCIO_SD_SelfService_StatusCheck | Queries Zendesk API for ticket status | Synchronous invocation with ticket ID |
| Zendesk Ticket Creation | `arn:aws:lambda:us-west-2:648867426675:function:dc-ocfo-zendesk-create-ticket-lambda` | us-west-2 | 648867426675 | OCIO-SD-Zendesk-Ticket-Creation-Flow, OCIO-SD-Zendesk-Ticket-Creation-Module | Creates tickets in Zendesk via API | Synchronous invocation with ticket details |
| Prompts Lambda | `arn:aws:lambda:us-west-2:648867426675:function:ocfo-prompts-lambda` | us-west-2 | 648867426675 | GreetingModule | Retrieves greeting prompts based on ALIAS and ContactFlowName | Synchronous invocation for dynamic prompt retrieval |

#### Lambda Function Notes
- **Account ID:** `648867426675` (OCFO AWS account)
- **Region:** `us-west-2` (Oregon)
- **Naming Convention:** Functions follow pattern `dc-ocfo-{purpose}-{type}` or `ocfo-{purpose}-lambda`
- **Environment:** Some functions use `-dev-` suffix for development environment
- **Permissions:** All Lambda functions require Connect service permissions to be invoked from flows

---

### Lex V2 Bots

#### Overview
The OCFO Connect instance uses **16 Lex V2 bot aliases** across **12 unique bots** for natural language understanding and customer interaction. Bots are organized by department (CCU, OFT, Service Desk, DIFS) with some shared bots used across multiple flows.

**Key Statistics:**
- **Total Bot Aliases:** 16
- **Unique Bots:** 12 (some bots have multiple language aliases)
- **Bilingual Bots:** 3 bots (CCU Main Menu, CCU FAQ, Get Reference Bot)
- **Language Support:** English (all bots), Spanish (5 aliases)
- **Lambda-Based Bots:** 2 (Intent Classification for Service Desk and DIFS)

#### Bot ARN Format
Lex V2 bots use the format: `arn:aws:lex:{region}:{account-id}:bot-alias/{bot-id}/{alias-id}`

**Components:**
- **Region:** `us-west-2` (Oregon)
- **Account ID:** `648867426675` (OCFO AWS account)
- **Bot ID:** Unique identifier for each Lex bot (e.g., `00XJ0SQDIM`)
- **Alias ID:** Specific alias/version of the bot (e.g., `NTOMK17ZY1` for English, `OMUBGBAB0S` for Spanish)

#### CCU Bots

| Bot Name | Bot ID | Alias ID | Alias ARN | Used By | Intents/Slots | Purpose |
|----------|--------|----------|-----------|---------|---------------|---------|
| CCU Main Menu (English) | `00XJ0SQDIM` | `NTOMK17ZY1` | `arn:aws:lex:us-west-2:648867426675:bot-alias/00XJ0SQDIM/NTOMK17ZY1` | OCFO-CCU-MainFlow | CarBootIntent, HarisAndHarisIntent, DMVIntent, AllOtherIntents, FAQ, RepeatMenu | Processes main menu selections in English |
| CCU Main Menu (Spanish) | `00XJ0SQDIM` | `OMUBGBAB0S` | `arn:aws:lex:us-west-2:648867426675:bot-alias/00XJ0SQDIM/OMUBGBAB0S` | OCFO-CCU-MainFlow | CarBootIntent, HarisAndHarisIntent, DMVIntent, OtherIntent, FAQ, RepeatMenu | Processes main menu selections in Spanish |
| CCU FAQ (English) | `47RGPFICWG` | `QJ3ZE2YYKV` | `arn:aws:lex:us-west-2:648867426675:bot-alias/47RGPFICWG/QJ3ZE2YYKV` | OCFO-CCU-MainFlow | FAQ queries | Handles FAQ queries in English after Lambda retrieves FAQ content |
| CCU FAQ (Spanish) | `47RGPFICWG` | `JEBWUMGF05` | `arn:aws:lex:us-west-2:648867426675:bot-alias/47RGPFICWG/JEBWUMGF05` | OCFO-CCU-MainFlow | FAQ queries | Handles FAQ queries in Spanish after Lambda retrieves FAQ content |
| Language Selection | `J0UZRSYJYF` | `0VHJUWHX1Z` | `arn:aws:lex:us-west-2:648867426675:bot-alias/J0UZRSYJYF/0VHJUWHX1Z` | OCFO-CCU-MainFlow | EnglishLanguage, SpanishLanguage, OtherLanguage | Determines customer language preference |

#### OFT Bots

| Bot Name | Bot ID | Alias ID | Alias ARN | Used By | Intents/Slots | Purpose |
|----------|--------|----------|-----------|---------|---------------|---------|
| OFT Menu Bot | `GMDZOTMTJI` | `W2PGSZTMBW` | `arn:aws:lex:us-west-2:648867426675:bot-alias/GMDZOTMTJI/W2PGSZTMBW` | OCFO-OFT-Unclaimed-Property-Flow, OFT-Unclaimed-Property-GetLetterID-Module | option1, option2, option3, option4, GetCustomerLetterID, option1/option2 (confirmation) | Handles main menu, letter ID collection, and confirmation |
| Get Letter ID Bot | `LGMWUQBUQ3` | `RIDZLO90JV` | `arn:aws:lex:us-west-2:648867426675:bot-alias/LGMWUQBUQ3/RIDZLO90JV` | OCFO-OFT-Unclaimed-Property-Flow | Letter ID collection | Collects letter IDs for unclaimed property inquiries |
| Get Reference Bot (English) | `EQE9XDVGCZ` | `QODLFKPGS1` | `arn:aws:lex:us-west-2:648867426675:bot-alias/EQE9XDVGCZ/QODLFKPGS1` | OFT-CCU-ReferenceNumberModule | Reference number collection | Collects reference numbers in English |
| Get Reference Bot (Spanish) | `EQE9XDVGCZ` | `DZKJKIZBQG` | `arn:aws:lex:us-west-2:648867426675:bot-alias/EQE9XDVGCZ/DZKJKIZBQG` | OFT-CCU-ReferenceNumberModule | Reference number collection | Collects reference numbers in Spanish |

#### Service Desk Bots

| Bot Name | Bot ID | Alias ID | Alias ARN | Used By | Intents/Slots | Purpose |
|----------|--------|----------|-----------|---------|---------------|---------|
| Service Desk Main Menu | `WONQ6G3M35` | `I4TAFD7TDM` | `arn:aws:lex:us-west-2:648867426675:bot-alias/WONQ6G3M35/I4TAFD7TDM` | OCFO_OCIO_Service Desk_Flow | Menu selections | Handles main menu interactions for Service Desk (Bot Name: OCIO_Service_Desk_MenuSelection) |
| Service Desk VIP Self-Service | `FVQ3ZTNMMO` | `YFQUZQ3VCV` | `arn:aws:lex:us-west-2:648867426675:bot-alias/FVQ3ZTNMMO/YFQUZQ3VCV` | OCFO_OCIO_Service Desk_Flow | VIP menu selections | Handles VIP self-service menu |
| Service Desk Other Help | `SOVM3TGXHB` | `OBIPUPCHM4` | `arn:aws:lex:us-west-2:648867426675:bot-alias/SOVM3TGXHB/OBIPUPCHM4` | OCFO_OCIO_Service Desk_Flow | Other help requests | Handles other help requests (Bot Name: SDOtherHelp) |
| Get Ticket Details Bot | `WDO1IM5KLI` | `WA9G2D5XRH` | `arn:aws:lex:us-west-2:648867426675:bot-alias/WDO1IM5KLI/WA9G2D5XRH` | OCIO-SD-Zendesk-Ticket-Creation-Flow, OCIO-SD-Zendesk-Ticket-Creation-Module | issueDescription, firstName, lastName, priority, email | Collects ticket details for Zendesk creation (Bot Name: ServiceDesk_GetTicketDetails) |
| Intent Classification Bot | N/A | N/A | N/A | OCFO_OCIO_Service Desk_Flow | Intent classification | Classifies customer intent for routing (Bot Name: QiC-ServiceDesk) |

#### DIFS Bots

| Bot Name | Bot ID | Alias ID | Alias ARN | Used By | Intents/Slots | Purpose |
|----------|--------|----------|-----------|---------|---------------|---------|
| DIFS Menu Bot | `WVBWY072XC` | `9DI2QUQBQT` | `arn:aws:lex:us-west-2:648867426675:bot-alias/WVBWY072XC/9DI2QUQBQT` | OCFO-DIFS-Flow | Menu interactions | Handles DIFS menu interactions |
| DIFS Intent Classification | `TENC0GAVYV` | `UYGYQNNVXF` | `arn:aws:lex:us-west-2:648867426675:bot-alias/TENC0GAVYV/UYGYQNNVXF` | OCFO-DIFS-Flow | Intent classification | Classifies DIFS customer intent (Bot Name: QiC-DIFS) |

#### Shared Bots

| Bot Name | Bot ID | Alias ID | Alias ARN | Used By | Intents/Slots | Purpose |
|----------|--------|----------|-----------|---------|---------------|---------|
| Callback Bot | `T2IBMPC1MG` | `B5BLWZELJS` | `arn:aws:lex:us-west-2:648867426675:bot-alias/T2IBMPC1MG/B5BLWZELJS` | All Customer Queue flows | Callback number, preferred time | Handles callback scheduling across all queue flows |

#### Lex Bot Intent and Slot Details

##### CCU Main Menu Bot Intents
- **CarBootIntent:** Routes to CarBootQueue
- **HarisAndHarisIntent:** Routes to specialized queue
- **DMVIntent:** Routes to DMVQueue
- **AllOtherIntents (EN) / OtherIntent (ES):** Routes to OtherQueue
- **FAQ:** Triggers FAQ flow with Wisdom assistant
- **RepeatMenu:** Repeats main menu options

##### OFT Menu Bot Intents
- **option1:** Search-related inquiries → SearchQueue
- **option2:** Claims inquiries → ClaimsPropertyQueue
- **option3:** Holder reports → HolderReportQueue
- **option4:** Audit letters → AuditLetterQueue
- **GetCustomerLetterID:** Collects letter ID via slot
- **Confirmation (option1/option2):** Confirms letter ID collection

##### Service Desk Bot Intents
- **Main Menu:** Routes to ApplicationRequest, EquipmentRequest, VPNQuery, OtherRequests, or VIPQueue
- **VIP Self-Service:** Provides VIP-specific menu options
- **Other Help:** Routes to OtherRequests queue
- **Ticket Creation:** Collects ticket details via slots (issueDescription, firstName, lastName, priority, email)

##### Callback Bot Intents
- **Callback Request:** Collects callback phone number and preferred time via slots
- **Callback Confirmation:** Confirms callback scheduling

##### Language Selection Bot Intents
- **EnglishLanguage:** Sets language to English
- **SpanishLanguage:** Sets language to Spanish
- **OtherLanguage:** Handles other language preferences

#### Lex Bot Slot Information

##### Get Reference Bot Slots
- **ReferenceNumber:** Alphanumeric reference number (English/Spanish variants)

##### Get Letter ID Bot Slots
- **LetterID:** Alphanumeric letter identifier

##### Get Ticket Details Bot Slots
- **issueDescription:** Text description of the issue
- **firstName:** Customer first name
- **lastName:** Customer last name
- **priority:** Ticket priority level
- **email:** Customer email address

##### Callback Bot Slots
- **CallbackNumber:** Phone number for callback
- **PreferredTime:** Preferred callback time/date

#### Lex Bot Usage Notes
- **Bot IDs:** Unique identifiers for each Lex bot. Multiple aliases can exist for the same bot (e.g., English/Spanish versions)
- **Alias IDs:** Specific versions/aliases of bots (e.g., production, development, language variants)
- **Bot Names:** Internal names used in flow JSON files (e.g., `ServiceDesk_GetTicketDetails`, `QiC-ServiceDesk`, `OCIO_Service_Desk_MenuSelection`)
- **Intent Classification:** Some bots use Lambda functions for dynamic intent classification (QiC-ServiceDesk, QiC-DIFS)
- **Language Support:** CCU and Reference Number bots have separate English and Spanish aliases
- **Slot Fulfillment:** Bots collect slot values which are accessed via `$.Lex.Slots.{slotName}` in flows
- **Intent Recognition:** Bot intents are accessed via `$.Lex.IntentName` in flow conditions
- **Confidence Scores:** Bot confidence scores available via `$.Lex.ConfidenceScore`
- **Session Attributes:** Bot session attributes persist across multiple bot interactions
- **Error Handling:** Bot errors handled via error transitions (NoMatch, NoInput, Timeout)

---

### Wisdom Assistants

#### Wisdom ARN Format
Wisdom assistants use the format: `arn:aws:wisdom:{region}:{account-id}:assistant/{assistant-id}`

| Assistant Name | Assistant ID | ARN | Region | Account ID | Used By | Purpose |
|----------------|--------------|-----|--------|------------|---------|---------|
| FAQ Assistant | `cbff5dd7-cdbe-4dbd-809c-51c71dc1599d` | `arn:aws:wisdom:us-west-2:648867426675:assistant/cbff5dd7-cdbe-4dbd-809c-51c71dc1599d` | us-west-2 | 648867426675 | OCFO-CCU-MainFlow, OCFO_OCIO_Service Desk_Flow, OCFO-DIFS-Flow | Creates Wisdom session for FAQ assistance. Used via `CreateWisdomSession` action for self-service FAQ help |

#### Wisdom Assistant Notes
- **Assistant ID:** `cbff5dd7-cdbe-4dbd-809c-51c71dc1599d`
- **Usage:** Used with `CreateWisdomSession` action in flows
- **Integration:** Works with Lex bots for FAQ handling (CCU FAQ bots use this assistant)
- **Knowledge Base:** Connected to knowledge base for FAQ content retrieval

---

### Queues

#### CCU Queues

| Queue Name | Queue ID | ARN | Used By | Purpose | Triggered By Intent | Customer Queue Flow |
|------------|----------|-----|---------|---------|-------------------|---------------------|
| CarBootQueue | `85ce88c4-8ef7-4696-acd7-e2cef7fa08a3` | `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/85ce88c4-8ef7-4696-acd7-e2cef7fa08a3` | OCFO-CCU-MainFlow | Routes car boot-related inquiries | CarBootIntent from CCU Main Menu Bot | OCFO-CCU-Customer-Queue |
| DMVQueue | `73487929-0309-4903-8948-9d994849d62b` | `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/73487929-0309-4903-8948-9d994849d62b` | OCFO-CCU-MainFlow | Routes DMV-related inquiries | DMVIntent from CCU Main Menu Bot | OCFO-CCU-Customer-Queue |
| OtherQueue | `7b993cac-2ac1-47ed-a200-df268b515d7c` | `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/7b993cac-2ac1-47ed-a200-df268b515d7c` | OCFO-CCU-MainFlow | Routes other CCU inquiries | AllOtherIntents (EN) / OtherIntent (ES) from CCU Main Menu Bot | OCFO-CCU-Customer-Queue |
| OFT_CCU_CallbackQueue | `25b67abc-5bac-4736-92e9-9457eecef662` | `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/25b67abc-5bac-4736-92e9-9457eecef662` | OCFO-CCU-Customer-Queue | Handles callback requests for CCU | Callback Bot confirmation in CCU Customer Queue flow | N/A (Callback queue) |

#### OFT Unclaimed Property Queues

| Queue Name | Queue ID | ARN | Used By | Purpose | Triggered By Intent | Customer Queue Flow |
|------------|----------|-----|---------|---------|-------------------|---------------------|
| SearchQueue | `ab35bee3-2e50-4120-ae1b-1b9d2c2e0eff` | `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/ab35bee3-2e50-4120-ae1b-1b9d2c2e0eff` | OCFO-OFT-Unclaimed-Property-Flow | Routes search-related inquiries | option1 from OFT Menu Bot | OCFO-OFT-Unclaimed-Property-Customer-Queue |
| ClaimsPropertyQueue | `a2b18e0b-aa93-4f4f-84cd-584669928683` | `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/a2b18e0b-aa93-4f4f-84cd-584669928683` | OCFO-OFT-Unclaimed-Property-Flow | Routes property claims inquiries | option2 from OFT Menu Bot | OCFO-OFT-Unclaimed-Property-Customer-Queue |
| HolderReportQueue | `c5cee1ed-9692-476e-8a3d-5053978c3822` | `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/c5cee1ed-9692-476e-8a3d-5053978c3822` | OCFO-OFT-Unclaimed-Property-Flow | Routes holder report inquiries | option3 from OFT Menu Bot | OCFO-OFT-Unclaimed-Property-Customer-Queue |
| AuditLetterQueue | `f115e198-eb8e-425e-9e25-e0f023679326` | `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/f115e198-eb8e-425e-9e25-e0f023679326` | OCFO-OFT-Unclaimed-Property-Flow | Routes audit letter inquiries | option4 from OFT Menu Bot | OCFO-OFT-Unclaimed-Property-Customer-Queue |
| OtherLettersQueue | `9c0d2d86-f986-44e4-976b-b7fd0553f66a` | `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/9c0d2d86-f986-44e4-976b-b7fd0553f66a` | OCFO-OFT-Unclaimed-Property-Flow | Routes other letter inquiries | Other/Default selection | OCFO-OFT-Unclaimed-Property-Customer-Queue |
| OFT_UnclaimedProperty_CallbackQueue | `58ec3f5c-3296-42e9-9995-56d56429a301` | `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/58ec3f5c-3296-42e9-9995-56d56429a301` | OCFO-OFT-Unclaimed-Property-Flow, OCFO-OFT-Unclaimed-Property-Customer-Queue, OCFO-Service Desk-Customer-Queue | Handles callback requests for OFT and Service Desk | Callback Bot confirmation | N/A (Callback queue) |

#### DIFS Queues

| Queue Name | Queue ID | ARN | Used By | Purpose | Triggered By Intent | Customer Queue Flow |
|------------|----------|-----|---------|---------|-------------------|---------------------|
| DIFSGeneralQueue | `2835ed56-9737-4b1d-bd73-4474d2f4fef5` | `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/2835ed56-9737-4b1d-bd73-4474d2f4fef5` | OCFO-DIFS-Flow | Routes general DIFS inquiries | Intent classification via Lambda or DIFS Menu Bot | OCFO-DIFS-Customer-Queue |
| DIFS_CallbackQueue | `6907384a-570f-4e80-a578-60245196d5c3` | `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/6907384a-570f-4e80-a578-60245196d5c3` | OCFO-DIFS-Customer-Queue | Handles callback requests for DIFS | Callback Bot confirmation | N/A (Callback queue) |

#### Service Desk Queues

| Queue Name | Queue ID | ARN | Used By | Purpose | Triggered By Intent | Customer Queue Flow |
|------------|----------|-----|---------|---------|-------------------|---------------------|
| OCFO_SD_ApplicationRequest | `f87f6aba-7775-409e-ac3c-3941d8cd458c` | `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/f87f6aba-7775-409e-ac3c-3941d8cd458c` | OCFO_OCIO_Service Desk_Flow | Routes application request inquiries | Application Request intent from Service Desk Main Menu Bot or Intent Classification | OCFO-Service Desk-Customer-Queue |
| OCFO_SD_EquipmentRequest | `2c8bb91b-3345-4586-b3a9-7051eb44d24d` | `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/2c8bb91b-3345-4586-b3a9-7051eb44d24d` | OCFO_OCIO_Service Desk_Flow | Routes equipment request inquiries | Equipment Request intent from Service Desk Main Menu Bot or Intent Classification | OCFO-Service Desk-Customer-Queue |
| OCFO_SD_OtherRequests | `81a3fd0b-a932-4ea9-909e-e5105052e115` | `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/81a3fd0b-a932-4ea9-909e-e5105052e115` | OCFO_OCIO_Service Desk_Flow | Routes other request inquiries | Other Requests intent from Service Desk Main Menu Bot, Other Help Bot, or Intent Classification | OCFO-Service Desk-Customer-Queue |
| OCFO_SD_VIPQueue | `fcef8b6a-2b56-440a-af39-e6e24aec0bee` | `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/fcef8b6a-2b56-440a-af39-e6e24aec0bee` | OCFO_OCIO_Service Desk_Flow | Routes VIP customer inquiries | VIP customer detected via Lambda VIP check | OCFO-Service Desk-Customer-Queue |
| OCFO_SD_VPNQuery | `0b04380b-1e3b-4861-b509-6b1b4bc2997f` | `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/0b04380b-1e3b-4861-b509-6b1b4bc2997f` | OCFO_OCIO_Service Desk_Flow | Routes VPN query inquiries | VPN Query intent from Service Desk Main Menu Bot or Intent Classification | OCFO-Service Desk-Customer-Queue |
| OCFO_SD_StatusCheck | `9336cd06-e052-4dbc-a205-f7ca3f49a0e9` | `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/9336cd06-e052-4dbc-a205-f7ca3f49a0e9` | OCFO_OCIO_SD_SelfService_StatusCheck | Routes status check inquiries | Status check flow when agent assistance needed after self-service | OCFO-Service Desk-Customer-Queue |
| Service Desk Default Queue | `bc271416-8a09-478f-8b07-11b729cacb50` | `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/bc271416-8a09-478f-8b07-11b729cacb50` | OCFO_OCIO_Service Desk_Flow | Default queue for Service Desk | Fallback/default routing when no specific queue matches | OCFO-Service Desk-Customer-Queue |

#### Other Queues

| Queue Name | Queue ID | ARN | Used By | Purpose |
|------------|----------|-----|---------|---------|
| User Authentication Queue | `1f3b66e0-dcb3-4240-81b8-21a3d67cf0e3` | `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/1f3b66e0-dcb3-4240-81b8-21a3d67cf0e3` | UserAuthentication module | Routes authenticated users |

---

### Flow Modules ARNs

#### Module ARN Format
Flow modules use the format: `arn:aws:connect:{region}:{account-id}:instance/{instance-id}/flow-module/{module-id}`

| Module Name | Module ID | ARN | Used By | Purpose | Key Dependencies |
|-------------|-----------|-----|---------|---------|------------------|
| GreetingModule | `[Module ID]` | `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/flow-module/{id}` | All main flows (CCU, OFT, DIFS, Service Desk) | Bilingual greeting prompts | Lambda: ocfo-prompts-lambda |
| BroadcastModule | `41a60df2-de61-4413-a2b8-cac624966270` | `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/flow-module/41a60df2-de61-4413-a2b8-cac624966270` | CCU, DIFS, Service Desk flows | Broadcasts announcements | Contact attributes for configuration |
| BroadcastModule (OFT) | `1ea73546-93d1-4781-a603-ccd2e660633b` | `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/flow-module/1ea73546-93d1-4781-a603-ccd2e660633b` | OFT Main Flow | OFT-specific broadcasts | Contact attributes for OFT configuration |
| EmergencyWeatherModule | `7dab7330-21c1-4e20-994f-bb48bbdd3316` | `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/flow-module/7dab7330-21c1-4e20-994f-bb48bbdd3316` | CCU, OFT, DIFS, Service Desk flows | Handles emergency/weather alerts | Contact attributes for alert status |
| SMSModule | `add9614d-2b07-433c-85bf-cdd79807e288` | `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/flow-module/add9614d-2b07-433c-85bf-cdd79807e288` | OFT, Service Desk flows | Sends SMS messages | Contact attributes: CustomerSMSNumber, LOB |
| GetReferenceNumberModule | `57a215e2-8083-409e-b2a1-eae4c91e9ef8` | `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/flow-module/57a215e2-8083-409e-b2a1-eae4c91e9ef8` | OCFO-CCU-MainFlow | Collects reference numbers | Lex: Get Reference Bot (EN/ES) |
| GetLetterId_Module | `e8254080-f49e-4dab-83d6-0351512fbf14` | `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/flow-module/e8254080-f49e-4dab-83d6-0351512fbf14` | OCFO-OFT-Unclaimed-Property-Flow | Collects letter IDs | Lex: Get Letter ID Bot, OFT Menu Bot |
| ZendeskTicketCreationModule | `[Module ID]` | `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/flow-module/{id}` | Service Desk flows | Zendesk ticket creation | Lex: Get Ticket Details Bot, Lambda: Zendesk creation |
| UserAuthentication | `[Module ID]` | `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/flow-module/{id}` | Various flows | User authentication | Queue: User Authentication Queue |

---

### Prompts

#### Prompt ARN Format
Prompts use the format: `arn:aws:connect:{region}:{account-id}:instance/{instance-id}/prompt/{prompt-id}`

| Prompt Name | Prompt ID | ARN | Used By | Purpose |
|-------------|-----------|-----|---------|---------|
| Short Music Prompt | `4b363246-983d-43b0-a9f0-3164c3898abf` | `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/prompt/4b363246-983d-43b0-a9f0-3164c3898abf` | Customer Queue flows | Short music/hold prompt |
| Short Music Prompt (Alternate) | `6655b5ac-bae7-4312-87a5-0e3aa5c4d402` | `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/prompt/6655b5ac-bae7-4312-87a5-0e3aa5c4d402` | Customer Queue flows | Alternate short music prompt |

---

### Hours of Operation

| Hours Name | Hours ID | ARN | Used By | Purpose |
|-----------|----------|-----|---------|---------|
| CCU-Central Collection Unit | `4ffbeac6-f33c-4edb-9082-a05db3bc255b` | `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/operating-hours/4ffbeac6-f33c-4edb-9082-a05db3bc255b` | OCFO-CCU-MainFlow | CCU business hours |
| OFT-Unclaimed Property | `5833173c-bb16-4143-a250-48464d89120c` | `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/operating-hours/5833173c-bb16-4143-a250-48464d89120c` | OCFO-OFT-Unclaimed-Property-Flow | OFT business hours |
| Service Desk | `abb170c0-dde8-46bd-8349-1be9205752f8` | `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/operating-hours/abb170c0-dde8-46bd-8349-1be9205752f8` | OCFO_OCIO_Service Desk_Flow | Service Desk business hours |
| OFT Callback Hours | `1b824d7b-0a3a-4fca-9e5e-6ba2141ee81e` | `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/operating-hours/1b824d7b-0a3a-4fca-9e5e-6ba2141ee81e` | OFT flows | OFT callback scheduling hours |
| Service Desk Callback Hours | `19b9141f-5038-46b9-8bd2-d2633a9413f7` | `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/operating-hours/19b9141f-5038-46b9-8bd2-d2633a9413f7` | OCFO-Service Desk-Customer-Queue | Service Desk callback scheduling hours |

---

### Agent Workspace Views

Agent workspace views are used by popup flows to display customer information to agents during active calls.

#### View ARN Format
Agent workspace views use the format: `arn:aws:connect:{region}:{account-id}:instance/{instance-id}/view/{view-id}:$LATEST`

| View Name | View ID | ARN | Used By | Purpose |
|-----------|---------|-----|---------|---------|
| ReferenceNumber-AgentWorkspace | `dae2dd79-9dfe-4ce8-95c8-9d29843f6326` | `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/view/dae2dd79-9dfe-4ce8-95c8-9d29843f6326:$LATEST` | OCFO-CCU-ReferenceNumber-Popup-Flow | Displays reference number collected from customer to agent workspace |
| ClaimsID | `3e6fc294-537e-44c9-bd25-cc03922aa134` | `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/view/3e6fc294-537e-44c9-bd25-cc03922aa134:$LATEST` | OCFO-OFT-Unclaimed-Property-Letter-ID-Popup-Flow | Displays letter ID collected from customer to agent workspace |

#### Agent Workspace View Notes
- **View IDs:** Unique identifiers for each agent workspace view
- **Usage:** Views are invoked via `ShowView` action in popup flows
- **Display:** Views show contact attributes (e.g., `$.Attributes.referenceNumber`, `$.Attributes.LetterID`) to agents
- **Time Limit:** Views have a 500-second invocation time limit
- **Integration:** Views appear in agent workspace during active calls, providing context without interrupting the call flow

---

## Flow Interaction Patterns

### Popup Flow Pattern
Popup flows follow a specific pattern for displaying information to agents:
1. **Invocation:** Parent flow invokes popup flow via `TransferToFlow` action
2. **Display:** Popup flow uses `ShowView` action to display data in agent workspace
3. **Completion:** Popup flow automatically disconnects after displaying information
4. **Return:** Control returns to parent flow (popup flows don't block parent flow execution)

**Example Popup Flows:**
- `OCFO-CCU-ReferenceNumber-Popup-Flow` - Displays reference numbers
- `OCFO-OFT-Unclaimed-Property-Letter-ID-Popup-Flow` - Displays letter IDs

### Input Collection Pattern
Flows use loops and validation for collecting customer input:
1. **Prompt:** `MessageParticipant` or `GetParticipantInput` requests information
2. **Collection:** Customer provides input via voice or DTMF
3. **Validation:** `Compare` action validates input format or value
4. **Retry:** `Loop` action allows retry on invalid input (with max attempts)
5. **Success:** Valid input stored in contact attributes and flow continues

**Common Input Types:**
- Reference numbers (alphanumeric)
- Letter IDs (alphanumeric)
- Phone numbers (for SMS)
- Ticket IDs (for status checks)
- Menu selections (numeric or voice)

### Customer Queue Flow Pattern
Customer queue flows handle the waiting experience:
1. **Entry:** Customer enters queue from main contact flow via `TransferContactToQueue`
2. **Messaging:** Queue-specific messages and music on hold using prompts
3. **Callback Option:** Customer can request callback via Lex bot (Callback Bot)
4. **Queue Management:** Flow handles queue wait time, position updates, and estimated wait time
5. **Agent Connection:** Customer connects to available agent when agent accepts contact
6. **Event Hooks:** Agent whisper flow may trigger before agent connection

### Main Flow Pattern
Main contact flows follow this general pattern:
1. **Greeting:** Greeting module provides bilingual welcome
2. **Emergency Check:** Emergency/Weather module checks for alerts
3. **Broadcast:** Broadcast module plays announcements if needed
4. **Hours Check:** CheckHoursOfOperation action verifies business hours (where applicable)
5. **Menu/Selection:** Customer selects service via Lex bot or menu
6. **Routing:** Customer routed to appropriate queue or self-service option
7. **Queue:** Customer enters queue flow if agent routing required

---

## Contact Event Hooks Configuration

Contact event hooks allow flows to be automatically triggered at specific points in the contact lifecycle. These are configured using the `UpdateContactEventHooks` action in flows.

### Common Event Hook Patterns

#### Agent Whisper Flow Hook
- **Trigger:** Before agent connection
- **Purpose:** Provide context and information to agents
- **Configuration:** Set in main flows using `UpdateContactEventHooks` with whisper flow ARN
- **Example:** `OCFO-Agent-Whisper-Flow` provides queue-specific context to agents

#### Post-Call Survey Hook
- **Trigger:** After call completion
- **Purpose:** Collect customer feedback
- **Configuration:** Set in flows using `UpdateContactEventHooks` with survey flow ARN
- **Example:** `OCFO-Survey-Flow` collects satisfaction ratings after call ends

### Event Hook Flow
```
Main Flow
├── UpdateContactEventHooks (configure whisper/survey)
├── TransferContactToQueue
└── [Agent connects]
    ├── Whisper Flow triggers (if configured)
    └── [Call ends]
        └── Survey Flow triggers (if configured)
```

---

## Flow Dependencies

### CCU Flow Dependencies
```
OCFO-CCU-MainFlow
├── GreetingModule
├── EmergencyWeatherModule
├── BroadcastModule
├── GetReferenceNumberModule
├── Lex: Main Menu (EN/ES), FAQ (EN/ES), Language Selection
├── Lambda: FAQ Content Retrieval, Intent Classification
├── Wisdom: FAQ Assistant
└── Routes to: OCFO-CCU-Customer-Queue
    └── Lex: Callback Bot
    └── Queues: CarBootQueue, DMVQueue, OtherQueue
```

### OFT Flow Dependencies
```
OCFO-OFT-Unclaimed-Property-Flow
├── GreetingModule
├── EmergencyWeatherModule
├── BroadcastModule (OFT)
├── SMSModule
├── GetLetterId_Module
├── Lex: OFT Menu Bot, Get Letter ID Bot
└── Routes to: OCFO-OFT-Unclaimed-Property-Customer-Queue
    └── Lex: Callback Bot
    └── Queues: SearchQueue, ClaimsPropertyQueue, HolderReportQueue, AuditLetterQueue, OtherLettersQueue
```

### DIFS Flow Dependencies
```
OCFO-DIFS-Flow
├── GreetingModule
├── EmergencyWeatherModule
├── BroadcastModule
├── Lex: DIFS Menu Bot, Intent Classification Bot
├── Lambda: Intent Classification
├── Wisdom: FAQ Assistant
└── Routes to: OCFO-DIFS-Customer-Queue
    └── Lex: Callback Bot
    └── Queue: DIFSGeneralQueue
```

### Service Desk Flow Dependencies
```
OCFO_OCIO_Service Desk_Flow
├── GreetingModule
├── EmergencyWeatherModule
├── BroadcastModule
├── SMSModule
├── Lex: Main Menu Bot, VIP Self-Service Bot, Other Help Bot
├── Lambda: VIP Check, Intent Classification
├── Wisdom: FAQ Assistant
└── Routes to: OCFO-Service Desk-Customer-Queue
    └── Lex: Callback Bot
    └── Queues: ApplicationRequest, EquipmentRequest, OtherRequests, VIPQueue, VPNQuery
```

---

## Notes

- **ARN Replacement:** All ARNs in the flow JSON files are replaced with SSM parameter references during CDK deployment
- **Lex Bots:** Lex bots are created and managed via the `ExternalRefsStack` CDK stack
- **Lambda Functions:** Lambda functions must be deployed separately and their ARNs provided via SSM parameters
- **Flow Modules:** Flow modules are reusable components that can be shared across multiple flows. They are stored in the `modules/` subdirectory
- **Customer Queue Flows:** Customer Queue flows handle the in-queue experience including callback scheduling, music on hold, and queue-specific messaging
- **Wisdom Integration:** Wisdom (Amazon Q in Connect) is used for FAQ assistance in multiple flows via the `CreateWisdomSession` action
- **Popup Flows:** Popup flows are invoked from parent flows to display information to agents in their workspace. They use the `ShowView` action to present collected data (e.g., reference numbers, letter IDs) to agents during active calls
- **Agent Workspace Views:** Popup flows integrate with Connect agent workspace views to display customer information, improving agent context and call handling efficiency
- **Contact Event Hooks:** Flows can be triggered via contact event hooks configured using `UpdateContactEventHooks` action. Common hooks include:
  - **Agent whisper flows:** Triggered before agent connection to provide context
  - **Post-call surveys:** Triggered after call completion to collect feedback
  - **Post-contact flows:** Triggered after contact ends for cleanup or follow-up
- **Flow Invocation:** Popup flows are invoked using the `TransferToFlow` action from parent flows and automatically disconnect after displaying information to agents
- **Dynamic Queue Routing:** Flows use `UpdateContactTargetQueue` to dynamically change the target queue based on customer selections or business logic before transferring to queue
- **Error Handling:** Flows implement error handling using error transitions on actions (e.g., Lambda invocation errors, Lex bot errors, timeout errors). Common error types include `NoMatchingError`, `TimeLimitExceeded`, and service-specific errors
- **Input Validation:** Flows use `Compare` actions with `Loop` actions to validate customer input and provide retry mechanisms with maximum attempt limits
- **Contact Attributes:** Flows use contact attributes (e.g., `referenceNumber`, `LetterID`, `CustomerSMSNumber`, `LOB`) to pass data between flows, modules, and external systems. Attributes are set using `UpdateContactAttributes` and accessed using `$.Attributes.{attributeName}` syntax

---

## Deployment

Flows are deployed via the `ContactFlowsStack` CDK stack, which:
1. Reads flow JSON templates from this directory
2. Replaces hardcoded ARNs with SSM parameter references
3. Normalizes action identifiers and transitions
4. Creates ContactFlow resources in AWS Connect
5. Publishes flow ARNs to SSM parameters for reference by other flows

### Flow Types

- **CONTACT_FLOW:** Main contact flows that handle incoming calls and route customers
- **CUSTOMER_QUEUE:** Flows that handle the customer experience while waiting in queues
- **FLOW_MODULE:** Reusable flow components that can be invoked from other flows

### Deployment Prerequisites

Before deploying flows, ensure the following resources are available:
- AWS Connect instance configured
- Lex bots deployed and aliases created
- Lambda functions deployed with appropriate permissions
- Wisdom assistant configured (for FAQ flows)
- Queues created in Connect instance
- SSM parameters configured for resource ARNs

For deployment details, see the main repository README and CDK stack documentation.

---

## Troubleshooting and Best Practices

### Common Issues

#### Flow Module Not Found
- **Issue:** `InvokeFlowModule` fails with "Module not found"
- **Solution:** Ensure module ARN is correctly referenced via SSM parameter and module is published in Connect

#### Lex Bot Timeout
- **Issue:** Customer input not recognized by Lex bot
- **Solution:** Check bot alias ARN, ensure bot is published, verify intent slots are configured correctly

#### Lambda Function Errors
- **Issue:** Lambda invocation fails or returns error
- **Solution:** Verify Lambda ARN in SSM parameters, check Lambda execution role permissions, review CloudWatch logs

#### Contact Attributes Not Persisting
- **Issue:** Attributes set in one flow not available in another
- **Solution:** Use `UpdateContactAttributes` before transferring to another flow, verify attribute names match exactly

#### Queue Transfer Failures
- **Issue:** Customer not routing to expected queue
- **Solution:** Verify queue ARN, check `UpdateContactTargetQueue` usage, ensure queue exists and is active

### Best Practices

1. **Error Handling:** Always include error transitions on Lambda, Lex, and external service calls
2. **Logging:** Enable flow logging (`UpdateFlowLoggingBehavior`) for debugging, disable in production if needed
3. **Attribute Naming:** Use consistent naming conventions (camelCase) for contact attributes
4. **Module Reusability:** Create modules for common patterns (greeting, validation, etc.)
5. **Testing:** Test flows in Connect UI before deploying via CDK
6. **ARN Management:** Use SSM parameters for all ARNs, never hardcode in flow JSON files
7. **Language Support:** Set `UpdateContactTextToSpeechVoice` early in flow for consistent language experience
8. **Input Validation:** Use `Loop` with maximum attempts to prevent infinite loops on invalid input
9. **Queue Routing:** Use `UpdateContactTargetQueue` for dynamic routing based on business logic
10. **Event Hooks:** Configure event hooks (whisper, survey) early in flow lifecycle

### Flow Debugging Tips

- **Enable Logging:** Set `UpdateFlowLoggingBehavior` to "Enabled" at flow start
- **Check CloudWatch:** Review Connect contact flow logs in CloudWatch
- **Test in UI:** Use Connect flow designer to test individual actions
- **Attribute Inspection:** Use `MessageParticipant` to announce attribute values during testing
- **Step-by-Step:** Test flows incrementally, adding one feature at a time

---

## Contact Attributes Reference

Contact attributes are used throughout flows to store and pass data. Common attributes include:

### Customer Information Attributes
- `referenceNumber` - Customer reference number (CCU flows) - Set by Get Reference Bot slots
- `LetterID` - Unclaimed property letter ID (OFT flows) - Set by Get Letter ID Bot slots
- `CustomerSMSNumber` - Phone number for SMS delivery - Set from customer endpoint or manual entry
- `LOB` - Line of Business identifier for routing

### Flow State Attributes
- `language` - Customer language preference (English/Spanish) - Set by Language Selection Bot
- `intent` - Classified customer intent from Lex bots - Set by Intent Classification Lambda or bot intents
- `ticketId` - Zendesk ticket ID for status checks - Set by customer input
- `queueName` - Target queue name for routing - Set dynamically before queue transfer

### Lex Bot Related Attributes
- `GetReferenceBotEnglish` - ARN for English Get Reference Bot alias
- `GetReferenceBotSpanish` - ARN for Spanish Get Reference Bot alias
- `ocfo-faq-lambda` - ARN for FAQ content retrieval Lambda function
- `Lex.IntentName` - Current Lex bot intent (e.g., CarBootIntent, DMVIntent)
- `Lex.Slots.{slotName}` - Lex bot slot values (e.g., `$.Lex.Slots.referenceNumber`)
- `Lex.ConfidenceScore` - Bot confidence score for intent recognition

### Usage Pattern
```json
// Setting attributes from Lex bot slots
"UpdateContactAttributes": {
  "Attributes": {
    "referenceNumber": "$.Lex.Slots.referenceNumber",
    "intent": "$.Lex.IntentName"
  }
}

// Accessing attributes
"$.Attributes.referenceNumber"
"$.Lex.Slots.referenceNumber"  // Direct Lex slot access
"$.Lex.IntentName"  // Current bot intent
```

---

## File Naming Conventions

### Contact Flow Files
- **Main Flows:** `OCFO-{Department}-{Service}-Flow.json` (e.g., `OCFO-CCU-MainFlow.json`)
- **Popup Flows:** `OCFO-{Department}-{Purpose}-Popup-Flow.json` (e.g., `OCFO-CCU-ReferenceNumber-Popup-Flow.json`)
- **Customer Queue Flows:** `OCFO-{Department}-Customer-Queue.json` (e.g., `OCFO-CCU-Customer-Queue.json`)
- **Utility Flows:** `OCFO-{Purpose}-Flow.json` (e.g., `OCFO-Survey-Flow.json`, `OCFO-Agent-Whisper-Flow.json`)

### Module Files
- **Modules:** `{Purpose}Module.json` or `{Department}-{Purpose}-Module.json` (e.g., `GreetingModule.json`, `OFT-CCU-ReferenceNumberModule.json`)

### Naming Patterns
- Department abbreviations: CCU (Central Collection Unit), OFT (Office of Financial Transactions), DIFS (Department of Insurance and Financial Services), OCIO (Office of the Chief Information Officer)
- Service Desk flows use underscore naming: `OCFO_OCIO_Service Desk_Flow.json`
- Modules are stored in the `modules/` subdirectory

---

## Comprehensive Summary: All Flows, Queues, and Modules

This section provides a complete overview of all flows, queues, and modules in the OCFO Connect instance. Use this as a quick reference for understanding the complete system architecture.

### Complete Flow Inventory

This section lists all contact flows and customer queue flows in the system with comprehensive details.

#### Contact Flows (10 total)

**Main Contact Flows (4):**
These are the primary entry points for customer calls, assigned to phone numbers in the Connect instance.

| # | Flow Name | Type | Department | Purpose | Key Features | Routes To | Dependencies |
|---|-----------|------|------------|---------|--------------|-----------|--------------|
| 1 | OCFO-CCU-MainFlow | CONTACT_FLOW | CCU | Main entry point for CCU calls | Bilingual support (EN/ES), language selection, 6-option menu navigation, FAQ self-service via Wisdom, reference number collection, external transfer capability, hours of operation check | CarBootQueue, DMVQueue, OtherQueue, External number (+14752806265) | GreetingModule, EmergencyWeatherModule, BroadcastModule, GetReferenceNumberModule, 5 Lex bots (Main Menu EN/ES, FAQ EN/ES, Language Selection, Get Reference EN/ES), 2 Lambda functions (FAQ content retrieval, Intent classification), Wisdom Assistant, CCU Hours of Operation, Popup flow for reference numbers |
| 2 | OCFO-OFT-Unclaimed-Property-Flow | CONTACT_FLOW | OFT | Main entry point for OFT Unclaimed Property calls | Multi-level menu navigation (main menu + sub-menus), letter ID collection, SMS notification option, queue-specific routing, hours of operation check | SearchQueue, ClaimsPropertyQueue, HolderReportQueue, AuditLetterQueue, OtherLettersQueue | GreetingModule, EmergencyWeatherModule, BroadcastModule-OFT, SMSModule, GetLetterId_Module, 2 Lex bots (OFT Menu Bot, Get Letter ID Bot), OFT Hours of Operation, Popup flow for letter IDs |
| 3 | OCFO-DIFS-Flow | CONTACT_FLOW | DIFS | Main entry point for DIFS customer inquiries | FAQ assistance via Wisdom, intent classification via Lambda, menu interactions, callback scheduling capability | DIFSGeneralQueue | GreetingModule, EmergencyWeatherModule, BroadcastModule, 2 Lex bots (DIFS Menu Bot, DIFS Intent Classification), Intent Classification Lambda, Wisdom Assistant |
| 4 | OCFO_OCIO_Service Desk_Flow | CONTACT_FLOW | Service Desk | Main entry point for IT support requests | VIP customer detection, intent classification, multi-queue routing (Application, Equipment, VPN, Other, VIP), self-service FAQ, status check flow integration, SMS notification, Zendesk ticket creation integration, hours of operation check | OCFO_SD_ApplicationRequest, OCFO_SD_EquipmentRequest, OCFO_SD_VPNQuery, OCFO_SD_OtherRequests, OCFO_SD_VIPQueue, Service Desk Default Queue | GreetingModule, EmergencyWeatherModule, BroadcastModule, SMSModule, ZendeskTicketCreationModule, 4 Lex bots (Main Menu, VIP Self-Service, Other Help, Get Ticket Details), 2 Lambda functions (VIP check, Intent classification), Wisdom Assistant, Service Desk Hours of Operation, Status Check flow, Zendesk Ticket Creation flow |

**Popup Flows (2):**
These flows display collected customer information to agents in their workspace during active calls.

| # | Flow Name | Type | Department | Purpose | Key Features | Triggered By | Agent Workspace View |
|---|-----------|------|------------|---------|--------------|--------------|---------------------|
| 5 | OCFO-CCU-ReferenceNumber-Popup-Flow | CONTACT_FLOW | CCU | Popup for displaying reference numbers to agents | Shows reference number collected from customer, agent workspace integration via ShowView action, automatic disconnect after display | DefaultAgentUI event hook configured in CCU Main Flow | ReferenceNumber-AgentWorkspace (`dae2dd79-9dfe-4ce8-95c8-9d29843f6326`) |
| 6 | OCFO-OFT-Unclaimed-Property-Letter-ID-Popup-Flow | CONTACT_FLOW | OFT | Popup for displaying letter IDs to agents | Shows letter ID collected from customer, agent workspace integration via ShowView action, automatic disconnect after display | DefaultAgentUI event hook configured in OFT Main Flow | ClaimsID (`3e6fc294-537e-44c9-bd25-cc03922aa134`) |

**Utility Flows (4):**
These flows support main flows or are triggered by contact event hooks.

| # | Flow Name | Type | Department | Purpose | Key Features | Triggered By | Dependencies |
|---|-----------|------|------------|---------|--------------|--------------|--------------|
| 7 | OCFO-Survey-Flow | CONTACT_FLOW | All | Post-call survey for customer feedback | Customer satisfaction rating collection, voice input for survey responses, survey data collection and storage, opt-in/opt-out option | CustomerRemaining event hook (after call completion) | Contact attributes for survey data storage |
| 8 | OCFO-Agent-Whisper-Flow | CONTACT_FLOW | All | Agent whisper/briefing before call connection | Pre-connection agent briefing with queue-specific messages, dynamic whisper messages based on target queue (CCU, OFT, DIFS, Service Desk queues), customer information and call context display | AgentWhisper event hook (before agent connection) | Contact attributes: Target queue information, customer data, queue-specific whisper messages |
| 9 | OCFO_OCIO_SD_SelfService_StatusCheck | CONTACT_FLOW | Service Desk | Self-service ticket status check | Ticket ID collection via voice or DTMF input, Zendesk API integration for status lookup via Lambda, ticket status announcement to customer, queue routing for agent assistance if needed, error handling for invalid ticket IDs, retry logic | TransferToFlow action from Service Desk Main Flow | Zendesk Ticket Status Check Lambda, OCFO_SD_StatusCheck queue, Contact attribute: ticketId |
| 10 | OCIO-SD-Zendesk-Ticket-Creation-Flow | CONTACT_FLOW | Service Desk | Zendesk ticket creation via voice interaction | Ticket details collection via Get Ticket Details Bot (issueDescription, firstName, lastName, priority, email), Zendesk API integration via Lambda function, ticket confirmation to customer, error handling for ticket creation failures, call recording and logging configuration | Can be invoked from Service Desk Main Flow or used standalone | Get Ticket Details Bot, Zendesk Ticket Creation Lambda, Contact attributes for ticket details |

#### Customer Queue Flows (4 total)

Customer queue flows handle the customer experience while waiting in queues, including callback scheduling, music on hold, and queue-specific messaging.

| # | Flow Name | Type | Department | Handles Queues | Key Features | Callback Queue | Dependencies |
|---|-----------|------|------------|----------------|--------------|----------------|--------------|
| 1 | OCFO-CCU-Customer-Queue | CUSTOMER_QUEUE | CCU | CarBootQueue (`85ce88c4-8ef7-4696-acd7-e2cef7fa08a3`), DMVQueue (`73487929-0309-4903-8948-9d994849d62b`), OtherQueue (`7b993cac-2ac1-47ed-a200-df268b515d7c`) | Queue-specific welcome messages based on target queue, callback scheduling via Callback Bot, music on hold using Short Music Prompt, queue position updates and estimated wait time, callback confirmation and scheduling, error handling for callback failures | OFT_CCU_CallbackQueue (`25b67abc-5bac-4736-92e9-9457eecef662`) | Callback Bot (`T2IBMPC1MG/B5BLWZELJS`), Short Music Prompt (`4b363246-983d-43b0-a9f0-3164c3898abf`), Contact attributes: Queue name, callback preferences |
| 2 | OCFO-OFT-Unclaimed-Property-Customer-Queue | CUSTOMER_QUEUE | OFT | SearchQueue (`ab35bee3-2e50-4120-ae1b-1b9d2c2e0eff`), ClaimsPropertyQueue (`a2b18e0b-aa93-4f4f-84cd-584669928683`), HolderReportQueue (`c5cee1ed-9692-476e-8a3d-5053978c3822`), AuditLetterQueue (`f115e198-eb8e-425e-9e25-e0f023679326`), OtherLettersQueue (`9c0d2d86-f986-44e4-976b-b7fd0553f66a`) | Queue-specific welcome messages based on target queue (Search, Claims, Holder Reports, Audit Letters, Other Letters), callback scheduling via Callback Bot, music on hold, queue position and wait time updates, callback confirmation | OFT_UnclaimedProperty_CallbackQueue (`58ec3f5c-3296-42e9-9995-56d56429a301`) - Shared with Service Desk | Callback Bot (`T2IBMPC1MG/B5BLWZELJS`), Short Music Prompt, OFT Callback Hours (`1b824d7b-0a3a-4fca-9e5e-6ba2141ee81e`) for callback scheduling |
| 3 | OCFO-DIFS-Customer-Queue | CUSTOMER_QUEUE | DIFS | DIFSGeneralQueue (`2835ed56-9737-4b1d-bd73-4474d2f4fef5`) | Queue-specific welcome messages for DIFS General Queue, callback scheduling via Callback Bot, music on hold, queue position updates, callback confirmation | DIFS_CallbackQueue (`6907384a-570f-4e80-a578-60245196d5c3`) | Callback Bot (`T2IBMPC1MG/B5BLWZELJS`), Short Music Prompt |
| 4 | OCFO-Service Desk-Customer-Queue | CUSTOMER_QUEUE | Service Desk | OCFO_SD_ApplicationRequest (`f87f6aba-7775-409e-ac3c-3941d8cd458c`), OCFO_SD_EquipmentRequest (`2c8bb91b-3345-4586-b3a9-7051eb44d24d`), OCFO_SD_VPNQuery (`0b04380b-1e3b-4861-b509-6b1b4bc2997f`), OCFO_SD_OtherRequests (`81a3fd0b-a932-4ea9-909e-e5105052e115`), OCFO_SD_VIPQueue (`fcef8b6a-2b56-440a-af39-e6e24aec0bee`), OCFO_SD_StatusCheck (`9336cd06-e052-4dbc-a205-f7ca3f49a0e9`) | Queue-specific welcome messages based on request type (Application, Equipment, VPN, Other, VIP, Status Check), callback scheduling via Callback Bot, music on hold, queue position and wait time updates, VIP queue prioritization messaging, callback confirmation | OFT_UnclaimedProperty_CallbackQueue (`58ec3f5c-3296-42e9-9995-56d56429a301`) - Shared with OFT | Callback Bot (`T2IBMPC1MG/B5BLWZELJS`), Short Music Prompt, Service Desk Callback Hours (`19b9141f-5038-46b9-8bd2-d2633a9413f7`) for callback scheduling |

### Complete Queue Inventory (15 total)

All queues are used for routing customers to specialized agent teams. Each queue is associated with a customer queue flow that handles the waiting experience, including callback scheduling, music on hold, and queue-specific messaging.

**Note:** Queue IDs are unique identifiers used in ARNs. All queues follow the ARN format: `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/{queue-id}`

#### By Department

**CCU Queues (4):**
1. **CarBootQueue** (`85ce88c4-8ef7-4696-acd7-e2cef7fa08a3`) - Routes car boot-related inquiries. Triggered by CarBootIntent from CCU Main Menu Bot. Uses OCFO-CCU-Customer-Queue flow.
2. **DMVQueue** (`73487929-0309-4903-8948-9d994849d62b`) - Routes DMV-related inquiries. Triggered by DMVIntent from CCU Main Menu Bot. Uses OCFO-CCU-Customer-Queue flow.
3. **OtherQueue** (`7b993cac-2ac1-47ed-a200-df268b515d7c`) - Routes other CCU inquiries. Triggered by AllOtherIntents (EN) / OtherIntent (ES) from CCU Main Menu Bot. Uses OCFO-CCU-Customer-Queue flow.
4. **OFT_CCU_CallbackQueue** (`25b67abc-5bac-4736-92e9-9457eecef662`) - Handles scheduled callbacks for CCU. Used by OCFO-CCU-Customer-Queue flow when customers request callbacks.

**OFT Queues (6):**
1. **SearchQueue** (`ab35bee3-2e50-4120-ae1b-1b9d2c2e0eff`) - Routes search-related inquiries for unclaimed property. Triggered by option1 from OFT Menu Bot or default/other selection. Uses OCFO-OFT-Unclaimed-Property-Customer-Queue flow.
2. **ClaimsPropertyQueue** (`a2b18e0b-aa93-4f4f-84cd-584669928683`) - Routes property claims inquiries. Triggered by option2 from OFT Menu Bot or option4 → option1 (Claims letters). Uses OCFO-OFT-Unclaimed-Property-Customer-Queue flow.
3. **HolderReportQueue** (`c5cee1ed-9692-476e-8a3d-5053978c3822`) - Routes holder report inquiries. Triggered by option3 from OFT Menu Bot or option4 → option2 (Holder report letters). Uses OCFO-OFT-Unclaimed-Property-Customer-Queue flow.
4. **AuditLetterQueue** (`f115e198-eb8e-425e-9e25-e0f023679326`) - Routes audit letter inquiries. Triggered by option4 → option3 (Audit letters) from OFT Menu Bot. Uses OCFO-OFT-Unclaimed-Property-Customer-Queue flow.
5. **OtherLettersQueue** (`9c0d2d86-f986-44e4-976b-b7fd0553f66a`) - Routes other letter inquiries. Triggered by option4 → option5 (Other letters) from OFT Menu Bot. Uses OCFO-OFT-Unclaimed-Property-Customer-Queue flow.
6. **OFT_UnclaimedProperty_CallbackQueue** (`58ec3f5c-3296-42e9-9995-56d56429a301`) - Handles scheduled callbacks for OFT and Service Desk (shared). Used by OCFO-OFT-Unclaimed-Property-Customer-Queue and OCFO-Service Desk-Customer-Queue flows when customers request callbacks.

**DIFS Queues (2):**
1. **DIFSGeneralQueue** (`2835ed56-9737-4b1d-bd73-4474d2f4fef5`) - Routes general DIFS inquiries. Triggered by intent classification via Lambda or DIFS Menu Bot. Uses OCFO-DIFS-Customer-Queue flow.
2. **DIFS_CallbackQueue** (`6907384a-570f-4e80-a578-60245196d5c3`) - Handles scheduled callbacks for DIFS. Used by OCFO-DIFS-Customer-Queue flow when customers request callbacks.

**Service Desk Queues (7):**
1. **OCFO_SD_ApplicationRequest** (`f87f6aba-7775-409e-ac3c-3941d8cd458c`) - Routes application request inquiries. Triggered by Application Request intent from Service Desk Main Menu Bot or Intent Classification. Uses OCFO-Service Desk-Customer-Queue flow.
2. **OCFO_SD_EquipmentRequest** (`2c8bb91b-3345-4586-b3a9-7051eb44d24d`) - Routes equipment request inquiries. Triggered by Equipment Request intent from Service Desk Main Menu Bot or Intent Classification. Uses OCFO-Service Desk-Customer-Queue flow.
3. **OCFO_SD_OtherRequests** (`81a3fd0b-a932-4ea9-909e-e5105052e115`) - Routes other request inquiries. Triggered by Other Requests intent from Service Desk Main Menu Bot, Other Help Bot, or Intent Classification. Uses OCFO-Service Desk-Customer-Queue flow.
4. **OCFO_SD_VIPQueue** (`fcef8b6a-2b56-440a-af39-e6e24aec0bee`) - Routes VIP customer inquiries. Triggered by VIP customer detected via Lambda VIP check. Uses OCFO-Service Desk-Customer-Queue flow with VIP prioritization messaging.
5. **OCFO_SD_VPNQuery** (`0b04380b-1e3b-4861-b509-6b1b4bc2997f`) - Routes VPN query inquiries. Triggered by VPN Query intent from Service Desk Main Menu Bot or Intent Classification. Uses OCFO-Service Desk-Customer-Queue flow.
6. **OCFO_SD_StatusCheck** (`9336cd06-e052-4dbc-a205-f7ca3f49a0e9`) - Routes status check inquiries. Triggered by Status Check flow when agent assistance needed after self-service. Uses OCFO-Service Desk-Customer-Queue flow.
7. **Service Desk Default Queue** (`bc271416-8a09-478f-8b07-11b729cacb50`) - Default queue for Service Desk. Used as fallback/default routing when no specific queue matches. Uses OCFO-Service Desk-Customer-Queue flow.

**Other Queues (1):**
1. **User Authentication Queue** (`1f3b66e0-dcb3-4240-81b8-21a3d67cf0e3`) - Routes authenticated users. Used by UserAuthentication module for routing authenticated users to appropriate queues.

### Complete Module Inventory (9 total)

Flow modules are reusable components that can be invoked from multiple flows using the `InvokeFlowModule` action. They help maintain consistency and reduce code duplication across flows.

#### Core Modules (3) - Used by Multiple Flows

These modules are used across multiple department flows and provide common functionality.

| # | Module Name | Module ID | Used By | Purpose | Key Features | Key Dependencies |
|---|-------------|-----------|---------|---------|--------------|------------------|
| 1 | GreetingModule | `[To be populated]` | All main flows (CCU, OFT, DIFS, Service Desk) | Bilingual greeting prompts with dynamic language detection | Language detection and selection (English/Spanish), dynamic prompt retrieval via Lambda function, bilingual support with language-specific prompts, TTS voice configuration based on language, contact data storage for language preference | Lambda: `ocfo-prompts-lambda` (for prompt content retrieval), Contact attributes: Language preference stored in contact data |
| 2 | EmergencyWeatherModule | `7dab7330-21c1-4e20-994f-bb48bbdd3316` | All main flows (CCU, OFT, DIFS, Service Desk) | Emergency and weather-related announcements | Emergency alert detection and playback, weather notification messages, priority messaging (emergency alerts override other messages), conditional logic for alert activation, continues flow even if no alerts | Contact attributes: Emergency/weather alert status |
| 3 | BroadcastModule | `41a60df2-de61-4413-a2b8-cac624966270` | CCU, DIFS, Service Desk flows | General announcements and messages to callers | Configurable announcement messages, conditional message playback based on configuration, error handling for missing announcements, continues flow even if no broadcast configured | Contact attributes: Broadcast message configuration (may use dynamic attributes) |

#### Department-Specific Modules (6)

These modules provide specialized functionality for specific departments or use cases.

| # | Module Name | Module ID | Used By | Purpose | Key Features | Key Dependencies |
|---|-------------|-----------|---------|---------|--------------|------------------|
| 4 | BroadcastModule-OFT | `1ea73546-93d1-4781-a603-ccd2e660633b` | OFT Main Flow | OFT-specific broadcast module for unclaimed property announcements | OFT-specific announcement messages, unclaimed property context-aware messaging, conditional playback based on OFT configuration | Contact attributes: OFT-specific broadcast configuration |
| 5 | SMSModule | `add9614d-2b07-433c-85bf-cdd79807e288` | OFT, Service Desk flows | Collects customer phone numbers and sends SMS messages | Phone number collection from customer endpoint or manual entry, phone number validation and formatting, SMS delivery via `MessageParticipant` action, error handling for invalid numbers with retry logic, dynamic SMS number attribute management, LOB-based routing logic for different departments | Contact attributes: `CustomerSMSNumber` (stores SMS destination), `LOB` (Line of Business) for routing logic |
| 6 | GetReferenceNumberModule | `57a215e2-8083-409e-b2a1-eae4c91e9ef8` | CCU Main Flow | Collects customer reference numbers via Lex bot interaction | English and Spanish Lex bot integration (dynamic bot selection), reference number collection via Get Reference Bot, reference number validation and confirmation, intent handling (GetReferenceNumber, ConfirmNumber, Press2), error handling for bot failures, stores reference number in contact attributes | Lex bots: Get Reference Bot English (`EQE9XDVGCZ/QODLFKPGS1`), Get Reference Bot Spanish (`EQE9XDVGCZ/DZKJKIZBQG`), Contact attributes: `GetReferenceBotEnglish`, `GetReferenceBotSpanish` (bot ARNs), `language` (for bot selection), Output: `referenceNumber` |
| 7 | GetLetterId_Module | `e8254080-f49e-4dab-83d6-0351512fbf14` | OFT Main Flow | Collects letter IDs for unclaimed property inquiries via Lex bot | Letter ID collection via Get Letter ID Bot, integration with OFT Menu Bot for confirmation, letter ID validation and confirmation flow, intent handling (GetCustomerLetterID, option1/option2 for confirmation), error handling for bot failures, stores letter ID in contact attributes | Lex bots: Get Letter ID Bot (`LGMWUQBUQ3/RIDZLO90JV`), OFT Menu Bot (`GMDZOTMTJI/W2PGSZTMBW`), Contact attributes: `GetLetterID_LexBot`, `OFT_LexBot` (bot ARNs), Output: `LetterID` |
| 8 | ZendeskTicketCreationModule | `[To be populated]` | Service Desk flows (OCFO_OCIO_Service Desk_Flow, OCIO-SD-Zendesk-Ticket-Creation-Flow) | Module for creating Zendesk tickets via voice interaction | Ticket details collection via Get Ticket Details Bot, collects multiple ticket fields (issueDescription, firstName, lastName, priority, email), Zendesk API integration via Lambda function, ticket confirmation to customer, error handling for ticket creation failures, stores ticket details in contact attributes before Lambda invocation | Lex bots: Get Ticket Details Bot (`WDO1IM5KLI/WA9G2D5XRH`), Lambda: Zendesk ticket creation (`dc-ocfo-zendesk-create-ticket-lambda`), Output attributes: `issueDescription`, `firstName`, `lastName`, `priority`, `email`, `ticketId` |
| 9 | UserAuthentication | `[To be populated]` | Various flows requiring authentication | Handles user authentication and verification | User authentication verification, authentication credentials collection, queue routing for authenticated users, error handling for authentication failures, retry logic for failed authentication attempts | Queue: User Authentication Queue (`1f3b66e0-dcb3-4240-81b8-21a3d67cf0e3`), Contact attributes: Authentication credentials |

### Flow-to-Queue-to-Module Complete Mapping

#### CCU Flow Chain
```
OCFO-CCU-MainFlow
├── Modules: GreetingModule → EmergencyWeatherModule → BroadcastModule → GetReferenceNumberModule
├── Lex Bots: Language Selection → Main Menu (EN/ES) → FAQ (EN/ES) → Get Reference Bot
├── Lambda: FAQ Content Retrieval, Intent Classification
├── Wisdom: FAQ Assistant
└── Routes to Queues:
    ├── CarBootQueue → OCFO-CCU-Customer-Queue
    ├── DMVQueue → OCFO-CCU-Customer-Queue
    └── OtherQueue → OCFO-CCU-Customer-Queue
        └── Callback Queue: OFT_CCU_CallbackQueue
```

#### OFT Flow Chain
```
OCFO-OFT-Unclaimed-Property-Flow
├── Modules: GreetingModule → EmergencyWeatherModule → BroadcastModule-OFT → SMSModule → GetLetterId_Module
├── Lex Bots: OFT Menu Bot → Get Letter ID Bot
└── Routes to Queues:
    ├── SearchQueue → OCFO-OFT-Unclaimed-Property-Customer-Queue
    ├── ClaimsPropertyQueue → OCFO-OFT-Unclaimed-Property-Customer-Queue
    ├── HolderReportQueue → OCFO-OFT-Unclaimed-Property-Customer-Queue
    ├── AuditLetterQueue → OCFO-OFT-Unclaimed-Property-Customer-Queue
    └── OtherLettersQueue → OCFO-OFT-Unclaimed-Property-Customer-Queue
        └── Callback Queue: OFT_UnclaimedProperty_CallbackQueue
```

#### DIFS Flow Chain
```
OCFO-DIFS-Flow
├── Modules: GreetingModule → EmergencyWeatherModule → BroadcastModule
├── Lex Bots: DIFS Menu Bot → DIFS Intent Classification Bot
├── Lambda: Intent Classification
├── Wisdom: FAQ Assistant
└── Routes to Queues:
    └── DIFSGeneralQueue → OCFO-DIFS-Customer-Queue
        └── Callback Queue: DIFS_CallbackQueue
```

#### Service Desk Flow Chain
```
OCFO_OCIO_Service Desk_Flow
├── Modules: GreetingModule → EmergencyWeatherModule → BroadcastModule → SMSModule → ZendeskTicketCreationModule
├── Lex Bots: Main Menu Bot → VIP Self-Service Bot → Other Help Bot → Get Ticket Details Bot
├── Lambda: VIP Check, Intent Classification, Zendesk Ticket Creation
├── Wisdom: FAQ Assistant
└── Routes to Queues:
    ├── OCFO_SD_ApplicationRequest → OCFO-Service Desk-Customer-Queue
    ├── OCFO_SD_EquipmentRequest → OCFO-Service Desk-Customer-Queue
    ├── OCFO_SD_VPNQuery → OCFO-Service Desk-Customer-Queue
    ├── OCFO_SD_OtherRequests → OCFO-Service Desk-Customer-Queue
    ├── OCFO_SD_VIPQueue → OCFO-Service Desk-Customer-Queue
    └── Service Desk Default Queue → OCFO-Service Desk-Customer-Queue
        └── Callback Queue: OFT_UnclaimedProperty_CallbackQueue (shared)
```

### Resource Count Summary

This summary provides a quick overview of all resources in the OCFO Connect instance.

- **Total Contact Flows:** 10
  - Main Flows: 4 (CCU, OFT, DIFS, Service Desk)
  - Popup Flows: 2 (Reference Number, Letter ID)
  - Utility Flows: 4 (Survey, Agent Whisper, Status Check, Ticket Creation)
- **Total Customer Queue Flows:** 4 (one per department: CCU, OFT, DIFS, Service Desk)
- **Total Queues:** 15
  - CCU: 4 queues (3 service queues + 1 callback queue)
  - OFT: 6 queues (5 service queues + 1 callback queue, shared with Service Desk)
  - DIFS: 2 queues (1 service queue + 1 callback queue)
  - Service Desk: 7 queues (6 service queues + 1 default queue, uses shared callback queue)
  - Other: 1 queue (User Authentication)
- **Total Flow Modules:** 9
  - Core Modules: 3 (Greeting, Emergency/Weather, Broadcast)
  - Department-Specific: 6 (Broadcast-OFT, SMS, Reference Number, Letter ID, Ticket Creation, User Authentication)
- **Total Lex V2 Bot Aliases:** 16 (across 12 unique bots)
- **Total Lambda Functions:** 6 (FAQ, VIP Check, Intent Classification, Zendesk Status, Zendesk Creation, Prompts)
- **Total Wisdom Assistants:** 1 (FAQ Assistant)
- **Total Agent Workspace Views:** 2 (Reference Number, Letter ID)
- **Total Prompts:** 2 (Short Music Prompt variants)
- **Total Hours of Operation:** 5 (CCU, OFT, Service Desk, OFT Callback, Service Desk Callback)

---

## Quick Reference

### Flow Count Summary
- **Contact Flows:** 10 flows
  - **Main Flows (4):** 
    - `OCFO-CCU-MainFlow.json` - CCU main entry point
    - `OCFO-OFT-Unclaimed-Property-Flow.json` - OFT main entry point
    - `OCFO-DIFS-Flow.json` - DIFS main entry point
    - `OCFO_OCIO_Service Desk_Flow.json` - Service Desk main entry point
  - **Popup Flows (2):** 
    - `OCFO-CCU-ReferenceNumber-Popup-Flow.json` - Displays reference numbers to agents
    - `OCFO-OFT-Unclaimed-Property-Letter-ID-Popup-Flow.json` - Displays letter IDs to agents
  - **Utility Flows (4):** 
    - `OCFO-Survey-Flow.json` - Post-call survey
    - `OCFO-Agent-Whisper-Flow.json` - Agent whisper/briefing
    - `OCIO-SD-Zendesk-Ticket-Creation-Flow.json` - Zendesk ticket creation
    - `OCFO_OCIO_SD_SelfService_StatusCheck.json` - Ticket status check
- **Customer Queue Flows:** 4 flows
  - `OCFO-CCU-Customer-Queue.json` - Handles CCU queues (CarBoot, DMV, Other)
  - `OCFO-OFT-Unclaimed-Property-Customer-Queue.json` - Handles OFT queues (Search, Claims, Holder Reports, Audit Letters, Other Letters)
  - `OCFO-DIFS-Customer-Queue.json` - Handles DIFS General Queue
  - `OCFO-Service Desk-Customer-Queue.json` - Handles Service Desk queues (Application, Equipment, VPN, Other, VIP, Status Check)
- **Flow Modules:** 9 modules
  - **Core Modules (3):** 
    - `GreetingModule.json` - Bilingual greeting (used by all main flows)
    - `Emergency-Weather Module.json` - Emergency/weather alerts (used by all main flows)
    - `BroadcastModule.json` - General announcements (used by CCU, DIFS, Service Desk)
  - **Department-Specific Modules (6):**
    - `BroadcastModule-OFT-Unclaimed-Property.json` - OFT-specific announcements
    - `SMS-Module.json` - SMS notifications (used by OFT, Service Desk)
    - `OFT-CCU-ReferenceNumberModule.json` - Reference number collection (CCU)
    - `OFT-Unclaimed-Property-GetLetterID-Module.json` - Letter ID collection (OFT)
    - `OCIO-SD-Zendesk-Ticket-Creation-Module.json` - Zendesk ticket creation (Service Desk)
    - `UserAuthentication.json` - User authentication (various flows)

### Queue Count Summary
- **Total Queues:** 15 queues
  - **CCU Queues (4):** CarBootQueue, DMVQueue, OtherQueue, OFT_CCU_CallbackQueue
  - **OFT Queues (6):** SearchQueue, ClaimsPropertyQueue, HolderReportQueue, AuditLetterQueue, OtherLettersQueue, OFT_UnclaimedProperty_CallbackQueue
  - **DIFS Queues (2):** DIFSGeneralQueue, DIFS_CallbackQueue
  - **Service Desk Queues (7):** OCFO_SD_ApplicationRequest, OCFO_SD_EquipmentRequest, OCFO_SD_OtherRequests, OCFO_SD_VIPQueue, OCFO_SD_VPNQuery, OCFO_SD_StatusCheck, Service Desk Default Queue
  - **Other Queues (1):** User Authentication Queue

### Key Integrations
- **Lex V2 Bots:** 16 bot aliases across 12 unique bots for natural language understanding
  - 5 CCU bots (Main Menu EN/ES, FAQ EN/ES, Language Selection)
  - 4 OFT bots (Menu, Get Letter ID, Get Reference EN/ES)
  - 5 Service Desk bots (Main Menu, VIP, Other Help, Get Ticket Details, Intent Classification)
  - 2 DIFS bots (Menu, Intent Classification)
  - 1 Shared bot (Callback)
- **Lambda Functions:** 6 functions for business logic and integrations
  - FAQ content retrieval, VIP check, Intent classification, Zendesk integration (2), Prompts
- **Wisdom Assistant:** 1 assistant (`cbff5dd7-cdbe-4dbd-809c-51c71dc1599d`) for FAQ self-service
- **Queues:** 15 queues for routing customers to specialized teams
  - **CCU (4 queues):** CarBootQueue, DMVQueue, OtherQueue, OFT_CCU_CallbackQueue
  - **OFT (6 queues):** SearchQueue, ClaimsPropertyQueue, HolderReportQueue, AuditLetterQueue, OtherLettersQueue, OFT_UnclaimedProperty_CallbackQueue (shared with Service Desk)
  - **DIFS (2 queues):** DIFSGeneralQueue, DIFS_CallbackQueue
  - **Service Desk (7 queues):** OCFO_SD_ApplicationRequest, OCFO_SD_EquipmentRequest, OCFO_SD_OtherRequests, OCFO_SD_VIPQueue, OCFO_SD_VPNQuery, OCFO_SD_StatusCheck, Service Desk Default Queue
  - **Other (1 queue):** User Authentication Queue
- **Agent Workspace Views:** 2 views for displaying customer data to agents
  - ReferenceNumber-AgentWorkspace (`dae2dd79-9dfe-4ce8-95c8-9d29843f6326`)
  - ClaimsID (`3e6fc294-537e-44c9-bd25-cc03922aa134`)
- **Hours of Operation:** 5 hours configurations for different departments and callback scheduling

### Common Flow Actions
- `InvokeFlowModule` - Invokes reusable flow modules
- `TransferToFlow` - Transfers to another flow (e.g., popup flows)
- `ConnectParticipantWithLexBot` - Connects customer to Lex bot for natural language
- `CreateWisdomSession` - Creates Wisdom session for FAQ assistance
- `InvokeLambdaFunction` - Invokes Lambda for business logic
- `TransferContactToQueue` - Routes customer to queue
- `CheckHoursOfOperation` - Checks if current time is within business hours
- `ShowView` - Displays information in agent workspace (popup flows)
- `MessageParticipant` - Plays message to customer
- `GetParticipantInput` - Collects customer input (DTMF or voice)
- `Loop` - Implements retry logic and input validation loops
- `Compare` - Conditional logic based on contact attributes or input values
- `EndFlowModuleExecution` - Returns control from module to parent flow

---

## Complete ARN Reference

### Quick ARN Lookup

#### Connect Instance
- **Instance ID:** `1db2c54e-ded6-4806-9dde-bb207f151025`
- **Instance ARN:** `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025`
- **Account:** `648867426675`
- **Region:** `us-west-2`

#### Lambda Functions (6 total)
1. `arn:aws:lambda:us-west-2:648867426675:function:dc-ocfo-faq-content-retrieval-function`
2. `arn:aws:lambda:us-west-2:648867426675:function:dc-ocfo-dev-vip-check-lambda`
3. `arn:aws:lambda:us-west-2:648867426675:function:connect-qic-dynamic-agent`
4. `arn:aws:lambda:us-west-2:648867426675:function:dc-ocfo-dev-zendesk-ticket-status-check-lambda`
5. `arn:aws:lambda:us-west-2:648867426675:function:dc-ocfo-zendesk-create-ticket-lambda`
6. `arn:aws:lambda:us-west-2:648867426675:function:ocfo-prompts-lambda`

#### Lex V2 Bot Aliases (16 total)

**CCU Bots (5 aliases):**
1. `arn:aws:lex:us-west-2:648867426675:bot-alias/00XJ0SQDIM/NTOMK17ZY1` - CCU Main Menu (English) - Bot ID: `00XJ0SQDIM`, Alias ID: `NTOMK17ZY1`
2. `arn:aws:lex:us-west-2:648867426675:bot-alias/00XJ0SQDIM/OMUBGBAB0S` - CCU Main Menu (Spanish) - Bot ID: `00XJ0SQDIM`, Alias ID: `OMUBGBAB0S`
3. `arn:aws:lex:us-west-2:648867426675:bot-alias/47RGPFICWG/QJ3ZE2YYKV` - CCU FAQ (English) - Bot ID: `47RGPFICWG`, Alias ID: `QJ3ZE2YYKV`
4. `arn:aws:lex:us-west-2:648867426675:bot-alias/47RGPFICWG/JEBWUMGF05` - CCU FAQ (Spanish) - Bot ID: `47RGPFICWG`, Alias ID: `JEBWUMGF05`
5. `arn:aws:lex:us-west-2:648867426675:bot-alias/J0UZRSYJYF/0VHJUWHX1Z` - Language Selection - Bot ID: `J0UZRSYJYF`, Alias ID: `0VHJUWHX1Z`

**OFT Bots (4 aliases):**
6. `arn:aws:lex:us-west-2:648867426675:bot-alias/GMDZOTMTJI/W2PGSZTMBW` - OFT Menu Bot - Bot ID: `GMDZOTMTJI`, Alias ID: `W2PGSZTMBW`
7. `arn:aws:lex:us-west-2:648867426675:bot-alias/LGMWUQBUQ3/RIDZLO90JV` - Get Letter ID Bot - Bot ID: `LGMWUQBUQ3`, Alias ID: `RIDZLO90JV`
8. `arn:aws:lex:us-west-2:648867426675:bot-alias/EQE9XDVGCZ/QODLFKPGS1` - Get Reference Bot (English) - Bot ID: `EQE9XDVGCZ`, Alias ID: `QODLFKPGS1`
9. `arn:aws:lex:us-west-2:648867426675:bot-alias/EQE9XDVGCZ/DZKJKIZBQG` - Get Reference Bot (Spanish) - Bot ID: `EQE9XDVGCZ`, Alias ID: `DZKJKIZBQG`

**Service Desk Bots (5 aliases):**
10. `arn:aws:lex:us-west-2:648867426675:bot-alias/WONQ6G3M35/I4TAFD7TDM` - Service Desk Main Menu - Bot ID: `WONQ6G3M35`, Alias ID: `I4TAFD7TDM`
11. `arn:aws:lex:us-west-2:648867426675:bot-alias/FVQ3ZTNMMO/YFQUZQ3VCV` - Service Desk VIP Self-Service - Bot ID: `FVQ3ZTNMMO`, Alias ID: `YFQUZQ3VCV`
12. `arn:aws:lex:us-west-2:648867426675:bot-alias/SOVM3TGXHB/OBIPUPCHM4` - Service Desk Other Help - Bot ID: `SOVM3TGXHB`, Alias ID: `OBIPUPCHM4`
13. `arn:aws:lex:us-west-2:648867426675:bot-alias/WDO1IM5KLI/WA9G2D5XRH` - Get Ticket Details Bot - Bot ID: `WDO1IM5KLI`, Alias ID: `WA9G2D5XRH`
14. Intent Classification (Lambda-based) - Uses `connect-qic-dynamic-agent` Lambda function

**DIFS Bots (2 aliases):**
15. `arn:aws:lex:us-west-2:648867426675:bot-alias/WVBWY072XC/9DI2QUQBQT` - DIFS Menu Bot - Bot ID: `WVBWY072XC`, Alias ID: `9DI2QUQBQT`
16. `arn:aws:lex:us-west-2:648867426675:bot-alias/TENC0GAVYV/UYGYQNNVXF` - DIFS Intent Classification - Bot ID: `TENC0GAVYV`, Alias ID: `UYGYQNNVXF`

**Shared Bots (1 alias):**
17. `arn:aws:lex:us-west-2:648867426675:bot-alias/T2IBMPC1MG/B5BLWZELJS` - Callback Bot - Bot ID: `T2IBMPC1MG`, Alias ID: `B5BLWZELJS`

**Note:** Intent Classification bots (QiC-ServiceDesk, QiC-DIFS) use Lambda functions (`connect-qic-dynamic-agent`) for dynamic classification and don't have direct Lex bot ARNs. The Lambda function acts as a bot proxy for intent classification.

#### Wisdom Assistant (1 total)
1. `arn:aws:wisdom:us-west-2:648867426675:assistant/cbff5dd7-cdbe-4dbd-809c-51c71dc1599d` - FAQ Assistant

#### Connect Queues (15+ total)
All queue ARNs follow format: `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/{queue-id}`

See [Queues](#queues) section for complete list with queue IDs.

#### Flow Modules (9 total)
All module ARNs follow format: `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/flow-module/{module-id}`

See [Flow Modules ARNs](#flow-modules-arns) section for complete list with module IDs.

#### Prompts (2 total)
All prompt ARNs follow format: `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/prompt/{prompt-id}`

See [Prompts](#prompts) section for complete list with prompt IDs.

#### Agent Workspace Views (2 total)
All view ARNs follow format: `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/view/{view-id}:$LATEST`

1. `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/view/dae2dd79-9dfe-4ce8-95c8-9d29843f6326:$LATEST` - ReferenceNumber-AgentWorkspace
2. `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/view/3e6fc294-537e-44c9-bd25-cc03922aa134:$LATEST` - ClaimsID

See [Agent Workspace Views](#agent-workspace-views) section for complete details.

#### Hours of Operation (5 total)
All hours ARNs follow format: `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/operating-hours/{hours-id}`

See [Hours of Operation](#hours-of-operation) section for complete list with hours IDs.

### ARN Usage Notes
- **SSM Parameters:** All ARNs are replaced with SSM parameter references during CDK deployment
- **Hardcoding:** Never hardcode ARNs directly in flow JSON files
- **Environment:** Some resources use `-dev-` suffix for development environment
- **Versioning:** Lex bot aliases and Lambda functions may have version suffixes ($LATEST, version numbers)
- **Dynamic ARNs:** Some flows use dynamic ARNs via contact attributes (e.g., `$.Attributes.ocfo-faq-lambda`, `$.Attributes.MainMenuBotEnglish`, `$.Attributes.GetReferenceBotEnglish`)
- **View Versions:** Agent workspace views use `:$LATEST` suffix for versioning
- **Bot ARN Storage:** Bot ARNs are stored in contact attributes for dynamic selection (e.g., `MainMenuBotEnglish`, `MainMenuBotSpanish`, `GetReferenceBotEnglish`, `GetReferenceBotSpanish`, `OFT_LexBot`, `GetLetterID_LexBot`)

### Dynamic ARN Attributes Reference

The following contact attributes store ARNs for dynamic bot/Lambda selection:

#### Lex Bot ARN Attributes
- `MainMenuBotEnglish` - CCU Main Menu Bot English alias ARN
- `MainMenuBotSpanish` - CCU Main Menu Bot Spanish alias ARN
- `GetReferenceBotEnglish` - Get Reference Bot English alias ARN
- `GetReferenceBotSpanish` - Get Reference Bot Spanish alias ARN
- `OFT_LexBot` - OFT Menu Bot alias ARN
- `GetLetterID_LexBot` - Get Letter ID Bot alias ARN

#### Lambda ARN Attributes
- `ocfo-faq-lambda` - FAQ content retrieval Lambda function ARN

These attributes are set early in flows and used for dynamic bot/Lambda invocation based on language or context.

### Lex Bot Configuration Details

#### Bot Invocation Patterns
1. **Direct Invocation:** `ConnectParticipantWithLexBot` action connects customer directly to bot
2. **Dynamic Bot Selection:** Some flows use dynamic bot ARNs based on language or context
3. **Intent-Based Routing:** Bot intents determine flow routing (e.g., CarBootIntent → CarBootQueue)
4. **Slot Collection:** Bots collect required slots before fulfilling intent
5. **Confirmation:** Some bots require confirmation before proceeding (e.g., letter ID confirmation)

#### Bot Error Handling
- **NoMatch:** Customer input doesn't match any intent → Error transition
- **NoInput:** Customer doesn't provide input → Error transition with retry
- **Timeout:** Bot interaction times out → Error transition
- **MaxRetries:** Maximum retry attempts configured per bot

#### Bot Session Management
- **Session Attributes:** Bots maintain session state across interactions
- **Session Timeout:** Bot sessions expire after inactivity
- **Context Preservation:** Bot context preserved when transferring between flows
- **Slot Persistence:** Collected slots persist in contact attributes

#### Bot Integration Points
- **Lambda Integration:** Some bots invoke Lambda functions for fulfillment (e.g., FAQ content retrieval)
- **Wisdom Integration:** FAQ bots integrate with Wisdom assistant for knowledge base queries
- **Contact Attributes:** Bot slots stored in contact attributes for use in flows
- **Queue Routing:** Bot intents trigger queue routing based on customer selection

#### Lex Bot ARN Reference Summary

**Total Bot Aliases:** 16 aliases across 12 unique bots

**Bot Distribution:**
- **CCU Bots:** 5 aliases
  - Main Menu Bot: 2 aliases (English: `NTOMK17ZY1`, Spanish: `OMUBGBAB0S`) - Bot ID: `00XJ0SQDIM`
  - FAQ Bot: 2 aliases (English: `QJ3ZE2YYKV`, Spanish: `JEBWUMGF05`) - Bot ID: `47RGPFICWG`
  - Language Selection: 1 alias (`0VHJUWHX1Z`) - Bot ID: `J0UZRSYJYF`
- **OFT Bots:** 4 aliases
  - Menu Bot: 1 alias (`W2PGSZTMBW`) - Bot ID: `GMDZOTMTJI`
  - Get Letter ID Bot: 1 alias (`RIDZLO90JV`) - Bot ID: `LGMWUQBUQ3`
  - Get Reference Bot: 2 aliases (English: `QODLFKPGS1`, Spanish: `DZKJKIZBQG`) - Bot ID: `EQE9XDVGCZ`
- **Service Desk Bots:** 5 aliases
  - Main Menu: 1 alias (`I4TAFD7TDM`) - Bot ID: `WONQ6G3M35`
  - VIP Self-Service: 1 alias (`YFQUZQ3VCV`) - Bot ID: `FVQ3ZTNMMO`
  - Other Help: 1 alias (`OBIPUPCHM4`) - Bot ID: `SOVM3TGXHB`
  - Get Ticket Details: 1 alias (`WA9G2D5XRH`) - Bot ID: `WDO1IM5KLI`
  - Intent Classification: Lambda-based (`connect-qic-dynamic-agent`)
- **DIFS Bots:** 2 aliases
  - Menu Bot: 1 alias (`9DI2QUQBQT`) - Bot ID: `WVBWY072XC`
  - Intent Classification: 1 alias (`UYGYQNNVXF`) - Bot ID: `TENC0GAVYV`
- **Shared Bots:** 1 alias
  - Callback Bot: 1 alias (`B5BLWZELJS`) - Bot ID: `T2IBMPC1MG`

**Language Support:**
- **Bilingual Bots:** CCU Main Menu (EN/ES), CCU FAQ (EN/ES), Get Reference Bot (EN/ES)
- **English Only:** OFT Menu Bot, Get Letter ID Bot, Service Desk bots, DIFS bots, Callback Bot, Language Selection Bot

**Bot Access Patterns:**
- **Direct ARN:** Most bots use direct alias ARN in `ConnectParticipantWithLexBot` action
- **Dynamic ARN:** Some flows use dynamic ARNs via contact attributes (e.g., `$.Attributes.GetReferenceBotEnglish`, `$.Attributes.MainMenuBotEnglish`, `$.Attributes.OFT_LexBot`)
- **Lambda-Based:** Intent Classification bots (QiC-ServiceDesk, QiC-DIFS) use Lambda functions instead of direct Lex bots

**Bot Session Configuration:**
- **DTMF Timeout:** 3000-5000ms for DTMF input timeout
- **Audio Timeout:** 3000-5000ms for audio input timeout
- **Session Attributes:** Custom session attributes configured per bot (e.g., `x-amz-lex:dtmf:end-timeout-ms`, `x-amz-lex:audio:end-timeout-ms`)

---

## Lex Bot Quick Reference Table

### Complete Bot ARN Lookup

| # | Bot Name | Bot ID | Alias ID | Full ARN | Language | Department | Primary Intents |
|---|----------|--------|----------|----------|----------|------------|----------------|
| 1 | CCU Main Menu | `00XJ0SQDIM` | `NTOMK17ZY1` | `arn:aws:lex:us-west-2:648867426675:bot-alias/00XJ0SQDIM/NTOMK17ZY1` | English | CCU | CarBootIntent, HarisAndHarisIntent, DMVIntent, AllOtherIntents, FAQ, RepeatMenu |
| 2 | CCU Main Menu | `00XJ0SQDIM` | `OMUBGBAB0S` | `arn:aws:lex:us-west-2:648867426675:bot-alias/00XJ0SQDIM/OMUBGBAB0S` | Spanish | CCU | CarBootIntent, HarisAndHarisIntent, DMVIntent, OtherIntent, FAQ, RepeatMenu |
| 3 | CCU FAQ | `47RGPFICWG` | `QJ3ZE2YYKV` | `arn:aws:lex:us-west-2:648867426675:bot-alias/47RGPFICWG/QJ3ZE2YYKV` | English | CCU | FAQ queries with Wisdom integration |
| 4 | CCU FAQ | `47RGPFICWG` | `JEBWUMGF05` | `arn:aws:lex:us-west-2:648867426675:bot-alias/47RGPFICWG/JEBWUMGF05` | Spanish | CCU | FAQ queries with Wisdom integration |
| 5 | Language Selection | `J0UZRSYJYF` | `0VHJUWHX1Z` | `arn:aws:lex:us-west-2:648867426675:bot-alias/J0UZRSYJYF/0VHJUWHX1Z` | Multi | CCU | EnglishLanguage, SpanishLanguage, OtherLanguage |
| 6 | OFT Menu Bot | `GMDZOTMTJI` | `W2PGSZTMBW` | `arn:aws:lex:us-west-2:648867426675:bot-alias/GMDZOTMTJI/W2PGSZTMBW` | English | OFT | option1, option2, option3, option4, GetCustomerLetterID, confirmation |
| 7 | Get Letter ID Bot | `LGMWUQBUQ3` | `RIDZLO90JV` | `arn:aws:lex:us-west-2:648867426675:bot-alias/LGMWUQBUQ3/RIDZLO90JV` | English | OFT | Letter ID collection (slot: LetterID) |
| 8 | Get Reference Bot | `EQE9XDVGCZ` | `QODLFKPGS1` | `arn:aws:lex:us-west-2:648867426675:bot-alias/EQE9XDVGCZ/QODLFKPGS1` | English | OFT/CCU | GetReferenceNumber, ConfirmNumber, Press2 (slot: ReferenceNumber) |
| 9 | Get Reference Bot | `EQE9XDVGCZ` | `DZKJKIZBQG` | `arn:aws:lex:us-west-2:648867426675:bot-alias/EQE9XDVGCZ/DZKJKIZBQG` | Spanish | OFT/CCU | GetReferenceNumber, ConfirmNumber, Press2 (slot: ReferenceNumber) |
| 10 | Service Desk Main Menu | `WONQ6G3M35` | `I4TAFD7TDM` | `arn:aws:lex:us-west-2:648867426675:bot-alias/WONQ6G3M35/I4TAFD7TDM` | English | Service Desk | Menu selections for routing |
| 11 | Service Desk VIP Self-Service | `FVQ3ZTNMMO` | `YFQUZQ3VCV` | `arn:aws:lex:us-west-2:648867426675:bot-alias/FVQ3ZTNMMO/YFQUZQ3VCV` | English | Service Desk | VIP menu selections |
| 12 | Service Desk Other Help | `SOVM3TGXHB` | `OBIPUPCHM4` | `arn:aws:lex:us-west-2:648867426675:bot-alias/SOVM3TGXHB/OBIPUPCHM4` | English | Service Desk | Other help requests |
| 13 | Get Ticket Details Bot | `WDO1IM5KLI` | `WA9G2D5XRH` | `arn:aws:lex:us-west-2:648867426675:bot-alias/WDO1IM5KLI/WA9G2D5XRH` | English | Service Desk | Ticket creation (slots: issueDescription, firstName, lastName, priority, email) |
| 14 | DIFS Menu Bot | `WVBWY072XC` | `9DI2QUQBQT` | `arn:aws:lex:us-west-2:648867426675:bot-alias/WVBWY072XC/9DI2QUQBQT` | English | DIFS | Menu interactions |
| 15 | DIFS Intent Classification | `TENC0GAVYV` | `UYGYQNNVXF` | `arn:aws:lex:us-west-2:648867426675:bot-alias/TENC0GAVYV/UYGYQNNVXF` | English | DIFS | Intent classification |
| 16 | Callback Bot | `T2IBMPC1MG` | `B5BLWZELJS` | `arn:aws:lex:us-west-2:648867426675:bot-alias/T2IBMPC1MG/B5BLWZELJS` | English | Shared | Callback scheduling (slots: CallbackNumber, PreferredTime) |

**Special Cases:**
- **Service Desk Intent Classification:** Uses Lambda function `connect-qic-dynamic-agent` (no direct Lex bot ARN)
- **Bot Names in Flows:** Some bots referenced by internal names: `ServiceDesk_GetTicketDetails`, `QiC-ServiceDesk`, `QiC-DIFS`, `OCIO_Service_Desk_MenuSelection`, `SDOtherHelp`

---
- `UpdateContactAttributes` - Sets contact attributes for data passing between flows
- `UpdateFlowLoggingBehavior` - Enables/disables flow logging for debugging
- `UpdateContactEventHooks` - Configures contact event hooks (whisper flows, post-call surveys)
- `UpdateContactTargetQueue` - Dynamically changes target queue before transfer
- `UpdateContactRecordingBehavior` - Controls call recording settings
- `UpdateContactTextToSpeechVoice` - Sets TTS voice and language for customer messages
- `UpdateContactData` - Sets contact data values (different from attributes)
- `DisconnectParticipant` - Ends call or disconnects participant

---

## Lex Bot Quick Reference Table

### Complete Bot ARN Lookup

| # | Bot Name | Bot ID | Alias ID | Full ARN | Language | Department |
|---|----------|--------|----------|----------|----------|------------|
| 1 | CCU Main Menu | `00XJ0SQDIM` | `NTOMK17ZY1` | `arn:aws:lex:us-west-2:648867426675:bot-alias/00XJ0SQDIM/NTOMK17ZY1` | English | CCU |
| 2 | CCU Main Menu | `00XJ0SQDIM` | `OMUBGBAB0S` | `arn:aws:lex:us-west-2:648867426675:bot-alias/00XJ0SQDIM/OMUBGBAB0S` | Spanish | CCU |
| 3 | CCU FAQ | `47RGPFICWG` | `QJ3ZE2YYKV` | `arn:aws:lex:us-west-2:648867426675:bot-alias/47RGPFICWG/QJ3ZE2YYKV` | English | CCU |
| 4 | CCU FAQ | `47RGPFICWG` | `JEBWUMGF05` | `arn:aws:lex:us-west-2:648867426675:bot-alias/47RGPFICWG/JEBWUMGF05` | Spanish | CCU |
| 5 | Language Selection | `J0UZRSYJYF` | `0VHJUWHX1Z` | `arn:aws:lex:us-west-2:648867426675:bot-alias/J0UZRSYJYF/0VHJUWHX1Z` | Multi | CCU |
| 6 | OFT Menu Bot | `GMDZOTMTJI` | `W2PGSZTMBW` | `arn:aws:lex:us-west-2:648867426675:bot-alias/GMDZOTMTJI/W2PGSZTMBW` | English | OFT |
| 7 | Get Letter ID Bot | `LGMWUQBUQ3` | `RIDZLO90JV` | `arn:aws:lex:us-west-2:648867426675:bot-alias/LGMWUQBUQ3/RIDZLO90JV` | English | OFT |
| 8 | Get Reference Bot | `EQE9XDVGCZ` | `QODLFKPGS1` | `arn:aws:lex:us-west-2:648867426675:bot-alias/EQE9XDVGCZ/QODLFKPGS1` | English | OFT/CCU |
| 9 | Get Reference Bot | `EQE9XDVGCZ` | `DZKJKIZBQG` | `arn:aws:lex:us-west-2:648867426675:bot-alias/EQE9XDVGCZ/DZKJKIZBQG` | Spanish | OFT/CCU |
| 10 | Service Desk Main Menu | `WONQ6G3M35` | `I4TAFD7TDM` | `arn:aws:lex:us-west-2:648867426675:bot-alias/WONQ6G3M35/I4TAFD7TDM` | English | Service Desk |
| 11 | Service Desk VIP Self-Service | `FVQ3ZTNMMO` | `YFQUZQ3VCV` | `arn:aws:lex:us-west-2:648867426675:bot-alias/FVQ3ZTNMMO/YFQUZQ3VCV` | English | Service Desk |
| 12 | Service Desk Other Help | `SOVM3TGXHB` | `OBIPUPCHM4` | `arn:aws:lex:us-west-2:648867426675:bot-alias/SOVM3TGXHB/OBIPUPCHM4` | English | Service Desk |
| 13 | Get Ticket Details Bot | `WDO1IM5KLI` | `WA9G2D5XRH` | `arn:aws:lex:us-west-2:648867426675:bot-alias/WDO1IM5KLI/WA9G2D5XRH` | English | Service Desk |
| 14 | DIFS Menu Bot | `WVBWY072XC` | `9DI2QUQBQT` | `arn:aws:lex:us-west-2:648867426675:bot-alias/WVBWY072XC/9DI2QUQBQT` | English | DIFS |
| 15 | DIFS Intent Classification | `TENC0GAVYV` | `UYGYQNNVXF` | `arn:aws:lex:us-west-2:648867426675:bot-alias/TENC0GAVYV/UYGYQNNVXF` | English | DIFS |
| 16 | Callback Bot | `T2IBMPC1MG` | `B5BLWZELJS` | `arn:aws:lex:us-west-2:648867426675:bot-alias/T2IBMPC1MG/B5BLWZELJS` | English | Shared |

**Note:** Intent Classification for Service Desk uses Lambda function `connect-qic-dynamic-agent` instead of a direct Lex bot.

---

