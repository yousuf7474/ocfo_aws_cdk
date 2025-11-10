# AWS Connect Contact Flow - Required Resources

## Contact Flow Information
- **Flow Name**: OCFO-OFT-Unclaimed-Property-Flow
- **Flow Type**: Contact Flow
- **Status**: PUBLISHED
- **Version**: 2019-10-30

## AWS Account & Region
- **Account ID**: `648867426675`
- **Region**: `us-west-2`
- **Connect Instance ID**: `1db2c54e-ded6-4806-9dde-bb207f151025`

---

## 1. Operating Hours (1 resource)

### OFT-Unclaimed Property Operating Hours
- **ARN**: `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/operating-hours/5833173c-bb16-4143-a250-48464d89120c`
- **Display Name**: OFT-Unclaimed Property
- **Resource ID**: `5833173c-bb16-4143-a250-48464d89120c`
- **Usage**: Used in `CheckHoursOfOperation` action to determine if the contact center is open

---

## 2. Queues (5 resources)

### Search Queue
- **ARN**: `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/ab35bee3-2e50-4120-ae1b-1b9d2c2e0eff`
- **Resource ID**: `ab35bee3-2e50-4120-ae1b-1b9d2c2e0eff`
- **Variable Name**: `SearchQueue`
- **Usage**: Default queue for unclaimed property search inquiries

### Claims Property Queue
- **ARN**: `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/a2b18e0b-aa93-4f4f-84cd-584669928683`
- **Resource ID**: `a2b18e0b-aa93-4f4f-84cd-584669928683`
- **Variable Name**: `ClaimsPropertyQueue`
- **Usage**: Queue for claims property inquiries and letter ID routing

### Holder Report Queue
- **ARN**: `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/c5cee1ed-9692-476e-8a3d-5053978c3822`
- **Resource ID**: `c5cee1ed-9692-476e-8a3d-5053978c3822`
- **Variable Name**: `HolderReportQueue`
- **Usage**: Queue for holder report inquiries

### Audit Letter Queue
- **ARN**: `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/f115e198-eb8e-425e-9e25-e0f023679326`
- **Resource ID**: `f115e198-eb8e-425e-9e25-e0f023679326`
- **Variable Name**: `AuditLetterQueue`
- **Usage**: Queue for audit letter inquiries

### Other Letters Queue
- **ARN**: `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/9c0d2d86-f986-44e4-976b-b7fd0553f66a`
- **Resource ID**: `9c0d2d86-f986-44e4-976b-b7fd0553f66a`
- **Variable Name**: `OtherLettersQueue`
- **Usage**: Queue for other letter inquiries (option 5 in sub-menu)

---

## 3. Contact Flows (2 resources)

### OCFO Customer Queue Contact Flow
- **ARN**: `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/contact-flow/a544fe98-c7a5-4db1-b8bb-7917f9ee50b1`
- **Resource ID**: `a544fe98-c7a5-4db1-b8bb-7917f9ee50b1`
- **Variable Name**: `OCFOCustomerQueue`
- **Usage**: Used as Event Hook for customer queue callbacks

### Survey Flow
- **ARN**: `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/contact-flow/445840ca-a602-445e-9f37-0077dacf2733`
- **Resource ID**: `445840ca-a602-445e-9f37-0077dacf2733`
- **Variable Name**: `SurveyFlow`
- **Usage**: Post-contact survey flow invoked via Event Hook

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

### Menu Selection Lex Bot (V2)
- **ARN**: `arn:aws:lex:us-west-2:648867426675:bot-alias/GMDZOTMTJI/W2PGSZTMBW`
- **Bot Alias ID**: `GMDZOTMTJI`
- **Bot Locale ID**: `W2PGSZTMBW`
- **Variable Name**: `MenuSelectionLexBot`
- **Usage**: Handles menu selections for:
  - Main Menu (4 options)
  - Search Sub-Menu (2 options)
  - Claims Sub-Menu (2 options)
  - Letters Sub-Menu (5 options)
- **Session Attributes**:
  - `x-amz-lex:dtmf:end-timeout-ms:*:*`: 3000ms
  - `x-amz-lex:audio:end-timeout-ms:*:*`: 3000ms

---

## Summary

### Total Resources Required:
- **Operating Hours**: 1
- **Queues**: 5
- **Contact Flows**: 2
- **Flow Modules**: 2
- **Lex Bots**: 1
- **Total**: 11 resources

### Resource Types Breakdown:
- AWS Connect Resources: 10
- AWS Lex Resources: 1

---

## Additional Configuration Notes

### Contact Attributes Used:
- `ClaimId` - Stored from customer input for claims property
- `ClaimsLetterId` - Stored from customer input for claims letters
- `HolderReportLetterId` - Stored from customer input for holder report letters
- `AuditLetterId` - Stored from customer input for audit letters
- `OCFO_Breadcrumb` - Breadcrumb tracking
- `OCFO_ContactFlowName` - Contact flow name tracking

### Flow Features:
- **Recording**: Enabled for Agent and Customer, IVR recording enabled
- **Analytics**: 
  - Real-time voice analytics
  - Post-contact summaries
  - Sentiment analysis enabled
- **Language**: English (en-US)
- **Flow Logging**: Enabled

### Dynamic References:
Most resources are referenced dynamically via contact attributes, allowing for environment-specific configuration without modifying the flow definition.

