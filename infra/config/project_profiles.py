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
                    # Main DIFS flow lives under connect_flows/ofos
                    "OFOS-DIFS-Main-Flow",
                }
            ),
        ),
        queue_whitelist=frozenset({"DIFSGeneralQueue", "DIFS_CallbackQueue", "BasicQueue", "OFOS_DIFS_General_Inquiry", "OFOS_DIFS_Callback"}),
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
                # New queue names for 538393771272 account
                "OFT_UProperty_Callback",
                "OFT_UProperty_SearchProperty",
                "OFT_UProperty_ClaimProperty",
                "OFT_UProperty_HolderReporting",
                "OFT_UProperty_AuditLetter",
                "OFT_UProperty_OtherLetters",
                "OFT_CCU_CallbackQueue",
                "OFT_CCU_GeneralQueue",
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
                "phone-number-validation",
                "phone-number-validation-sms",
            }
        ),
    ),
    "ocio.aws": ProjectProfile(
        project_name="ocio.aws",
        description="OCIO Service Desk workloads",
        flow_features=FlowFeatureSet(
            include_service_desk=True,
            extra_flow_whitelist=frozenset({"OCIO-SD-TicketDetails-Popup-Flow"}),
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
                # New queue names for 538393771272 account
                "OCIO_SD_ApplicationRequest",
                "OCIO_SD_EquipmentRequest",
                "OCIO_SD_OtherRequests",
                "OCIO_SD_VIPQueue",
                "OCIO_SD_VPNQuery",
                "OCIO_SD_StatusCheck",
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
                "ocfo-dc-cdk-dev-zendesk-ticket-status-check-lambda",
                "dc-ocfo-zendesk-ticket-creation-lambda-test",
                "ad-integration-api",
                "phone-number-validation",
                "phone-number-validation-sms",
            }
        ),
    ),
    "otr.aws": ProjectProfile(
        project_name="otr.aws",
        description="OTR shared resources placeholder",
        flow_features=FlowFeatureSet(),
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


