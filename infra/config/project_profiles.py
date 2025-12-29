from __future__ import annotations

from dataclasses import dataclass, field
from typing import FrozenSet, Mapping


@dataclass(frozen=True)
class FlowFeatureSet:
    """Flags describing which logical flow families should be deployed for a project."""

    include_ccu: bool = False
    include_ccu_customer_queue: bool = False
    include_oft: bool = False
    include_oft_customer_queue: bool = False
    include_service_desk: bool = False
    dependency_flows: FrozenSet[str] = field(default_factory=frozenset)
    extra_flow_whitelist: FrozenSet[str] = field(default_factory=frozenset)


@dataclass(frozen=True)
class ProjectProfile:
    """Complete deployment profile for a logical project (ofos, oft, ocio)."""

    project_name: str
    flow_features: FlowFeatureSet
    queue_whitelist: FrozenSet[str]
    hours_whitelist: FrozenSet[str]
    lex_alias_whitelist: FrozenSet[str]
    lambda_whitelist: FrozenSet[str]
    description: str = ""


CORE_LAMBDAS = frozenset(
    {
        "faq-content-retrieval-function",
        "ocfo-prompts-lambda",
        # Commonly shared lambdas across all profiles
        "queue-wait-time-minutes",  # dc-ocfo-queue-wait-time-minutes base name
        "dc-ocfo-queue-wait-time-minutes",
        "callrecording-controls",  # dc-ocfo-callrecording-controls base name
    }
)

SHARED_SMS_LAMBDAS = frozenset({"DCSendSMS-MultipleInstances"})


PROJECT_PROFILES: Mapping[str, ProjectProfile] = {
    "ofos.aws": ProjectProfile(
        project_name="ofos.aws",
        description="DIFS workload (OCFO Office of Finance and Operations Support)",
        flow_features=FlowFeatureSet(
            dependency_flows=frozenset(
                {
                    "OCFO-Agent-Whisper-Flow",
                    "OCFO-DIFS-Customer-Queue",
                }
            ),
            extra_flow_whitelist=frozenset(
                {
                    # All flows from resources/connect/instances/ofos-aws-test/flows/
                    "OFOS-DIFS-Main-Flow",
                    "OFOS-DIFS-Survey-Flow",
                    "OFOS-DIFS-Agent-Whisper-Flow",
                    # Note: OCFO-InQueue-Flow is handled by InQueueFlowStack
                }
            ),
        ),
        queue_whitelist=frozenset({"DIFSGeneralQueue", "DIFS_CallbackQueue", "BasicQueue"}),
        hours_whitelist=frozenset({"ccu", "ccu_callback", "difs", "difs_callback"}),
        lex_alias_whitelist=frozenset({
            # OFOS-DIFS Lex bots (domain-specific)
            "lex_ofos_difs_menu",
            "lex_ofos_difs_faq",
            "lex_ofos_difs_callback",
            "lex_ofos_difs_survey",
            "lex_ofos_difs_sms",
        }),
        lambda_whitelist=CORE_LAMBDAS | SHARED_SMS_LAMBDAS | frozenset({
            "connect-qic-dynamic-agent",
            "phone-number-validation",
            "phone-number-validation-sms",
            # OFOS-specific lambdas
            "OFOS-DIFS-phone-number-validation-Callback",
            "OFOS-DIFS-phone-number-validation-SMS",
        }),
    ),
    "oft.aws": ProjectProfile(
        project_name="oft.aws",
        description="OFT + CCU workloads (Unclaimed Property and Central Collection Unit)",
        flow_features=FlowFeatureSet(
            include_ccu=True,
            include_ccu_customer_queue=True,
            include_oft=True,
            include_oft_customer_queue=True,
            dependency_flows=frozenset(
                {
                    "OCFO-Agent-Whisper-Flow",
                    "OCFO-CCU-ReferenceNumber-Popup-Flow",
                    "OCFO-OFT-Unclaimed-Property-Letter-ID-Popup-Flow",
                }
            ),
            extra_flow_whitelist=frozenset(
                {
                    # All flows from resources/connect/instances/oft-aws-test/flows/
                    "OFT-CCU-Outbound-Flow",
                    "OFT-Uproperty-Outbound-Flow",
                    "OFT-CCU-Customer-Queue-Flow",
                    "OFT-UProperty-Customer-Queue-Flow",
                    "OFT-CCU-Main-Flow",
                    "OFT-CCU-Dispostion-Popup-Flow",
                    "OFT-CCU-Survey-Flow",
                    "OFT-UProperty-Survey-Flow",
                    "OFT-UProperty-Letter-ID-Popup-Flow",
                    "OFT-CCU-ReferenceNumber-Popup-Flow",
                    "OFT-CCU-Agent-Whisper-Flow",
                    "OFT-UProperty-Agent-Whisper-Flow",
                    # Note: OCFO-InQueue-Flow is handled by InQueueFlowStack
                    # Note: OFT-UProperty-Customer-Queue-Flow-testing.json is excluded (testing file)
                }
            ),
        ),
        queue_whitelist=frozenset(
            {
                "CarBootQueue",
                "DMVQueue",
                "OtherQueue",
                "SearchQueue",
                "ClaimsPropertyQueue",
                "HolderReportQueue",
                "AuditLetterQueue",
                "OtherLettersQueue",
                "OFT_UnclaimedProperty_CallbackQueue",
                "BasicQueue",
            }
        ),
        hours_whitelist=frozenset({"ccu", "ccu_callback", "oft", "oft_callback"}),
        lex_alias_whitelist=frozenset(
            {
                # OFT-CCU Lex bots (domain-specific)
                "lex_oft_ccu_faq",
                "lex_oft_ccu_reference_number",
                "lex_oft_ccu_language",
                "lex_oft_ccu_menu",
                "lex_oft_ccu_callback",
                "lex_oft_ccu_survey",
                # OFT-UProperty Lex bots (domain-specific)
                "lex_oft_uproperty_menu",
                "lex_oft_uproperty_letters_submenu",
                "lex_oft_uproperty_getletterid",
                "lex_oft_uproperty_callback",
                "lex_oft_uproperty_survey",
                "lex_oft_uproperty_sms",
                "lex_oft_uproperty_sms_agent",
            }
        ),
        lambda_whitelist=CORE_LAMBDAS
        | SHARED_SMS_LAMBDAS
        | frozenset(
            {
                "connect-qic-dynamic-agent",
                "dc-ocfo-callrecording-controls",
                "dc-ocfo-callrecording-controls-11251ce0-3064-45be-8c6a-0f-381e1e",
                "phone-number-validation",
                "phone-number-validation-sms",
                # OFT-specific lambdas
                "OFT-CCU-FAQ-Fullfillment-Lambda",
                "oft-ccu-faq-fullfillment-lambda",
                "dc-oft-uproperty-letterid-validation",
                "dc-ocfo-ccu-referencenumber-validation",
                "ccu-referencenumber-validation",
            }
        ),
    ),
    "ocio.aws": ProjectProfile(
        project_name="ocio.aws",
        description="OCIO Service Desk workloads",
        flow_features=FlowFeatureSet(
            include_service_desk=True,
            extra_flow_whitelist=frozenset({
                # All flows from resources/connect/instances/ocio-aws-test/flows/
                "OCIO-SD-Outbound-Flow",
                "OCIO-SD-Customer-Queue-Flow",
                "OCIO-SD-Survey-Flow",
                "OCIO-SD-SelfService-StatusCheck-Flow",
                "OCIO-SD-Main-Flow",
                "OCIO-SD-TicketDetails-Popup-Flow",
                "OCIO-SD-Agent-Whisper-Flow",
                # Note: OCFO-InQueue-Flow is handled by InQueueFlowStack
            }),
        ),
        queue_whitelist=frozenset(
            {
                "OCFO_SD_ApplicationRequest",
                "OCFO_SD_EquipmentRequest",
                "OCFO_SD_OtherRequests",
                "OCFO_SD_VIPQueue",
                "OCFO_SD_VPNQuery",
                "OCFO_SD_StatusCheck",
                "ServiceDeskDefaultQueue",
                "OFT_UnclaimedProperty_CallbackQueue",
                "BasicQueue",
            }
        ),
        hours_whitelist=frozenset({"ocio", "ocio_callback", "sd_callback"}),
        lex_alias_whitelist=frozenset(
            {
                # OCIO-SD Lex bots (domain-specific)
                "lex_ocio_sd_menu",
                "lex_ocio_sd_faq",
                "lex_ocio_sd_ticket_details",
                "lex_ocio_sd_other_help",
                "lex_ocio_sd_ticket_status",
                "lex_ocio_sd_callback",
                "lex_ocio_sd_survey",
                "lex_ocio_sd_sms",
            }
        ),
        lambda_whitelist=CORE_LAMBDAS
        | SHARED_SMS_LAMBDAS
        | frozenset(
            {
                "connect-qic-dynamic-agent",
                "vip-check-lambda",
                "zendesk-ticket-status-check-lambda",
                "sc-ocfo-dev-vip-check-lambda",
                "sc-ocfo-dev-vip-check-lambda-90041535-35b8-4e94-a2eb-ce1c-e17bc8",
                "ocfo-dc-cdk-dev-vip-check-lambda",
                "ocfo-dc-cdk-dev-zendesk-ticket-status-check-lambda",
                "dc-ocfo-zendesk-ticket-creation-lambda-test",
                "ad-integration-api",
                "phone-number-validation",
                "phone-number-validation-sms",
                # OCIO-specific lambdas
                "ocio-servicedesk-zendesk-ticket-status-check",
                "ocio-servicedesk-zendesk-ticket-update-lambda",
            }
        ),
    ),
    "otr.aws": ProjectProfile(
        project_name="otr.aws",
        description="OTR shared resources placeholder",
        flow_features=FlowFeatureSet(
            extra_flow_whitelist=frozenset(
                {
                    # All flows from resources/connect/instances/otr-aws-test/flows/
                    "OCFO-Agent-Whisper-Flow",
                    # Note: OCFO-InQueue-Flow is handled by InQueueFlowStack
                }
            ),
        ),
        queue_whitelist=frozenset(),
        hours_whitelist=frozenset(),
        lex_alias_whitelist=frozenset(),
        lambda_whitelist=CORE_LAMBDAS,
    ),
}


def require_profile(project_name: str) -> ProjectProfile:
    try:
        return PROJECT_PROFILES[project_name]
    except KeyError as exc:  # pragma: no cover - defensive programming
        valid = ", ".join(sorted(PROJECT_PROFILES.keys()))
        raise ValueError(f"Unknown project '{project_name}'. Expected one of: {valid}") from exc


