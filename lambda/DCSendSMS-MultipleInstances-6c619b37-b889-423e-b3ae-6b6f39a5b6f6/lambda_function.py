import json
import boto3
import os
from botocore.exceptions import ClientError

def lambda_handler(event, context):
    print("Event details:", event)
    client = boto3.client('pinpoint-sms-voice-v2', region_name='us-east-1')
    
    # Extract from Amazon Connect session attributes
    session_attributes = event['Details']['ContactData']['Attributes']
    phone_number = session_attributes['SMSNumber']
    message_body = session_attributes['sms_payload']
    
    try:
        response = client.send_text_message(
            DestinationPhoneNumber=phone_number,
            MessageBody=message_body,
            OriginationIdentity=os.environ['ORIGINATION_NUMBER']
        )
        
        return {
            'statusCode': 200,
            'body': json.dumps({
                'message': 'SMS sent successfully',
                'messageId': response['MessageId']
            })
        }
    except ClientError as e:
        return {
            'statusCode': 500,
            'body': json.dumps({
                'error': str(e)
            })
        }