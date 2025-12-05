**OCIO-SD: Service Desk**

**Flows and Customer Queue:**

OCIO-SD-Customer-Queue  
OCIO-SD-MainFlow  
OCIO-SD-Survey-Flow

OCIO-SD-SelfService-StatusCheck-Flow

OCIO-SD-TicketDetails-Popup-Flow

OCFO-Agent-Whisper-Flow

**Modules:**

OCIO-SD-Broadcast-Module  
OCIO-SD-Emergency-Weather-Module  
OCIO-SD-SMS-Module

OCIO-SD-Zendesk-Ticket-Creation-Module

**Queues:**

OCIO-SD-ApplicationRequest

OCIO-SD-EquipmentRequest

OCIO-SD-OtherRequests

OCIO-SD-StatusCheck

OCIO-SD-VIPQueue

OCIO-SD-VPNQuery

**Routing Profiles:**

OCIO-SD-General

**Security Profiles:**

OCIO-SD-Agent OCIO-SD-Supervisor OCIO-SD-Call-Center-Manager

**Tags for Connect Resources:**

Key: Department  
Value: OCIO-SD

**Lex Bots:**

OCIO-SD-CallBack-Bot

OCIO_ServiceDesk_CollectTicketDetails

OCIO_ServiceDesk_MenuSelection

OCIO-SD-PostCall-Survey-Bot

OCIO-SD-SendSMS-Bot

OCIO_ServiceDesk_OtherHelp

OCIO_ServiceDesk_TicketNumberStatus

OCIO-ServiceDesk-FAQ-Bot

**Hours of Operation:**

OCIO-SD

OCIO-SD-Callback

**Lambda:**

**DCSendSMS-MultipleInstances** (Common to all flows as only one number for sending SMS across LOBs per instance - customer is aware of this - Ankit informed via email)

**ocfo-phone-number-validation-SMS** (used in Send SMS bot)

**ocfo-phone-number-validation** (used in Callback bot)