# AWS Connect Customer Queue Flow - Required Resources

## Contact Flow Information
- **Flow Name**: OCFO-OFT-Unclaimed-Property-Customer-Queue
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
- **Usage**: Used as hold music during queue wait time, played iteratively with FAQ messages about unclaimed property

---

## 2. Lex Bots (1 resource)

### Menu Selection Lex Bot (V2)
- **ARN**: `arn:aws:lex:us-west-2:648867426675:bot-alias/GMDZOTMTJI/W2PGSZTMBW`
- **Bot Alias ID**: `GMDZOTMTJI`
- **Bot Locale ID**: `W2PGSZTMBW`
- **Variable Name**: `MenuSelectionLexBot`
- **Usage**: Handles callback menu selection (same bot used in main flow)
- **Intents Supported**:
  - `option1` - Request callback when agent is available
  - `option2` - Remain in queue
- **Session Attributes**:
  - `x-amz-lex:dtmf:end-timeout-ms:*:*`: 3000ms
  - `x-amz-lex:audio:end-timeout-ms:*:*`: 3000ms

---

## Summary

### Total Resources Required:
- **Prompts**: 1
- **Lex Bots**: 1
- **Total**: 2 resources

### Resource Types Breakdown:
- AWS Connect Prompts: 1
- AWS Lex Resources: 1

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
  2. Information about Unclaimed Property:
     - Unclaimed Property is mostly money
     - Financial institutions, insurance companies and corporations must report bank accounts, contents of safe deposit boxes, wages, insurance benefits, security deposits, stock dividends and other funds to the District of Columbia if they remain unclaimed for three years or more
     - Unclaimed property does not include real estate, boats, or cars
  3. ShortMusic.wav (hold music)
  4. Website information:
     - You can search, file, and upload all claims through our State website at: unclaimedproperty.dc.gov
  5. ShortMusic.wav (hold music)
  6. Deadline information:
     - There is no deadline to claim unclaimed property. You can claim the funds any time.

### Contact Attributes Used:
- `MenuSelectionLexBot` - Lex bot ARN for callback menu selection
- `prmCallback` - Callback option prompt message
- `prmCallbackConfrm` - Callback confirmation message
- `prmInvalidNum` - Invalid number error message
- `prmError` - General error message

### User Input:
- **Callback Number Collection**: 
  - Phone number validation (Local format, US country code)
  - Input time limit: 5 seconds
  - Interdigit timeout: 5 seconds
  - Validates for dialable numbers
  - Stores input for callback creation

### Flow Behavior:
1. Sets up Lex bot and prompt attributes
2. Plays hold music and FAQ messages iteratively about unclaimed property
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
- Uses same Menu Selection Lex Bot as main flow (GMDZOTMTJI/W2PGSZTMBW)
- Supports both DTMF (keypad) and voice input
- Handles "option1" (callback) and "option2" (remain in queue) intents
- Natural language understanding for menu selection

### FAQ Content:
The flow provides educational information about:
- What unclaimed property is (mostly money)
- Who reports unclaimed property (financial institutions, insurance companies, corporations)
- Types of unclaimed property (bank accounts, safe deposit boxes, wages, insurance benefits, security deposits, stock dividends)
- What is NOT unclaimed property (real estate, boats, cars)
- How to claim (website: unclaimedproperty.dc.gov)
- Claim deadline (no deadline - can claim anytime)

