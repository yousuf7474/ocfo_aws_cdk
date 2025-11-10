# AWS Connect Customer Queue Flow - Required Resources

## Contact Flow Information
- **Flow Name**: OCFO-Service Desk-Customer-Queue
- **Flow Type**: Customer Queue Flow
- **Status**: PUBLISHED
- **Version**: 2019-10-30
- **Description**: when a customer is waiting in queue.

## AWS Account & Region
- **Account ID**: `648867426675`
- **Region**: `us-west-2`
- **Connect Instance ID**: `1db2c54e-ded6-4806-9dde-bb207f151025`

---

## 1. Prompts (1 resource)

### ShortMusic.wav Prompt
- **ARN**: `arn:aws:connect:us-west-2:648867426675:instance/1db2c54e-ded6-4806-9dde-bb207f151025/prompt/4b363246-983d-43b0-a9f0-3164c3898abf`
- **Resource ID**: `4b363246-983d-43b0-a9f0-3164c3898abf`
- **Display Name**: ShortMusic.wav
- **Type**: Prompt (Audio)
- **Usage**: Used as hold music during queue wait time, played iteratively with FAQ messages

---

## 2. Lex Bots (1 resource - Dynamic Reference)

### Callback Lex Bot (Lex V2)
- **Variable Name**: `CallbackLexBot`
- **Usage**: Handles callback menu selection
- **Session Attributes**:
  - `x-amz-lex:dtmf:end-timeout-ms:*:*`: 3000ms
  - `x-amz-lex:audio:end-timeout-ms:*:*`: 3000ms
- **Intents Supported**:
  - `option1` - Request callback
  - `option2` - Remain in queue
- **Note**: ARN is referenced dynamically via `$.Attributes.CallbackLexBot` attribute

---

## Summary

### Total Resources Required:
- **Prompts**: 1
- **Lex Bots**: 1 (dynamically referenced)
- **Total**: 2 resources (1 direct, 1 dynamic)

### Resource Types Breakdown:
- AWS Connect Prompts: 1
- AWS Lex Resources: 1 (dynamic)

---

## Additional Configuration Notes

### Flow Features:
- **Callback Functionality**: 
  - Allows customers to request callback when agent is available
  - Collects callback phone number with validation
  - Callback mode: AgentFirst
  - Retry delay: 600 seconds (10 minutes)
  - Initial call delay: 5 seconds
  - Maximum connection attempts: 1

### Hold Music & FAQ Messages:
- **Interrupt Frequency**: Every 120 seconds (2 minutes)
- **Messages Played** (in order):
  1. ShortMusic.wav (hold music)
  2. Service Desk contact information:
     - Self Service Portal: dc84.zendesk.com/hc/en-us/requests/new
     - Email: OCFO IT ServiceDesk@dc.gov
     - Phone: 202.442.7000
  3. ShortMusic.wav (hold music)
  4. Service Desk hours: Monday through Friday, 7:30 a.m. to 5:30 p.m. EST, excluding District holidays
  5. ShortMusic.wav (hold music)
  6. Security awareness message about phishing emails
  7. ShortMusic.wav (hold music)
  8. Password expiration reminder (OCFO domain password expires every 60 days)

### Contact Attributes Used:
- `prmCallbackConfrm` - Callback confirmation message
- `prmInvalidNum` - Invalid number error message
- `prmError` - General error message
- `prmCallback` - Callback option prompt message
- `CallbackLexBot` - Lex bot ARN for callback menu (dynamic)

### User Input:
- **Callback Number Collection**: 
  - Phone number validation (Local format, US country code)
  - Input time limit: 5 seconds
  - Interdigit timeout: 5 seconds
  - Validates for dialable numbers
  - Stores input for callback creation

### Flow Behavior:
1. Sets up prompts and attributes
2. Plays hold music and FAQ messages iteratively
3. Interrupts every 2 minutes to offer callback option via Lex bot
4. Customer can press/say 1 for callback or 2 to remain in queue
5. If callback requested (option1):
   - Collects callback phone number
   - Validates phone number
   - Updates callback number
   - Confirms callback setup
   - Creates callback contact
6. If remain in queue (option2) or no input:
   - Ends flow execution (continues waiting in queue)

### Error Handling:
- **Invalid Callback Number**: Displays error message and retries collection
- **Callback Number Not Dialable**: Displays error message and retries collection
- **General Errors**: Displays error message and disconnects

### Lex Bot Integration:
- Uses Lex V2 bot for natural language understanding of callback menu selection
- Supports both DTMF (keypad) and voice input
- Handles "option1" (callback) and "option2" (remain in queue) intents

