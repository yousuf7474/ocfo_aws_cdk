# AWS Connect Contact Flow - Required Resources

## Contact Flow Information
- **Flow Name**: OCFO-CCU-MainFlow
- **Flow Type**: Contact Flow
- **Status**: Published
- **Version**: 2019-10-30

## AWS Account & Region
- **Account ID**: `648867426675`
- **Region**: `us-west-2`
- **Connect Instance ID**: `1db2c54e-ded6-4806-9dde-bb207f151025`

---

## 1. Operating Hours (1 resource)

### CCU-Central Collection Unit Operating Hours
- **ARN**: `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/operating-hours/4ffbeac6-f33c-4edb-9082-a05db3bc255b`
- **Display Name**: CCU-Central Collection Unit
- **Resource ID**: `4ffbeac6-f33c-4edb-9082-a05db3bc255b`
- **Usage**: Used in `CheckHoursOfOperation` action to determine if the contact center is open
- **Business Hours**: Monday to Friday, 8:15 AM to 4:30 PM

---

## 2. Queues (4 resources)

### Car Boot Queue
- **ARN**: `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/85ce88c4-8ef7-4696-acd7-e2cef7fa08a3`
- **Resource ID**: `85ce88c4-8ef7-4696-acd7-e2cef7fa08a3`
- **Variable Name**: `CarBootQueue`
- **Usage**: Queue for vehicle boot/tow inquiries (English and Spanish)

### DMV Queue
- **ARN**: `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/73487929-0309-4903-8948-9d994849d62b`
- **Resource ID**: `73487929-0309-4903-8948-9d994849d62b`
- **Variable Name**: `DMVQueue`
- **Usage**: Queue for DMV-related citation inquiries

### Harris & Harris Queue
- **ARN**: `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/8795ba1f-1df2-4379-a2fa-f3edf983aa31`
- **Resource ID**: `8795ba1f-1df2-4379-a2fa-f3edf983aa31`
- **Variable Name**: `HarrisQueue`
- **Usage**: Queue for Haris and Haris inquiries

### Other Queue
- **ARN**: `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/7b993cac-2ac1-47ed-a200-df268b515d7c`
- **Resource ID**: `7b993cac-2ac1-47ed-a200-df268b515d7c`
- **Variable Name**: `OtherQueue`
- **Usage**: Queue for other general inquiries

---

## 3. Contact Flows (1 resource)

### OCFO Customer Queue Contact Flow
- **ARN**: `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/contact-flow/90e43bb1-6616-4230-ab74-9215e4fe8011`
- **Resource ID**: `90e43bb1-6616-4230-ab74-9215e4fe8011`
- **Variable Name**: `OCFOCustomerQueue`
- **Usage**: Used as Event Hook for customer queue callbacks

---

## 4. Flow Modules (2 resources)

### Broadcast Module
- **ARN**: `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/flow-module/41a60df2-de61-4413-a2b8-cac624966270`
- **Resource ID**: `41a60df2-de61-4413-a2b8-cac624966270`
- **Variable Name**: `BroadcastModule`
- **Usage**: Invoked after greeting message to display broadcast announcements

### Emergency Weather Module
- **ARN**: `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/flow-module/7dab7330-21c1-4e20-994f-bb48bbdd3316`
- **Resource ID**: `7dab7330-21c1-4e20-994f-bb48bbdd3316`
- **Variable Name**: `EmergencyWeatherModule`
- **Usage**: Invoked when hours of operation check returns False (during business hours)

---

## 5. Lex Bots (3 resources)

### FAQ Bot (Lex V2)
- **ARN**: `arn:aws:lex:us-west-2:648867426675:bot-alias/47RGPFICWG/QJ3ZE2YYKV`
- **Bot Alias ID**: `47RGPFICWG`
- **Bot Locale ID**: `QJ3ZE2YYKV`
- **Bot Name**: FAQBot
- **Alias Name**: dev
- **Usage**: Handles FAQ interactions after Lambda function retrieves content
- **Note**: Used in both English and Spanish flows

### Main Menu Bot - English (Lex V2)
- **ARN**: `arn:aws:lex:us-west-2:648867426675:bot-alias/00XJ0SQDIM/NTOMK17ZY1`
- **Bot Alias ID**: `00XJ0SQDIM`
- **Bot Locale ID**: `NTOMK17ZY1`
- **Variable Name**: `MainMenuBotEnglish`
- **Usage**: Handles main menu selections in English
- **Intents Supported**:
  - CarBootIntent (Option 1)
  - HarisAndHarisIntent (Option 2)
  - DMVIntent (Option 3)
  - OtherIntent (Option 4)
  - FAQ (Option 5)
  - RepeatMenu (Option 6)
- **Session Attributes**:
  - `x-amz-lex:dtmf:end-timeout-ms:*:*`: 3000ms
  - `x-amz-lex:audio:end-timeout-ms:*:*`: 3000ms

### Main Menu Bot - Spanish (Lex V2)
- **ARN**: `arn:aws:lex:us-west-2:648867426675:bot-alias/00XJ0SQDIM/OMUBGBAB0S`
- **Bot Alias ID**: `00XJ0SQDIM`
- **Bot Locale ID**: `OMUBGBAB0S`
- **Variable Name**: `MainMenuBotSpanish`
- **Usage**: Handles main menu selections in Spanish
- **Intents Supported**:
  - CarBootIntent (Option 1)
  - HarisAndHarisIntent (Option 2)
  - DMVIntent (Option 3)
  - OtherIntent (Option 4)
  - FAQ (Option 5)
  - RepeatMenu (Option 6)
- **Session Attributes**:
  - `x-amz-lex:dtmf:end-timeout-ms:*:*`: 3000ms
  - `x-amz-lex:audio:end-timeout-ms:*:*`: 3000ms

---

## 6. Lambda Functions (1 resource)

### FAQ Content Retrieval Function
- **ARN**: `arn:aws:lambda:us-west-2:648867426675:function:dc-ocfo-faq-content-retrieval-function`
- **Function Name**: `dc-ocfo-faq-content-retrieval-function`
- **Usage**: Retrieves FAQ content filtered by LOB (Line of Business) tag
- **Invocation Type**: SYNCHRONOUS
- **Timeout**: 8 seconds
- **Tag Filter**: 
  - Key: `LOB`
  - Value: `CCU`
- **Response Type**: JSON
- **Usage**: Called before FAQ Bot interaction to retrieve relevant content

---

## 7. Amazon Connect Wisdom (1 resource)

### FAQ Wisdom Assistant
- **ARN**: `arn:aws:wisdom:us-west-2:648867426675:assistant/cbff5dd7-cdbe-4dbd-809c-51c71dc1599d`
- **Assistant ID**: `cbff5dd7-cdbe-4dbd-809c-51c71dc1599d`
- **Usage**: Provides FAQ functionality using Amazon Connect Wisdom
- **Language Support**: English and Spanish
- **Usage**: Creates Wisdom session for FAQ interactions after Lambda function retrieves content

---

## Summary

### Total Resources Required:
- **Operating Hours**: 1
- **Queues**: 4
- **Contact Flows**: 1
- **Flow Modules**: 2
- **Lex Bots**: 3
- **Lambda Functions**: 1
- **Wisdom Assistants**: 1
- **Total**: 13 resources

### Resource Types Breakdown:
- AWS Connect Resources: 8
- AWS Lex Resources: 3
- AWS Lambda Resources: 1
- AWS Wisdom Resources: 1

---

## Additional Configuration Notes

### Contact Attributes Used:
- `referenceNumber` - Stored from customer input for various inquiry types
- `Language` - Set to "Spanish" for Spanish language flow
- `OCFO_Breadcrumb` - Breadcrumb tracking
- `OCFO_ContactFlowName` - Contact flow name tracking (set to "OCFO_CCU_Flow")
- `ALIAS` - Set to "CCU"

### Flow Features:
- **Recording**: Enabled for Agent and Customer, IVR recording enabled
- **Analytics**: 
  - Post-contact voice analytics
  - Post-contact summaries
  - Sentiment analysis enabled
- **Languages**: 
  - English (en-US) - Primary
  - Spanish (es-US) - Secondary
- **Text-to-Speech Voices**:
  - English: Joanna
  - Spanish: Lupe
- **Flow Logging**: Enabled

### Language Support:
The flow supports multi-language functionality:
- **Language Selection**: Press 1 for English, 2 for Spanish, 3 for all other languages
- **Separate Lex Bots**: Different Lex bots for English and Spanish menu interactions
- **Separate Wisdom Sessions**: Different FAQ sessions for English and Spanish

### Main Menu Options (English):
1. Car Boot/Tow (CarBootIntent)
2. Haris and Haris (HarisAndHarisIntent)
3. DMV (DMVIntent)
4. Other Queries (OtherIntent)
5. Frequently Asked Questions (FAQ)
6. Repeat Menu (RepeatMenu)

### Main Menu Options (Spanish):
1. Car Boot/Tow (CarBootIntent)
2. Haris and Haris (HarisAndHarisIntent)
3. DMV (DMVIntent)
4. Other Queries (OtherIntent)
5. Frequently Asked Questions (FAQ)
6. Repeat Menu (RepeatMenu)

### Dynamic References:
Most resources are referenced dynamically via contact attributes, allowing for environment-specific configuration without modifying the flow definition.

### Reference Number Collection:
- Collected for Car Boot, DMV, and Other inquiries
- Maximum length: 10 characters
- Input time limit: 5 seconds
- Interdigit timeout: 5 seconds

### Error Handling:
- Loop mechanism with 2 retry attempts for invalid menu selections
- Error messages in both English and Spanish
- Fallback to default queue for unmatched conditions

