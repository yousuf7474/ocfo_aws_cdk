import json
import re

def lambda_handler(event, context):
    """
    Lex V2 codehook to validate phone number slot (10 digits only)
    """
    print(f"Event received: {json.dumps(event)}")
    
    # Get slot value (Lex V2 structure)
    phone_number = event['sessionState']['intent']['slots']['RequestCallbackNumber']['value']['interpretedValue'] if event['sessionState']['intent']['slots']['RequestCallbackNumber'] else None
    print(f"Phone number received: {phone_number}")
    
    # If slot is empty, let Lex handle it
    if not phone_number:
        return {
            'sessionState': {
                'dialogAction': {
                    'type': 'Delegate'
                },
                'intent': event['sessionState']['intent']
            }
        }
    
    # Remove non-digits and validate length
    digits_only = re.sub(r'\D', '', phone_number)
    
    if len(digits_only) != 10:
        return {
            'sessionState': {
                'dialogAction': {
                    'type': 'ElicitSlot',
                    'slotToElicit': 'RequestCallbackNumber'
                },
                'intent': event['sessionState']['intent']
            },
            'messages': [{
                'contentType': 'PlainText',
                'content': 'Please provide a valid 10-digit phone number.'
            }]
        }
    
    # Valid phone number - delegate back to Lex
    return {
        'sessionState': {
            'dialogAction': {
                'type': 'Delegate'
            },
            'intent': event['sessionState']['intent']
        }
    }