# AWS Connect Customer Queue Flow - Required Resources

## Contact Flow Information
- **Flow Name**: OCFO-CCU-Customer-Queue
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

## Summary

### Total Resources Required:
- **Prompts**: 1
- **Total**: 1 resource

### Resource Types Breakdown:
- AWS Connect Prompts: 1

---

## Additional Configuration Notes

### Flow Features:
- **Callback Functionality**: 
  - Allows customers to request callback when agent is available
  - Collects callback phone number with validation
  - Callback mode: AgentFirst
  - Retry delay: 600 seconds
  - Initial call delay: 5 seconds
  - Maximum connection attempts: 1

### Hold Music & FAQ Messages:
- **Interrupt Frequency**: Every 120 seconds (2 minutes)
- **Messages Played**:
  1. ShortMusic.wav (hold music)
  2. FAQ about DMV Immobilization Act and vehicle boot/tow information
  3. ShortMusic.wav (hold music)
  4. Payment arrangement information (minimum balance $350, 25% down payment)
  5. ShortMusic.wav (hold music)
  6. Additional FAQ messages

### Contact Attributes Used:
- `prmCallbackConfrm` - Callback confirmation message
- `prmInvalidNum` - Invalid number error message
- `prmError` - General error message
- `prmCallback` - Callback option prompt message

### User Input:
- **Callback Number Collection**: 
  - Phone number validation (Local format, US country code)
  - Input time limit: 5 seconds
  - Interdigit timeout: 5 seconds
  - Validates for dialable numbers

### Flow Behavior:
- Plays hold music and FAQ messages iteratively
- Interrupts every 2 minutes to offer callback option
- Customer can press 1 for callback or 2 to remain in queue
- If callback requested, collects and validates phone number
- Creates callback contact with AgentFirst mode

