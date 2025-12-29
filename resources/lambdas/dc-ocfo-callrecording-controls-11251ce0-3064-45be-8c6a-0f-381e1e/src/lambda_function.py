import os
import json
import boto3
from botocore.exceptions import BotoCoreError, ClientError

connect = boto3.client('connect', region_name=os.getenv("REGION_ID"))
connect_instance_id = os.getenv("INSTANCE_ID")


def lambda_handler(event, context):
    print(json.dumps(event))
    status = 200
    message = "Success"

    try:
        operation = event["Details"]["Parameters"]["operation"]
        contact_id = event["Details"]["ContactData"]["RelatedContactId"]
        initial_contact_id = event["Details"]["Parameters"]["initialContactId"]
        voice_recording_track = event["Details"]["Parameters"].get("voiceRecordingTrack")

        if operation == "START":
            resp = start_contact_recording(connect_instance_id, contact_id, initial_contact_id, voice_recording_track)
            print(resp)
            # Enable Contact Lens for post-call analysis
            enable_contact_lens(connect_instance_id, contact_id)
        elif operation == "STOP":
            resp = stop_contact_recording(connect_instance_id, contact_id, initial_contact_id)
            print(resp)
        elif operation == "PAUSE":
            resp = suspend_contact_recording(connect_instance_id, contact_id, initial_contact_id)
            print(resp)
        elif operation == "RESUME":
            resp = resume_contact_recording(connect_instance_id, contact_id, initial_contact_id)
            print(resp)
        else:
            print("NO MATCH ON OPERATION")

    except (BotoCoreError, ClientError) as e:
        print(e)
        status = getattr(e.response['ResponseMetadata'], 'HTTPStatusCode', 500)
        message = str(e)
    except Exception as e:
        print(e)
        status = 500
        message = str(e)

    return build_response(status, message, operation)


def build_response(status, message, operation):
    response = {
        "statusCode": status,
        "message": message,
        "operation": operation
    }
    print(json.dumps(response))
    return response


def start_contact_recording(instance_id, contact_id, initial_contact_id, voice_recording_track):
    params = {
        "InstanceId": instance_id,
        "ContactId": contact_id,
        "InitialContactId": initial_contact_id,
        "VoiceRecordingConfiguration": {
            "VoiceRecordingTrack": voice_recording_track
        }
    }
    print(params)
    return connect.start_contact_recording(**params)


def enable_contact_lens(instance_id, contact_id):
    try:
        params = {
            "InstanceId": instance_id,
            "ContactId": contact_id,
            "RealtimeContactAnalysisSegments": [{
                "PostContactSummary": {
                    "Status": "ENABLED"
                }
            }]
        }
        return connect.start_contact_streaming(**params)
    except Exception as e:
        print(f"Contact Lens enablement failed: {e}")


def stop_contact_recording(instance_id, contact_id, initial_contact_id):
    params = {
        "InstanceId": instance_id,
        "ContactId": contact_id,
        "InitialContactId": initial_contact_id
    }
    print(params)
    return connect.stop_contact_recording(**params)


def suspend_contact_recording(instance_id, contact_id, initial_contact_id):
    params = {
        "InstanceId": instance_id,
        "ContactId": contact_id,
        "InitialContactId": initial_contact_id
    }
    print(params)
    return connect.suspend_contact_recording(**params)


def resume_contact_recording(instance_id, contact_id, initial_contact_id):
    params = {
        "InstanceId": instance_id,
        "ContactId": contact_id,
        "InitialContactId": initial_contact_id
    }
    print(params)
    return connect.resume_contact_recording(**params)