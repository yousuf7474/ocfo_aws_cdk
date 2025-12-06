**OFT-CCU: District Integrated Financial Services**

**Flows and Customer Queue:**

OFT-CCU-Customer-Queue-Flow  
OFT-CCU-MainFlow  
OFT-CCU-Survey-Flow

OFT-CCU-ReferenceNumber-Popup-Flow

OCFO-Agent-Whisper-Flow

**Modules:**

OFT-CCU-Broadcast-Module  
OFT-CCU-Emergency-Weather-Module  
OFT-CCU-SMS-Module

OFT-CCU-ReferenceNumberModule

**Queues:**

**Routing Profiles:**

**Security Profiles:**

OFT-CCU-Agent OFT-CCU-Supervisor OFT-CCU-Call-Center-Manager

**Tags for Connect Resources:**

Key: Department  
Value: OFT-CCU

**Lex Bots:**

OFT_CCU_FAQ_Bot

OFT_CCU_GetReferenceNumber

OFT_CCU_Language_Selection

OFT_CCU_MenuSelectionBot

OFT-CCU-CallBack-Bot

PostCall-SurveyBot-CCU

**Hours of Operation:**

OFT-CCU

OFT-CCU-Callback

**Lambda:**

**DCSendSMS-MultipleInstances** (Common to all flows as only one number for sending SMS across LOBs per instance - customer is aware of this - Ankit informed via email)

**ocfo-phone-number-validation-SMS** (used in Send SMS bot)

**ocfo-phone-number-validation** (used in Callback bot)