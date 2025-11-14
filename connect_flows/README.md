# AWS Connect Flow Documentation

This document provides comprehensive documentation for all AWS Connect contact flows in this repository, including all ARNs, required resources, and references to other flows.

---

## Table of Contents

- [Main Contact Flows](#main-contact-flows)
- [Customer Queue Flows](#customer-queue-flows)
- [Flow Modules](#flow-modules)
- [Complete ARN Reference](#complete-arn-reference)
- [Flow Dependency Graph](#flow-dependency-graph)

---

## Main Contact Flows

### 1. OCFO-CCU-MainFlow

**File:** `OCFO-CCU-MainFlow.json`  
**Type:** Contact Flow  
**Status:** PUBLISHED  
**Description:** Main flow for Central Collections Unit (CCU)

#### ARNs Used

**Lambda Functions:**
- `arn:aws:lambda:us-west-2:648867426675:function:dc-ocfo-faq-content-retrieval-function` (ocfo-faq-lambda)
  - **Usage:** Invoked to retrieve FAQ content filtered by Department (CCU), Category (faq), and Language (en/es)
  - **How Used:** Called before connecting to FAQ Lex bots to fetch relevant FAQ content based on language selection

**Lex V2 Bots:**
- `arn:aws:lex:us-west-2:648867426675:bot-alias/00XJ0SQDIM/NTOMK17ZY1` (MainMenuBotEnglish)
  - **Usage:** Handles main menu navigation in English
  - **How Used:** Connected via `ConnectParticipantWithLexBot` action to process customer menu selections (CarBoot, Harris&Harris, DMV, Other, FAQ)
- `arn:aws:lex:us-west-2:648867426675:bot-alias/00XJ0SQDIM/OMUBGBAB0S` (MainMenuBotSpanish)
  - **Usage:** Handles main menu navigation in Spanish
  - **How Used:** Connected via `ConnectParticipantWithLexBot` action for Spanish-speaking customers
- `arn:aws:lex:us-west-2:648867426675:bot-alias/47RGPFICWG/QJ3ZE2YYKV` (FAQBot - English)
  - **Usage:** Processes FAQ queries in English
  - **How Used:** Connected after Lambda invocation to handle FAQ interactions
- `arn:aws:lex:us-west-2:648867426675:bot-alias/47RGPFICWG/JEBWUMGF05` (FAQBot - Spanish)
  - **Usage:** Processes FAQ queries in Spanish
  - **How Used:** Connected after Lambda invocation for Spanish FAQ interactions
- `arn:aws:lex:us-west-2:648867426675:bot-alias/J0UZRSYJYF/0VHJUWHX1Z` (Language_Selection)
  - **Usage:** Determines customer language preference
  - **How Used:** Initial bot interaction to route customers to English or Spanish flows

**Wisdom Assistants:**
- `arn:aws:wisdom:us-west-2:648867426675:assistant/cbff5dd7-cdbe-4dbd-809c-51c71dc1599d`
  - **Usage:** Creates Wisdom session for FAQ assistance
  - **How Used:** `CreateWisdomSession` action creates a session that is stored in contact attributes for FAQ bot interactions

**Queues:**
- `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/85ce88c4-8ef7-4696-acd7-e2cef7fa08a3` (CarBootQueue)
  - **Usage:** Routes customers with car boot/towing inquiries
  - **How Used:** Set as target queue via `UpdateContactTargetQueue` when customer selects CarBoot option
- `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/73487929-0309-4903-8948-9d994849d62b` (DMVQueue)
  - **Usage:** Routes customers with DMV-related inquiries
  - **How Used:** Set as target queue when customer selects DMV option
- `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/8795ba1f-1df2-4379-a2fa-f3edf983aa31` (HarrisQueue)
  - **Usage:** Routes customers calling about Haris and Haris matters
  - **How Used:** Set as target queue when customer selects Harris option
- `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/7b993cac-2ac1-47ed-a200-df268b515d7c` (OtherQueue)
  - **Usage:** Routes customers with other inquiries
  - **How Used:** Set as target queue for general inquiries

**Hours of Operation:**
- `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/operating-hours/4ffbeac6-f33c-4edb-9082-a05db3bc255b` (CCU-Central Collection Unit)
  - **Usage:** Checks if CCU is currently open
  - **How Used:** `CheckHoursOfOperation` action determines if flow should continue or show closed message

**Flow Modules:**
- `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/flow-module/7dab7330-21c1-4e20-994f-bb48bbdd3316` (EmergencyWeatherModule)
  - **Usage:** Checks for emergency/weather announcements
  - **How Used:** Invoked via `InvokeFlowModule` to check if emergency or weather conditions require special handling
- `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/flow-module/41a60df2-de61-4413-a2b8-cac624966270` (BroadcastModule)
  - **Usage:** Displays broadcast messages
  - **How Used:** Invoked via `InvokeFlowModule` to check for and display special broadcast announcements

**Contact Flows (Customer Queue):**
- `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/contact-flow/90e43bb1-6616-4230-ab74-9215e4fe8011` (OCFOCustomerQueue)
  - **Usage:** Customer queue flow triggered when customer enters queue
  - **How Used:** Set via `UpdateContactEventHooks` as CustomerQueue hook before transferring to queue

#### Resources Required

- **Lambda Functions:** FAQ content retrieval function
- **Lex Bots:** Main menu (English/Spanish), FAQ bot (English/Spanish), Language selection bot
- **Wisdom Assistant:** FAQ assistant
- **Queues:** CarBoot, DMV, Harris, Other
- **Hours of Operation:** CCU business hours
- **Flow Modules:** Emergency-Weather-Holiday Module, Broadcast Module
- **Customer Queue Flow:** OCFO-CCU-Customer-Queue

#### References to Other Flows

- **Flow Modules:**
  - Emergency-Weather-Holiday Module
  - BroadcastModule
- **Customer Queue Flow:**
  - OCFO-CCU-Customer-Queue (via EventHooks)

---

### 2. OCFO-OFT-Unclaimed-Property-Flow

**File:** `OCFO-OFT-Unclaimed-Property-Flow.json`  
**Type:** Contact Flow  
**Status:** PUBLISHED  
**Description:** Main flow for Unclaimed Property Unit

#### ARNs Used

**Lex V2 Bots:**
- `arn:aws:lex:us-west-2:648867426675:bot-alias/GMDZOTMTJI/W2PGSZTMBW` (OFT_LexBot)
  - **Usage:** Handles menu navigation and letter ID collection for Unclaimed Property
  - **How Used:** Multiple `ConnectParticipantWithLexBot` actions throughout flow for:
    - Main menu selection (Search, Claims, Holder Report, Letters)
    - Letter ID collection and confirmation
    - Sub-menu selections

**Queues:**
- `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/ab35bee3-2e50-4120-ae1b-1b9d2c2e0eff` (SearchQueue)
  - **Usage:** Routes customers searching for unclaimed property
  - **How Used:** Set as target queue when customer selects search option
- `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/a2b18e0b-aa93-4f4f-84cd-584669928683` (ClaimsPropertyQueue)
  - **Usage:** Routes customers with claims property inquiries
  - **How Used:** Set as target queue when customer selects claims option or enters claims letter ID
- `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/c5cee1ed-9692-476e-8a3d-5053978c3822` (HolderReportQueue)
  - **Usage:** Routes customers with holder report inquiries
  - **How Used:** Set as target queue when customer selects holder report option or enters holder letter ID
- `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/f115e198-eb8e-425e-9e25-e0f023679326` (AuditLetterQueue)
  - **Usage:** Routes customers with audit letter inquiries
  - **How Used:** Set as target queue when customer selects audit letter option and confirms letter ID
- `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/9c0d2d86-f986-44e4-976b-b7fd0553f66a` (OtherLettersQueue)
  - **Usage:** Routes customers with other letter inquiries
  - **How Used:** Set as target queue when customer selects other letters option
- `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/58ec3f5c-3296-42e9-9995-56d56429a301` (OFT_UnclaimedProperty_CallbackQueue)
  - **Usage:** Callback queue for unclaimed property
  - **How Used:** Referenced in flow variables, used by customer queue flow for callback functionality

**Hours of Operation:**
- `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/operating-hours/5833173c-bb16-4143-a250-48464d89120c` (OFT-Unclaimed Property)
  - **Usage:** Checks if Unclaimed Property unit is currently open
  - **How Used:** `CheckHoursOfOperation` action determines if flow should continue or show closed message

**Flow Modules:**
- `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/flow-module/41a60df2-de61-4413-a2b8-cac624966270` (BroadcastModule)
  - **Usage:** Displays broadcast messages
  - **How Used:** Invoked via `InvokeFlowModule` after greeting to check for broadcast announcements
- `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/flow-module/7dab7330-21c1-4e20-994f-bb48bbdd3316` (EmergencyWeatherModule)
  - **Usage:** Checks for emergency/weather announcements
  - **How Used:** Invoked via `InvokeFlowModule` when hours check indicates closed, to check for emergency/weather conditions
- `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/flow-module/add9614d-2b07-433c-85bf-cdd79807e288` (SMSModule)
  - **Usage:** Sends SMS messages to customers
  - **How Used:** Invoked via `InvokeFlowModule` when customer opts to receive SMS for website search or claim status check

**Contact Flows:**
- `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/contact-flow/a544fe98-c7a5-4db1-b8bb-7917f9ee50b1` (OCFOCustomerQueue)
  - **Usage:** Customer queue flow triggered when customer enters queue
  - **How Used:** Set via `UpdateContactEventHooks` as CustomerQueue hook before transferring to queue
- `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/contact-flow/445840ca-a602-445e-9f37-0077dacf2733` (SurveyFlow)
  - **Usage:** Post-contact survey flow
  - **How Used:** Set via `UpdateContactEventHooks` as CustomerRemaining hook to trigger survey after contact completion

#### Resources Required

- **Lex Bots:** OFT Lex Bot for menu navigation and letter ID collection
- **Queues:** Search, Claims Property, Holder Report, Audit Letter, Other Letters, Callback Queue
- **Hours of Operation:** OFT-Unclaimed Property business hours
- **Flow Modules:** Broadcast Module, Emergency-Weather Module, SMS Module
- **Contact Flows:** Customer Queue Flow, Survey Flow

#### References to Other Flows

- **Flow Modules:**
  - BroadcastModule
  - EmergencyWeatherModule
  - SMSModule
- **Contact Flows:**
  - OCFO-OFT-Unclaimed-Property-Customer-Queue (via EventHooks)
  - OCFO-Survey-Flow (via EventHooks)

---

### 3. OCFO_OCIO_Service Desk_Flow

**File:** `OCFO_OCIO_Service Desk_Flow.json`  
**Type:** Contact Flow  
**Status:** PUBLISHED  
**Description:** Main flow for IT Service Desk

#### ARNs Used

**Lambda Functions:**
- `arn:aws:lambda:us-west-2:648867426675:function:dc-ocfo-dev-vip-check-lambda` (VIP Check)
  - **Usage:** Checks if caller is a VIP customer
  - **How Used:** Invoked synchronously via `InvokeLambdaFunction` with phone number and LOB (SD) to determine VIP status
- `arn:aws:lambda:us-west-2:648867426675:function:connect-qic-dynamic-agent` (Intent Classification)
  - **Usage:** Classifies customer intent for routing
  - **How Used:** Invoked synchronously with AI_AGENT_NAME parameter to classify customer request type (PASSWORD_RESET, EQUIPMENT_RESET, VPN_QUERY, STATUS_CHECK, APPLICATION_REQUEST, OTHER_REQUEST, HANDOFF)

**Lex V2 Bots:**
- `arn:aws:lex:us-west-2:648867426675:bot-alias/WONQ6G3M35/I4TAFD7TDM` (QiC-ServiceDesk - Main Menu)
  - **Usage:** Handles main menu interactions for Service Desk
  - **How Used:** Connected via `ConnectParticipantWithLexBot` to process customer requests and extract intent
- `arn:aws:lex:us-west-2:648867426675:bot-alias/FVQ3ZTNMMO/YFQUZQ3VCV` (MainMenuBot - VIP Self Service)
  - **Usage:** Handles VIP self-service menu
  - **How Used:** Connected via `ConnectParticipantWithLexBot` when VIP customer opts for self-service

**Wisdom Assistants:**
- `arn:aws:wisdom:us-west-2:648867426675:assistant/cbff5dd7-cdbe-4dbd-809c-51c71dc1599d`
  - **Usage:** Creates Wisdom session for FAQ assistance
  - **How Used:** `CreateWisdomSession` action creates a session for VIP customers who want self-service FAQ help

**Queues:**
- `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/f87f6aba-7775-409e-ac3c-3941d8cd458c` (OCFO_SD_ApplicationRequest)
  - **Usage:** Routes application request inquiries
  - **How Used:** Set as target queue when intent classification returns APPLICATION_REQUEST
- `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/2c8bb91b-3345-4586-b3a9-7051eb44d24d` (OCFO_SD_EquipmentRequest)
  - **Usage:** Routes equipment request inquiries
  - **How Used:** Set as target queue when intent classification returns EQUIPMENT_RESET
- `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/81a3fd0b-a932-4ea9-909e-e5105052e115` (OCFO_SD_OtherRequests)
  - **Usage:** Routes other request inquiries
  - **How Used:** Set as target queue when intent classification returns OTHER_REQUEST or PASSWORD_RESET
- `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/fcef8b6a-2b56-440a-af39-e6e24aec0bee` (OCFO_SD_VIPQueue)
  - **Usage:** Routes VIP customers
  - **How Used:** Set as target queue for VIP customers (not currently used in flow, but defined in variables)
- `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/0b04380b-1e3b-4861-b509-6b1b4bc2997f` (OCFO_SD_VPNQuery)
  - **Usage:** Routes VPN query inquiries
  - **How Used:** Set as target queue when intent classification returns VPN_QUERY

**Hours of Operation:**
- `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/operating-hours/abb170c0-dde8-46bd-8349-1be9205752f8` (Service Desk)
  - **Usage:** Checks if Service Desk is currently open
  - **How Used:** `CheckHoursOfOperation` action determines if flow should continue or show closed message

**Flow Modules:**
- `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/flow-module/41a60df2-de61-4413-a2b8-cac624966270` (BroadcastModule)
  - **Usage:** Displays broadcast messages
  - **How Used:** Invoked via `InvokeFlowModule` after greeting to check for broadcast announcements
- `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/flow-module/7dab7330-21c1-4e20-994f-bb48bbdd3316` (EmergencyWeatherModule)
  - **Usage:** Checks for emergency/weather announcements
  - **How Used:** Invoked via `InvokeFlowModule` when hours check indicates closed, to check for emergency/weather conditions
- `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/flow-module/add9614d-2b07-433c-85bf-cdd79807e288` (SMSModule)
  - **Usage:** Sends SMS messages to customers
  - **How Used:** Invoked via `InvokeFlowModule` when customer opts to receive SMS for password reset link

**Contact Flows:**
- `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/contact-flow/5f9e2722-6f32-4d04-a99f-6120176803d8` (OCFO-Service Desk_Customer-Queue)
  - **Usage:** Customer queue flow triggered when customer enters queue
  - **How Used:** Set via `UpdateContactEventHooks` as CustomerQueue hook before transferring to queue
- `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/contact-flow/507ff117-48cb-4617-8d82-f238dcb308c5` (OCFO_OCIO_SD_SelfService_StatusCheck)
  - **Usage:** Self-service flow for checking ticket status
  - **How Used:** Transferred to via `TransferToFlow` when intent classification returns STATUS_CHECK

#### Resources Required

- **Lambda Functions:** VIP check function, Intent classification function
- **Lex Bots:** Service Desk main menu bot, VIP self-service bot
- **Wisdom Assistant:** FAQ assistant
- **Queues:** Application Request, Equipment Request, Other Requests, VIP Queue, VPN Query
- **Hours of Operation:** Service Desk business hours
- **Flow Modules:** Broadcast Module, Emergency-Weather Module, SMS Module
- **Contact Flows:** Customer Queue Flow, Self-Service Status Check Flow

#### References to Other Flows

- **Flow Modules:**
  - BroadcastModule
  - EmergencyWeatherModule
  - SMSModule
- **Contact Flows:**
  - OCFO-Service Desk-Customer-Queue (via EventHooks)
  - OCFO_OCIO_SD_SelfService_StatusCheck (via TransferToFlow)

---

### 4. OCFO_OCIO_SD_SelfService_StatusCheck

**File:** `OCFO_OCIO_SD_SelfService_StatusCheck.json`  
**Type:** Contact Flow  
**Status:** PUBLISHED  
**Description:** Self-service flow for checking Zendesk ticket status

#### ARNs Used

**Lambda Functions:**
- `arn:aws:lambda:us-west-2:648867426675:function:dc-ocfo-dev-zendesk-ticket-status-check-lambda`
  - **Usage:** Checks Zendesk ticket status
  - **How Used:** Invoked synchronously via `InvokeLambdaFunction` with ticket_id parameter to retrieve ticket status from Zendesk

**Queues:**
- `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/9336cd06-e052-4dbc-a205-f7ca3f49a0e9` (OCFO_SD_StatusCheck)
  - **Usage:** Routes customers who need agent assistance for ticket status
  - **How Used:** Set as target queue when ticket not found, error occurs, or customer requests agent

**Contact Flows:**
- `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/contact-flow/5f9e2722-6f32-4d04-a99f-6120176803d8` (OCFO-Service Desk_Customer-Queue)
  - **Usage:** Customer queue flow triggered when customer enters queue
  - **How Used:** Set via `UpdateContactEventHooks` as CustomerQueue hook before transferring to queue

#### Resources Required

- **Lambda Functions:** Zendesk ticket status check function
- **Queues:** Status Check Queue
- **Contact Flows:** Customer Queue Flow

#### References to Other Flows

- **Contact Flows:**
  - OCFO-Service Desk-Customer-Queue (via EventHooks)

---

### 5. OCFO-Survey-Flow

**File:** `OCFO-Survey-Flow.json`  
**Type:** Contact Flow  
**Status:** PUBLISHED  
**Description:** Post-contact survey flow

#### ARNs Used

None (self-contained flow with no external ARNs)

#### Resources Required

- None (uses only built-in Connect actions)

#### References to Other Flows

- None

---

### 6. OCFO-DIFS-Flow

**File:** `OCFO-DIFS-Flow.json`  
**Type:** Contact Flow  
**Status:** PUBLISHED  
**Description:** Main flow for District Integrated Financial System Unit

#### ARNs Used

**Hours of Operation:**
- `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/operating-hours/5833173c-bb16-4143-a250-48464d89120c` (OFT-Unclaimed Property)
  - **Usage:** Checks if DIFS is currently open (shares hours with OFT)
  - **How Used:** `CheckHoursOfOperation` action determines if flow should continue or show closed message

**Flow Modules:**
- `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/flow-module/41a60df2-de61-4413-a2b8-cac624966270` (BroadcastModule)
  - **Usage:** Displays broadcast messages
  - **How Used:** Invoked via `InvokeFlowModule` after greeting to check for broadcast announcements
- `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/flow-module/7dab7330-21c1-4e20-994f-bb48bbdd3316` (EmergencyWeatherModule)
  - **Usage:** Checks for emergency/weather announcements
  - **How Used:** Invoked via `InvokeFlowModule` when hours check indicates closed, to check for emergency/weather conditions

**Contact Flows:**
- `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/contact-flow/445840ca-a602-445e-9f37-0077dacf2733` (SurveyFlow)
  - **Usage:** Post-contact survey flow
  - **How Used:** Set via `UpdateContactEventHooks` as CustomerRemaining hook to trigger survey after contact completion

#### Resources Required

- **Hours of Operation:** OFT-Unclaimed Property business hours (shared)
- **Flow Modules:** Broadcast Module, Emergency-Weather Module
- **Contact Flows:** Survey Flow

#### References to Other Flows

- **Flow Modules:**
  - BroadcastModule
  - EmergencyWeatherModule
- **Contact Flows:**
  - OCFO-Survey-Flow (via EventHooks)

---

### 7. OCIO-SD-Zendesk-Ticket-Creation-Flow

**File:** `OCIO-SD-Zendesk-Ticket-Creation-Flow.json`  
**Type:** Contact Flow  
**Status:** SAVED  
**Description:** Flow for creating Zendesk tickets (minimal implementation)

#### ARNs Used

None

#### Resources Required

None

#### References to Other Flows

None

---

## Customer Queue Flows

### 1. OCFO-CCU-Customer-Queue

**File:** `OCFO-CCU-Customer-Queue.json`  
**Type:** Customer Queue Flow  
**Status:** PUBLISHED  
**Description:** Queue flow for CCU customers waiting for an agent

#### ARNs Used

**Lex V2 Bots:**
- `arn:aws:lex:us-west-2:648867426675:bot-alias/T2IBMPC1MG/B5BLWZELJS` (CallbackLexBot)
  - **Usage:** Handles callback option selection
  - **How Used:** Connected via `ConnectParticipantWithLexBot` to process customer's callback preference (option1 = callback, option2 = remain in queue)

**Prompts:**
- `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/prompt/6655b5ac-bae7-4312-87a5-0e3aa5c4d402` (shortmusic15.wav)
  - **Usage:** Hold music played while customer waits
  - **How Used:** Referenced in `MessageParticipantIteratively` action to play hold music between informational messages

#### Resources Required

- **Lex Bots:** Callback bot for callback option
- **Prompts:** Hold music audio file

#### References to Other Flows

- None

---

### 2. OCFO-OFT-Unclaimed-Property-Customer-Queue

**File:** `OCFO-OFT-Unclaimed-Property-Customer-Queue.json`  
**Type:** Customer Queue Flow  
**Status:** PUBLISHED  
**Description:** Queue flow for Unclaimed Property customers waiting for an agent

#### ARNs Used

**Lex V2 Bots:**
- `arn:aws:lex:us-west-2:648867426675:bot-alias/T2IBMPC1MG/B5BLWZELJS` (CallbackLexBot)
  - **Usage:** Handles callback option selection and callback number confirmation
  - **How Used:** Multiple `ConnectParticipantWithLexBot` actions:
    - Initial callback option (option1 = callback, option2 = remain)
    - Callback number confirmation (option1 = confirm, option2 = re-enter)

**Queues:**
- `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/58ec3f5c-3296-42e9-9995-56d56429a301` (OFT_UnclaimedProperty_CallbackQueue)
  - **Usage:** Callback queue for unclaimed property
  - **How Used:** Set as target queue in `CreateCallbackContact` action when customer confirms callback

**Hours of Operation:**
- `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/operating-hours/1b824d7b-0a3a-4fca-9e5e-6ba2141ee81e` (OFT-Unclaimed Property - Callback)
  - **Usage:** Checks if callback service is available
  - **How Used:** `CheckHoursOfOperation` action determines if callback can be offered or customer must remain in queue

**Prompts:**
- `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/prompt/6655b5ac-bae7-4312-87a5-0e3aa5c4d402` (shortmusic15.wav)
  - **Usage:** Hold music played while customer waits
  - **How Used:** Referenced in `MessageParticipantIteratively` action to play hold music between informational messages

#### Resources Required

- **Lex Bots:** Callback bot
- **Queues:** Callback Queue
- **Hours of Operation:** Callback hours
- **Prompts:** Hold music audio file

#### References to Other Flows

- None

---

### 3. OCFO-Service Desk-Customer-Queue

**File:** `OCFO-Service Desk-Customer-Queue.json`  
**Type:** Customer Queue Flow  
**Status:** PUBLISHED  
**Description:** Queue flow for Service Desk customers waiting for an agent

#### ARNs Used

**Lex V2 Bots:**
- `arn:aws:lex:us-west-2:648867426675:bot-alias/T2IBMPC1MG/B5BLWZELJS` (CallbackLexBot)
  - **Usage:** Handles callback option selection
  - **How Used:** Connected via `ConnectParticipantWithLexBot` to process customer's callback preference (option1 = callback, option2 = remain in queue)

**Prompts:**
- `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/prompt/4b363246-983d-43b0-a9f0-3164c3898abf` (ShortMusic.wav)
  - **Usage:** Hold music played while customer waits
  - **How Used:** Referenced in `MessageParticipantIteratively` action to play hold music between informational messages about Service Desk

#### Resources Required

- **Lex Bots:** Callback bot
- **Prompts:** Hold music audio file

#### References to Other Flows

- None

---

### 4. OCFO-DIFS-Customer-Queue

**File:** `OCFO-DIFS-Customer-Queue.json`  
**Type:** Customer Queue Flow  
**Status:** PUBLISHED  
**Description:** Queue flow for DIFS customers waiting for an agent

#### ARNs Used

**Prompts:**
- `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/prompt/4b363246-983d-43b0-a9f0-3164c3898abf` (ShortMusic.wav)
  - **Usage:** Hold music played while customer waits
  - **How Used:** Referenced in `MessageParticipantIteratively` action to play hold music between FAQ announcements

#### Resources Required

- **Prompts:** Hold music audio file

#### References to Other Flows

- None

---

## Flow Modules

### 1. BroadcastModule

**File:** `modules/BroadcastModule.json`  
**Type:** Flow Module  
**Status:** PUBLISHED  
**Description:** Module for broadcasting special announcements

#### ARNs Used

None

#### Resources Required

None (uses contact attributes for broadcast messages)

#### References to Other Flows

- None (standalone module)

#### How It's Used

- **Invoked By:** OCFO-CCU-MainFlow, OCFO-OFT-Unclaimed-Property-Flow, OCFO_OCIO_Service Desk_Flow, OCFO-DIFS-Flow
- **Usage:** Checks `IsBroadcastMessage` contact attribute. If true, plays broadcast message. If false, sets MODULE_STATUS to 200 and continues.

---

### 2. Emergency-Weather Module

**File:** `modules/Emergency-Weather Module.json`  
**Type:** Flow Module  
**Status:** PUBLISHED  
**Description:** Module for handling emergency and weather announcements

#### ARNs Used

None

#### Resources Required

None (uses contact attributes for emergency/weather messages)

#### References to Other Flows

- None (standalone module)

#### How It's Used

- **Invoked By:** OCFO-CCU-MainFlow, OCFO-OFT-Unclaimed-Property-Flow, OCFO_OCIO_Service Desk_Flow, OCFO-DIFS-Flow
- **Usage:** Checks `IsEmergency` and `IsWeather` contact attributes. If emergency is true, plays emergency message and disconnects. If weather is true, plays weather message and disconnects. If both false, sets MODULE_STATUS to 200 and continues.

---

### 3. GreetingModule

**File:** `modules/GreetingModule.json`  
**Type:** Flow Module  
**Status:** PUBLISHED  
**Description:** Module for greeting customers with dynamic prompts

#### ARNs Used

**Lambda Functions:**
- `arn:aws:lambda:us-west-2:648867426675:function:ocfo-prompts-lambda`
  - **Usage:** Retrieves greeting prompts based on ALIAS and ContactFlowName
  - **How Used:** Invoked synchronously via `InvokeLambdaFunction` with ALIAS and ContactFlowName parameters to fetch English and Spanish greeting messages

#### Resources Required

- **Lambda Functions:** Prompts retrieval function

#### References to Other Flows

- None (standalone module)

#### How It's Used

- **Invoked By:** Not currently used in any flows (module exists but not referenced)
- **Usage:** Calls Lambda to retrieve greeting prompts, then plays English greeting followed by Spanish greeting, updating contact language accordingly.

---

### 4. SMS-Module

**File:** `modules/SMS-Module.json`  
**Type:** Flow Module  
**Status:** SAVED  
**Description:** Module for sending SMS messages to customers

#### ARNs Used

None

#### Resources Required

None (uses Connect SMS capabilities)

#### References to Other Flows

- None (standalone module)

#### How It's Used

- **Invoked By:** OCFO-OFT-Unclaimed-Property-Flow, OCFO_OCIO_Service Desk_Flow
- **Usage:** Prompts customer to confirm SMS number (use calling number or enter new number), validates phone number, and sends SMS confirmation message.

---

### 5. UserAuthentication

**File:** `modules/UserAuthentication.json`  
**Type:** Flow Module  
**Status:** PUBLISHED  
**Description:** Module for user authentication via SMS code verification

#### ARNs Used

**Queues:**
- `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/1f3b66e0-dcb3-4240-81b8-21a3d67cf0e3` (BasicQueue)
  - **Usage:** Routes customers who fail authentication
  - **How Used:** Set as target queue when authentication fails (phone number not found or code verification fails)

#### Resources Required

- **Queues:** Basic Queue for failed authentication

#### References to Other Flows

- None (standalone module)

#### How It's Used

- **Invoked By:** Not currently used in any flows (module exists but not referenced)
- **Usage:** Sends SMS code to government-issued cell phone, verifies code entered by customer. If verified, continues flow. If failed, routes to BasicQueue.

---

## Complete ARN Reference

### Lambda Functions

| Function Name | ARN | Used By | Usage |
|--------------|-----|---------|-------|
| FAQ Content Retrieval | `arn:aws:lambda:us-west-2:648867426675:function:dc-ocfo-faq-content-retrieval-function` | OCFO-CCU-MainFlow | Retrieves FAQ content filtered by Department (CCU), Category (faq), and Language (en/es) before FAQ bot interaction |
| VIP Check | `arn:aws:lambda:us-west-2:648867426675:function:dc-ocfo-dev-vip-check-lambda` | OCFO_OCIO_Service Desk_Flow | Checks if caller phone number is VIP status, returns boolean isVIP |
| Intent Classification | `arn:aws:lambda:us-west-2:648867426675:function:connect-qic-dynamic-agent` | OCFO_OCIO_Service Desk_Flow | Classifies customer intent (PASSWORD_RESET, EQUIPMENT_RESET, VPN_QUERY, STATUS_CHECK, APPLICATION_REQUEST, OTHER_REQUEST, HANDOFF) |
| Zendesk Ticket Status Check | `arn:aws:lambda:us-west-2:648867426675:function:dc-ocfo-dev-zendesk-ticket-status-check-lambda` | OCFO_OCIO_SD_SelfService_StatusCheck | Queries Zendesk API to retrieve ticket status by ticket_id, returns status, isTicket, and error |
| Prompts Lambda | `arn:aws:lambda:us-west-2:648867426675:function:ocfo-prompts-lambda` | GreetingModule | Retrieves greeting prompts (English and Spanish) based on ALIAS and ContactFlowName parameters |

### Lex V2 Bots

| Bot Name | Alias ARN | Used By | Usage |
|----------|-----------|---------|-------|
| Main Menu Bot (English) | `arn:aws:lex:us-west-2:648867426675:bot-alias/00XJ0SQDIM/NTOMK17ZY1` | OCFO-CCU-MainFlow | Processes main menu selections in English (CarBootIntent, HarisAndHarisIntent, DMVIntent, AllOtherIntents, FAQ, RepeatMenu) |
| Main Menu Bot (Spanish) | `arn:aws:lex:us-west-2:648867426675:bot-alias/00XJ0SQDIM/OMUBGBAB0S` | OCFO-CCU-MainFlow | Processes main menu selections in Spanish (CarBootIntent, HarisAndHarisIntent, DMVIntent, OtherIntent, FAQ, RepeatMenu) |
| FAQ Bot (English) | `arn:aws:lex:us-west-2:648867426675:bot-alias/47RGPFICWG/QJ3ZE2YYKV` | OCFO-CCU-MainFlow | Handles FAQ queries in English after Lambda retrieves FAQ content |
| FAQ Bot (Spanish) | `arn:aws:lex:us-west-2:648867426675:bot-alias/47RGPFICWG/JEBWUMGF05` | OCFO-CCU-MainFlow | Handles FAQ queries in Spanish after Lambda retrieves FAQ content |
| Language Selection | `arn:aws:lex:us-west-2:648867426675:bot-alias/J0UZRSYJYF/0VHJUWHX1Z` | OCFO-CCU-MainFlow | Determines customer language preference (EnglishLanguage, SpanishLanguage, OtherLanguage) |
| OFT Lex Bot | `arn:aws:lex:us-west-2:648867426675:bot-alias/GMDZOTMTJI/W2PGSZTMBW` | OCFO-OFT-Unclaimed-Property-Flow | Handles main menu (option1-4), letter ID collection (GetCustomerLetterID), and confirmation (option1/option2) |
| Service Desk Bot | `arn:aws:lex:us-west-2:648867426675:bot-alias/WONQ6G3M35/I4TAFD7TDM` | OCFO_OCIO_Service Desk_Flow | Processes customer requests and extracts intent for routing |
| Main Menu Bot (VIP) | `arn:aws:lex:us-west-2:648867426675:bot-alias/FVQ3ZTNMMO/YFQUZQ3VCV` | OCFO_OCIO_Service Desk_Flow | Handles VIP self-service menu (Option1 = use self-service, else stay on line) |
| Callback Bot | `arn:aws:lex:us-west-2:648867426675:bot-alias/T2IBMPC1MG/B5BLWZELJS` | OCFO-CCU-Customer-Queue, OCFO-OFT-Unclaimed-Property-Customer-Queue, OCFO-Service Desk-Customer-Queue | Processes callback option (option1 = callback, option2 = remain in queue) and callback number confirmation |

### Wisdom Assistants

| Assistant ARN | Used By | Usage |
|---------------|---------|-------|
| `arn:aws:wisdom:us-west-2:648867426675:assistant/cbff5dd7-cdbe-4dbd-809c-51c71dc1599d` | OCFO-CCU-MainFlow, OCFO_OCIO_Service Desk_Flow | Creates Wisdom session for FAQ assistance, session ARN stored in contact attributes |

### Queues

| Queue Name | Queue ARN | Used By | Usage |
|------------|-----------|---------|-------|
| CarBootQueue | `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/85ce88c4-8ef7-4696-acd7-e2cef7fa08a3` | OCFO-CCU-MainFlow | Routes customers with car boot/towing inquiries |
| DMVQueue | `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/73487929-0309-4903-8948-9d994849d62b` | OCFO-CCU-MainFlow | Routes customers with DMV-related inquiries |
| HarrisQueue | `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/8795ba1f-1df2-4379-a2fa-f3edf983aa31` | OCFO-CCU-MainFlow | Routes customers calling about Haris and Haris matters |
| OtherQueue | `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/7b993cac-2ac1-47ed-a200-df268b515d7c` | OCFO-CCU-MainFlow | Routes customers with general inquiries |
| SearchQueue | `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/ab35bee3-2e50-4120-ae1b-1b9d2c2e0eff` | OCFO-OFT-Unclaimed-Property-Flow | Routes customers searching for unclaimed property |
| ClaimsPropertyQueue | `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/a2b18e0b-aa93-4f4f-84cd-584669928683` | OCFO-OFT-Unclaimed-Property-Flow | Routes customers with claims property inquiries |
| HolderReportQueue | `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/c5cee1ed-9692-476e-8a3d-5053978c3822` | OCFO-OFT-Unclaimed-Property-Flow | Routes customers with holder report inquiries |
| AuditLetterQueue | `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/f115e198-eb8e-425e-9e25-e0f023679326` | OCFO-OFT-Unclaimed-Property-Flow | Routes customers with audit letter inquiries |
| OtherLettersQueue | `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/9c0d2d86-f986-44e4-976b-b7fd0553f66a` | OCFO-OFT-Unclaimed-Property-Flow | Routes customers with other letter inquiries |
| OFT_UnclaimedProperty_CallbackQueue | `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/58ec3f5c-3296-42e9-9995-56d56429a301` | OCFO-OFT-Unclaimed-Property-Flow, OCFO-OFT-Unclaimed-Property-Customer-Queue | Callback queue for unclaimed property customers |
| OCFO_SD_ApplicationRequest | `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/f87f6aba-7775-409e-ac3c-3941d8cd458c` | OCFO_OCIO_Service Desk_Flow | Routes application request inquiries |
| OCFO_SD_EquipmentRequest | `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/2c8bb91b-3345-4586-b3a9-7051eb44d24d` | OCFO_OCIO_Service Desk_Flow | Routes equipment request inquiries |
| OCFO_SD_OtherRequests | `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/81a3fd0b-a932-4ea9-909e-e5105052e115` | OCFO_OCIO_Service Desk_Flow | Routes other request inquiries (password reset, other requests) |
| OCFO_SD_VIPQueue | `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/fcef8b6a-2b56-440a-af39-e6e24aec0bee` | OCFO_OCIO_Service Desk_Flow | Routes VIP customers (defined but not currently used) |
| OCFO_SD_VPNQuery | `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/0b04380b-1e3b-4861-b509-6b1b4bc2997f` | OCFO_OCIO_Service Desk_Flow | Routes VPN query inquiries |
| OCFO_SD_StatusCheck | `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/9336cd06-e052-4dbc-a205-f7ca3f49a0e9` | OCFO_OCIO_SD_SelfService_StatusCheck | Routes customers who need agent assistance for ticket status |
| BasicQueue | `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/1f3b66e0-dcb3-4240-81b8-21a3d67cf0e3` | UserAuthentication Module | Routes customers who fail authentication |

### Hours of Operation

| Hours Name | Hours ARN | Used By | Usage |
|------------|-----------|---------|-------|
| CCU-Central Collection Unit | `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/operating-hours/4ffbeac6-f33c-4edb-9082-a05db3bc255b` | OCFO-CCU-MainFlow | Checks if CCU is open before allowing flow to continue |
| OFT-Unclaimed Property | `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/operating-hours/5833173c-bb16-4143-a250-48464d89120c` | OCFO-OFT-Unclaimed-Property-Flow, OCFO-DIFS-Flow | Checks if OFT/DIFS is open before allowing flow to continue |
| OFT-Unclaimed Property - Callback | `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/operating-hours/1b824d7b-0a3a-4fca-9e5e-6ba2141ee81e` | OCFO-OFT-Unclaimed-Property-Customer-Queue | Checks if callback service is available during queue wait |
| Service Desk | `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/operating-hours/abb170c0-dde8-46bd-8349-1be9205752f8` | OCFO_OCIO_Service Desk_Flow | Checks if Service Desk is open before allowing flow to continue |

### Prompts

| Prompt Name | Prompt ARN | Used By | Usage |
|-------------|------------|---------|-------|
| shortmusic15.wav | `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/prompt/6655b5ac-bae7-4312-87a5-0e3aa5c4d402` | OCFO-CCU-Customer-Queue, OCFO-OFT-Unclaimed-Property-Customer-Queue | Hold music played during queue wait, alternated with informational messages |
| ShortMusic.wav | `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/prompt/4b363246-983d-43b0-a9f0-3164c3898abf` | OCFO-Service Desk-Customer-Queue, OCFO-DIFS-Customer-Queue | Hold music played during queue wait, alternated with informational messages |

### Flow Modules

| Module Name | Module ARN | Used By | Usage |
|-------------|------------|---------|-------|
| BroadcastModule | `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/flow-module/41a60df2-de61-4413-a2b8-cac624966270` | OCFO-CCU-MainFlow, OCFO-OFT-Unclaimed-Property-Flow, OCFO_OCIO_Service Desk_Flow, OCFO-DIFS-Flow | Checks IsBroadcastMessage attribute and plays broadcast message if true |
| EmergencyWeatherModule | `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/flow-module/7dab7330-21c1-4e20-994f-bb48bbdd3316` | OCFO-CCU-MainFlow, OCFO-OFT-Unclaimed-Property-Flow, OCFO_OCIO_Service Desk_Flow, OCFO-DIFS-Flow | Checks IsEmergency and IsWeather attributes, plays appropriate message and disconnects if true |
| SMSModule | `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/flow-module/add9614d-2b07-433c-85bf-cdd79807e288` | OCFO-OFT-Unclaimed-Property-Flow, OCFO_OCIO_Service Desk_Flow | Prompts for SMS number, validates, and sends SMS confirmation |

### Contact Flows (Customer Queue & Survey)

| Flow Name | Flow ARN | Used By | Usage |
|-----------|----------|---------|-------|
| OCFO-CCU-Customer-Queue | `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/contact-flow/90e43bb1-6616-4230-ab74-9215e4fe8011` | OCFO-CCU-MainFlow | Triggered via EventHooks when customer enters queue, provides callback option and hold music |
| OCFO-OFT-Unclaimed-Property-Customer-Queue | `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/contact-flow/a544fe98-c7a5-4db1-b8bb-7917f9ee50b1` | OCFO-OFT-Unclaimed-Property-Flow | Triggered via EventHooks when customer enters queue, provides callback option with number confirmation and hold music |
| OCFO-Service Desk_Customer-Queue | `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/contact-flow/5f9e2722-6f32-4d04-a99f-6120176803d8` | OCFO_OCIO_Service Desk_Flow, OCFO_OCIO_SD_SelfService_StatusCheck | Triggered via EventHooks when customer enters queue, provides callback option and Service Desk informational messages |
| OCFO-Survey-Flow | `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/contact-flow/445840ca-a602-445e-9f37-0077dacf2733` | OCFO-OFT-Unclaimed-Property-Flow, OCFO-DIFS-Flow | Triggered via EventHooks as CustomerRemaining hook after contact completion, collects customer feedback |

---

## Flow Dependency Graph

```
OCFO-CCU-MainFlow
├── Emergency-Weather-Holiday Module
├── BroadcastModule
└── OCFO-CCU-Customer-Queue

OCFO-OFT-Unclaimed-Property-Flow
├── BroadcastModule
├── EmergencyWeatherModule
├── SMSModule
├── OCFO-OFT-Unclaimed-Property-Customer-Queue
└── OCFO-Survey-Flow

OCFO_OCIO_Service Desk_Flow
├── BroadcastModule
├── EmergencyWeatherModule
├── SMSModule
├── OCFO-Service Desk-Customer-Queue
└── OCFO_OCIO_SD_SelfService_StatusCheck
    └── OCFO-Service Desk-Customer-Queue

OCFO-DIFS-Flow
├── BroadcastModule
├── EmergencyWeatherModule
└── OCFO-Survey-Flow
```

---

## Notes

- All ARNs are in the `us-west-2` region
- All resources belong to AWS account `648867426675`
- Connect Instance ID: `1db2c54e-ded6-4806-9dde-bb207f151025`
- Flow modules are reusable components invoked by multiple main flows
- Customer queue flows are triggered via EventHooks when customers enter queues
- Survey flow is triggered via EventHooks when customers remain after contact completion
- Lex bots use session attributes to pass data between interactions
- Lambda functions are invoked synchronously with timeout limits (typically 8 seconds)
- Hours of operation checks determine if flows should continue or show closed messages
- Flow modules check contact attributes (IsBroadcastMessage, IsEmergency, IsWeather) to determine behavior
