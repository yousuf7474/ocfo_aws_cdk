**OFT-UProperty: Unclaimed Property**

**Flows and Customer Queue:**

OFT-UProperty-Customer-Queue-Flow  
OFT-UProperty-Main-Flow  
OFT-UProperty-Survey-Flow

OFT-UProperty-Letter-ID-Popup-Flow

OCFO-Agent-Whisper-Flow

**Modules:**

OFT-UProperty-Broadcast-Module  
OFT-UProperty-Emergency-Weather-Module  
OFT-UProperty-SMS-Module

OFT-UProperty-GetLetterID-Module

**Queues:**

OFT-UProperty-AuditLetter

OFT-UProperty-Callback

OFT-UProperty-ClaimProperty

OFT-UProperty-HolderReporting

OFT-UProperty-OtherLetters

OFT-UProperty-SearchProperty

**Routing Profiles:**

OFT-UProperty-Admin

OFT-UProperty-Audit-Claims-Search

OFT-UProperty-Claims-Search

OFT-UProperty-Holder-Claims-Search

**Security Profiles:**

OFT-UProperty-Agent OFT-UProperty-Supervisor OFT-UProperty-Call-Center-Manager

**Tags for Connect Resources:**

Key: Department  
Value: OFT-UProperty

**Lex Bots:**

OFT-UProperty-CallBack-Bot

OFT-UProperty-Menu-Selection-Bot

OFT_UProperty-LettersSubMenuSelection-Bot

OFT-UProperty-PostCall-Survey-Bot

OFT-UProperty-SendSMS-Bot

OFT-UProperty_GetLetterID-Bot

OFT-Unclaimed-Property-SMS-ConnectAgent-Bot

**Hours of Operation:**

OFT-UProperty

OFT-UProperty-Callback

**Lambda:**

**DCSendSMS-MultipleInstances** (Common to all flows as only one number for sending SMS across LOBs per instance - customer is aware of this - Ankit informed via email)

**ocfo-phone-number-validation-SMS** (used in Send SMS bot)

**ocfo-phone-number-validation** (used in Callback bot)

**Views:**

OFT-UProperty-LetterID-AgentWorkspace