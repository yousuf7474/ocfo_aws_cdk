# AWS Connect Contact Flow - Required Resources

## Contact Flow Information
- **Flow Name**: OCFO_OCIO_SD_SelfService_StatusCheck
- **Flow Type**: Contact Flow
- **Status**: Published
- **Version**: 2019-10-30
- **Description**: Self-service ticket status check flow

## AWS Account & Region
- **Account ID**: `648867426675`
- **Region**: `us-west-2`
- **Connect Instance ID**: `1db2c54e-ded6-4806-9dde-bb207f151025`

---

## 1. Queues (1 resource)

### Status Check Queue
- **ARN**: `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/queue/9336cd06-e052-4dbc-a205-f7ca3f49a0e9`
- **Resource ID**: `9336cd06-e052-4dbc-a205-f7ca3f49a0e9`
- **Display Name**: OCFO_SD_StatusCheck
- **Usage**: Queue for ticket status check inquiries when self-service fails or customer requests agent

---

## 2. Contact Flows (1 resource)

### OCFO Service Desk Customer Queue Contact Flow
- **ARN**: `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/contact-flow/5f9e2722-6f32-4d04-a99f-6120176803d8`
- **Resource ID**: `5f9e2722-6f32-4d04-a99f-6120176803d8`
- **Display Name**: OCFO-Service Desk_Customer-Queue
- **Usage**: Used as Event Hook for customer queue callbacks when transferring to agent

---

## 3. Lambda Functions (1 resource)

### Zendesk Ticket Status Check Lambda Function
- **ARN**: `arn:aws:lambda:us-west-2:648867426675:function:dc-ocfo-dev-zendesk-ticket-status-check-lambda`
- **Function Name**: `dc-ocfo-dev-zendesk-ticket-status-check-lambda`
- **Usage**: Retrieves ticket status from Zendesk system
- **Invocation Type**: SYNCHRONOUS
- **Timeout**: 8 seconds
- **Response Type**: STRING_MAP
- **Input Attributes**: 
  - `ticket_id`: Ticket number collected from customer
- **Output Attributes**:
  - `status`: Ticket status (e.g., "open", "pending", "solved", "unknown")
  - `isTicket`: Boolean indicating if ticket exists
  - `error`: Error message if ticket_id is missing

---

## Summary

### Total Resources Required:
- **Queues**: 1
- **Contact Flows**: 1
- **Lambda Functions**: 1
- **Total**: 3 resources

### Resource Types Breakdown:
- AWS Connect Resources: 2
- AWS Lambda Resources: 1

---

## Additional Configuration Notes

### Contact Attributes Used:
- `ticket_id` - Ticket number collected from customer input
- `status` - Ticket status returned from Lambda function
- `isTicket` - Boolean indicating if ticket exists
- `error` - Error message (e.g., "missing ticket_id", "unknown")
- `LoopCounter` - Tracks first retry attempt
- `LoopCounter2` - Tracks second retry attempt
- `LoopCounter3` - Tracks third retry attempt
- `OCFO_Breadcrumb` - Breadcrumb tracking
- `OCFO_ContactFlowName` - Contact flow name tracking

### Flow Features:
- **Recording**: Enabled for Agent and Customer, IVR recording enabled
- **Analytics**: 
  - Post-contact voice analytics
  - Post-contact summaries
  - Sentiment analysis enabled
- **Language**: English (en-US)
- **Text-to-Speech Voice**: Joanna
- **Flow Logging**: Enabled

### Ticket Number Collection:
- **Maximum Length**: 10 characters
- **Input Time Limit**: 5 seconds
- **Interdigit Timeout**: 5 seconds
- **Retry Logic**: 
  - 3 retry attempts with different error messages
  - Loop counters track retry attempts
  - After 3 failures, transfers to agent queue

### Flow Behavior:
1. Collects ticket number from customer
2. Checks for timeout (if customer input is "Timeout")
3. Calls Lambda function to check ticket status in Zendesk
4. Stores response attributes (status, isTicket, error)
5. Checks for errors:
   - If error = "missing ticket_id" → Ticket Not Found message
   - If status = "unknown" → Ticket Not Found message
   - Otherwise → Displays ticket status
6. Offers option to speak with agent (press 1)
7. Transfers to Status Check Queue if agent requested

### Error Handling:
- **Missing Ticket ID**: Displays "Ticket Not Found" message, allows retry or agent transfer
- **Unknown Status**: Displays "Ticket Not Found" message, allows retry or agent transfer
- **Timeout**: Handles timeout scenario and retries collection
- **Collection Failures**: After 3 attempts, transfers to agent queue

### Prompts Used:
- `prmCollectTicketNumber`: "Please provide your ticket number to check the status"
- `prmCollectTicketNumberRetry1`: "I didn't get that. Please say or enter your ticket number."
- `prmCollectTicketNumberRetry2`: "Sorry, I still didn't get a response. Please try again."
- `prmCollectTicketNumberError`: "I am having trouble collecting the ticket number. Let me transfer you to an agent."
- `prmTicketNotFound`: "I couldn't find a ticket with that number. Please say or enter it again, or say press 1 to speak with an agent"
- `prmTicketStatusMessage`: "Your ticket number {TICKET_ID} is currently in {STATUS} state."

### Integration:
- Integrates with Zendesk ticketing system via Lambda function
- Provides self-service ticket status checking
- Falls back to agent queue for complex issues or failures

