import logging
from typing import Any, Dict

import boto3


LOGGER = logging.getLogger(__name__)
LOGGER.setLevel(logging.INFO)

iam = boto3.client("iam")


def _normalize_description(description: str | None) -> str | None:
    if not description:
        return None
    # IAM role descriptions are limited to 1000 characters
    return description[:1000]


def _ensure_service_linked_role(props: Dict[str, Any]) -> Dict[str, Any]:
    role_name = props["RoleName"]
    service_name = props["ServiceName"]
    custom_suffix = props.get("CustomSuffix")
    description = _normalize_description(props.get("Description"))

    try:
        response = iam.get_role(RoleName=role_name)
        role = response["Role"]
        LOGGER.info("Found existing service-linked role %s", role_name)
        if description and role.get("Description") != description:
            iam.update_role_description(RoleName=role_name, Description=description)
            role["Description"] = description
        return role
    except iam.exceptions.NoSuchEntityException:
        LOGGER.info("Service-linked role %s does not exist. Creating.", role_name)
    except iam.exceptions.InvalidInputException as exc:
        # Some AWS partitions return InvalidInputException when the role already exists.
        if "has already been created" in str(exc):
            response = iam.get_role(RoleName=role_name)
            return response["Role"]
        raise

    create_params: Dict[str, Any] = {"AWSServiceName": service_name}
    if custom_suffix:
        create_params["CustomSuffix"] = custom_suffix
    if description:
        create_params["Description"] = description

    response = iam.create_service_linked_role(**create_params)
    return response["Role"]


def handler(event: Dict[str, Any], _context: Any) -> Dict[str, Any]:
    request_type = event["RequestType"]
    props = event.get("ResourceProperties", {})
    role_name = props.get("RoleName")
    physical_id = event.get("PhysicalResourceId") or role_name or "AmazonConnectSlr"

    if request_type in ("Create", "Update"):
        role = _ensure_service_linked_role(props)
        return {
            "PhysicalResourceId": role["RoleName"],
            "Data": {
                "RoleArn": role.get("Arn"),
                "RoleName": role.get("RoleName"),
            },
        }

    # Delete is a no-op; the SLR is retained for reuse.
    role_arn = None
    if role_name:
        try:
            response = iam.get_role(RoleName=role_name)
            role_arn = response["Role"]["Arn"]
        except iam.exceptions.NoSuchEntityException:
            role_arn = None

    return {
        "PhysicalResourceId": physical_id,
        "Data": {
            "RoleArn": role_arn,
            "RoleName": role_name,
        },
    }

