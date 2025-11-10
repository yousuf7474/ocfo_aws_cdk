# AWS Connect Contact Flow - Required Resources

## Contact Flow Information
- **Flow Name**: OCFO_OCIO_Service Desk_Flow
- **Flow Type**: Contact Flow
- **Status**: Published
- **Version**: 2019-10-30

## AWS Account & Region
- **Account ID**: `648867426675`
- **Region**: `us-west-2`
- **Connect Instance ID**: `1db2c54e-ded6-4806-9dde-bb207f151025`

---

## 1. Operating Hours (1 resource)

### Service Desk Operating Hours
- **ARN**: `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/operating-hours/abb170c0-dde8-46bd-8349-1be9205752f8`
- **Resource ID**: `abb170c0-dde8-46bd-8349-1be9205752f8`
- **Display Name**: Service Desk
- **Usage**: Used in `CheckHoursOfOperation` action to determine if the contact center is open
- **Business Hours**: Monday to Friday, 8 AM to 5 PM

---

## 2. Queues (5 resources)

### Application Request Queue
- **ARN**: `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/f87f6aba-7775-409e-ac3c-3941d8cd458c`
- **Resource ID**: `f87f6aba-7775-409e-ac3c-3941d8cd458c`
- **Variable Name**: `OCFO_SD_ApplicationRequest`
- **Display Name**: OCFO_SD_ApplicationRequest
- **Usage**: Queue for application request inquiries

### Equipment Request Queue
- **ARN**: `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/2c8bb91b-3345-4586-b3a9-7051eb44d24d`
- **Resource ID**: `2c8bb91b-3345-4586-b3a9-7051eb44d24d`
- **Variable Name**: `OCFO_SD_EquipmentRequest`
- **Display Name**: OCFO_SD_EquipmentRequest
- **Usage**: Queue for equipment request inquiries

### Other Requests Queue
- **ARN**: `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/81a3fd0b-a932-4ea9-909e-e5105052e115`
- **Resource ID**: `81a3fd0b-a932-4ea9-909e-e5105052e115`
- **Variable Name**: `OCFO_SD_OtherRequests`
- **Display Name**: OCFO_SD_OtherRequests
- **Usage**: Queue for other general IT service desk inquiries

### VIP Queue
- **ARN**: `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/fcef8b6a-2b56-440a-af39-e6e24aec0bee`
- **Resource ID**: `fcef8b6a-2b56-440a-af39-e6e24aec0bee`
- **Variable Name**: `OCFO_SD_VIPQueue`
- **Display Name**: OCFO_SD_VIPQueue
- **Usage**: Queue for VIP customers (determined via Lambda function)

### VPN Query Queue
- **ARN**: `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/0b04380b-1e3b-4861-b509-6b1b4bc2997f`
- **Resource ID**: `0b04380b-1e3b-4861-b509-6b1b4bc2997f`
- **Variable Name**: `OCFO_SD_VPNQuery`
- **Display Name**: OCFO_SD_VPNQuery
- **Usage**: Queue for VPN-related inquiries

---

## 3. Contact Flows (2 resources)

### OCFO Service Desk Customer Queue Contact Flow
- **ARN**: `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/contact-flow/5f9e2722-6f32-4d04-a99f-6120176803d8`
- **Resource ID**: `5f9e2722-6f32-4d04-a99f-6120176803d8`
- **Variable Name**: `OCFOSDCustomerQueue`
- **Display Name**: OCFO-Service Desk_Customer-Queue
- **Usage**: Used as Event Hook for customer queue callbacks

### Self Service Status Check Flow
- **ARN**: `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/contact-flow/507ff117-48cb-4617-8d82-f238dcb308c5`
- **Resource ID**: `507ff117-48cb-4617-8d82-f238dcb308c5`
- **Display Name**: OCFO_OCIO_SD_SelfService_StatusCheck
- **Usage**: Transferred to for ticket status check self-service functionality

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
- **Usage**: Invoked when hours of operation check returns True (during business hours)

---

## 5. Lex Bot (1 resource)

### Main Menu Bot (Lex V2)
- **ARN**: `arn:aws:lex:us-west-2:648867426675:bot-alias/FVQ3ZTNMMO/YFQUZQ3VCV`
- **Bot Alias ID**: `FVQ3ZTNMMO`
- **Bot Locale ID**: `YFQUZQ3VCV`
- **Variable Name**: `MainMenuBot`
- **Usage**: Handles main menu selections for IT Service Desk
- **Intents Supported**:
  - PasswordReset
  - EquipmentRequest
  - VPNQuery
  - StatusCheck
  - ApplicationRequest
  - OtherRequest
- **Session Attributes**:
  - `x-amz-lex:dtmf:end-timeout-ms:*:*`: 3000ms
  - `x-amz-lex:audio:end-timeout-ms:*:*`: 3000ms

---

## 6. Lambda Functions (1 resource)

### VIP Check Lambda Function
- **ARN**: `arn:aws:lambda:us-west-2:648867426675:function:dc-ocfo-dev-vip-check-lambda`
- **Function Name**: `dc-ocfo-dev-vip-check-lambda`
- **Usage**: Checks if caller is a VIP customer based on phone number
- **Invocation Type**: SYNCHRONOUS
- **Timeout**: 8 seconds
- **Response Type**: STRING_MAP
- **Input Attributes**: 
  - `PHONE`: Customer phone number
  - `LOB`: Line of Business (set to "SD")
- **Output Attributes**:
  - `isVIP`: Boolean indicating VIP status

---

## Summary

### Total Resources Required:
- **Operating Hours**: 1
- **Queues**: 5
- **Contact Flows**: 2
- **Flow Modules**: 2
- **Lex Bots**: 1
- **Lambda Functions**: 1
- **Total**: 12 resources

### Resource Types Breakdown:
- AWS Connect Resources: 10
- AWS Lex Resources: 1
- AWS Lambda Resources: 1

---

## Additional Configuration Notes

### Contact Attributes Used:
- `PHONE` - Customer phone number (from CustomerEndpoint.Address)
- `LOB` - Line of Business (set to "SD")
- `isVIP` - VIP status from Lambda function
- `OCFO_Breadcrumb` - Breadcrumb tracking
- `OCFO_ContactFlowName` - Contact flow name tracking (set to "OCFO_ServiceDesk_Flow")
- `ALIAS` - Set to "SD"

### Flow Features:
- **Recording**: Enabled for Agent and Customer, IVR recording enabled
- **Analytics**: 
  - Real-time voice analytics
  - Post-contact summaries
  - Sentiment analysis enabled
- **Language**: English (en-US)
- **Text-to-Speech Voice**: Joanna
- **Flow Logging**: Enabled

### VIP Functionality:
- VIP check performed via Lambda function using caller's phone number
- VIP customers can choose Self Service menu or go directly to agent
- VIP queue available for routing

### Main Menu Options:
1. Password Reset (PasswordReset)
2. Equipment Request (EquipmentRequest)
3. VPN Query (VPNQuery)
4. Status Check (StatusCheck) - Transfers to Self Service flow
5. Application Request (ApplicationRequest)
6. Other Request (OtherRequest)

### User Authentication:
- Multiple "User Authentication Block" placeholders noted in flow
- These blocks are placeholders for future authentication implementation
- Currently display "User Authentication" message and continue to queue routing

### Self Service Flow:
- Status Check option transfers to dedicated self-service flow
- Self Service option available for VIP customers
- Uses Lex bot for menu selection

### Dynamic References:
Most resources are referenced dynamically via contact attributes, allowing for environment-specific configuration without modifying the flow definition.

