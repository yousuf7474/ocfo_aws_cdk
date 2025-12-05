**OFOS-DIFS: District Integrated Financial Services**

**Flows and Customer Queue:**

OFOS-DIFS-Customer-Queue-Flow  
OFOS-DIFS-Main-Flow  
OFOS-DIFS-Survey-Flow

OCFO-Agent-Whisper-Flow

**Modules:**

OFOS-DIFS-Broadcast-Module  
OFOS-DIFS-Emergency-Weather-Module  
OFOS-DIFS-SMS-Module

**Queues:**

OFOS-DIFS-General-Inquiry  
OFOS-DIFS-Callback

**Routing Profiles:**

OFOS-DIFS-General-Helpdesk

**Security Profiles:**

OFOS-DIFS-Agent OFOS-DIFS-Supervisor OFOS-DIFS-Call-Center-Manager

**Tags for Connect Resources:**

Key: Department  
Value: OFOS-DIFS

**Lex Bots:**

OFOS-DIFS-CallBack-Bot

OFOS-DIFS-Menu-Selection-Bot

OFOS-DIFS-FAQ-Bot

OFOS-DIFS-PostCall-Survey-Bot

OFOS-DIFS-SendSMS-Bot

**Hours of Operation:**

OFOS-DIFS

OFOS-DIFS-Callback

**Lambda:**

**DCSendSMS-MultipleInstances** (Common to all flows as only one number for sending SMS across LOBs per instance - customer is aware of this - Ankit informed via email)

**ocfo-phone-number-validation-SMS** (used in Send SMS bot)

**ocfo-phone-number-validation** (used in Callback bot)