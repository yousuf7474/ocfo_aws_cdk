from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, Mapping, Tuple


@dataclass(frozen=True)
class KnowledgeBaseSpec:
    """Describes a Bedrock knowledge base that must exist for a domain."""

    slug: str
    description: str
    source_prefix: str
    embedding_model_arn: str


@dataclass(frozen=True)
class DomainResources:
    """
    Declarative mapping that ties a Connect domain to the flow and module
    templates that belong exclusively to that domain.

    All paths are expressed relative to the repository root so stacks can
    resolve them regardless of the current working directory.
    """

    slug: str
    flow_root: str
    module_files: Mapping[str, str]
    flow_files: Mapping[str, str]
    survey_template: str | None = None
    lex_folder_prefixes: Tuple[str, ...] = ()
    knowledge_bases: Tuple[KnowledgeBaseSpec, ...] = ()
    legacy_kb_arn_map: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        expected_root = f"connect_flows/{self.slug}"
        normalized_flow_root = self.flow_root.replace("\\", "/")
        if normalized_flow_root != expected_root:
            raise ValueError(
                f"Domain '{self.slug}' must use flow_root '{expected_root}', got '{self.flow_root}'."
            )

        def _validate_path(label: str, relative_path: str) -> None:
            normalized = relative_path.replace("\\", "/")
            if not normalized.startswith(f"{expected_root}/"):
                raise ValueError(
                    f"{label} path '{relative_path}' for domain '{self.slug}' must live under '{expected_root}/'."
                )

        for logical_name, rel_path in self.module_files.items():
            _validate_path(f"Module '{logical_name}'", rel_path)
        for logical_name, rel_path in self.flow_files.items():
            _validate_path(f"Flow '{logical_name}'", rel_path)
        if self.survey_template:
            _validate_path("Survey template", self.survey_template)


DOMAIN_RESOURCES: Dict[str, DomainResources] = {
    "oft": DomainResources(
        slug="oft",
        flow_root="connect_flows/oft",
        module_files={
            "BroadcastModule": "connect_flows/oft/OFT-CCU-BroadcastModule.json",
            "BroadcastModule-OFT-Unclaimed-Property": "connect_flows/oft/OFT-UProperty-Broadcast-Module.json",
            "Emergency-Weather Module": "connect_flows/oft/OFT-CCU-Emergency-Weather Module.json",
            "SMS-Module": "connect_flows/oft/OFT-CCU-SMS-Module.json",
            "OFT-CCU-ReferenceNumberModule": "connect_flows/oft/OFT-CCU-ReferenceNumberModule.json",
            "OFT-Unclaimed-Property-GetLetterID-Module": "connect_flows/oft/OFT-UProperty-GetLetterID-Module.json",
            "OFT-UProperty-SMS-Module": "connect_flows/oft/OFT-UProperty-SMS-Module.json",
        },
        flow_files={
            "OCFO-CCU-MainFlow": "connect_flows/oft/OFT-CCU-MainFlow.json",
            "OCFO-CCU-Customer-Queue": "connect_flows/oft/OFT-CCU-Customer-Queue.json",
            "OCFO-CCU-ReferenceNumber-Popup-Flow": "connect_flows/oft/OFT-CCU-ReferenceNumber-Popup-Flow.json",
            "OCFO-OFT-Unclaimed-Property-Flow": "connect_flows/oft/OFT-UProperty-Main-Flow.json",
            "OCFO-OFT-Unclaimed-Property-Customer-Queue": "connect_flows/oft/OFT-UProperty-Customer-Queue-Flow.json",
            "OCFO-OFT-Unclaimed-Property-Letter-ID-Popup-Flow": "connect_flows/oft/OFT-UProperty-Letter-ID-Popup-Flow.json",
            "OCFO-Agent-Whisper-Flow": "connect_flows/oft/OCFO-Agent-Whisper-Flow.json",
        },
        survey_template="connect_flows/oft/OFT-UProperty-Survey-Flow.json",
        lex_folder_prefixes=(
            "OFT_",
            "OFT-",
            "OFT-UProperty",
            "OFT_UProperty",
            "OFT-CCU",
            "OFT_CCU",
            "CallBack-Bot-CCU",
            "CallBack-Bot-UProperty",
            "PostCall-SurveyBot-CCU",
            "PostCall-SurveyBot-UProperty",
            "SendSMS-Bot-UProperty",
        ),
        knowledge_bases=(
            KnowledgeBaseSpec(
                slug="oft",
                description="OFT / CCU knowledge base powering FAQ Lex intents",
                source_prefix="oft/faq",
                embedding_model_arn="arn:aws:bedrock:us-east-1::foundation-model/amazon.titan-embed-text-v2:0",
            ),
        ),
        legacy_kb_arn_map={
            "arn:aws:bedrock:us-east-1:538393771272:knowledge-base/MZ0GKXFUU4": "oft",
        },
    ),
    "ofos": DomainResources(
        slug="ofos",
        flow_root="connect_flows/ofos",
        module_files={
            "BroadcastModule": "connect_flows/ofos/OFOS-DIFS-Broadcast-Module.json",
            "Emergency-Weather Module": "connect_flows/ofos/OFOS-DIFS-Emergency-Weather-Module.json",
            "SMS-Module": "connect_flows/ofos/OFOS-DIFS-SMS-Module.json",
        },
        flow_files={
            "OCFO-DIFS-Customer-Queue": "connect_flows/ofos/OFOS-DIFS-Customer-Queue-Flow.json",
            "OCFO-Agent-Whisper-Flow": "connect_flows/ofos/OCFO-Agent-Whisper-Flow.json",
        },
        survey_template="connect_flows/ofos/OFOS-DIFS-Survey-Flow.json",
        lex_folder_prefixes=(
            "OFOS-",
            "DIFS",
            "CallBack-Bot-DIFS",
            "PostCall-SurveyBot-DIFS",
            "SendSMS-Bot-DIFS",
        ),
        knowledge_bases=(
            KnowledgeBaseSpec(
                slug="ofos",
                description="OFOS / DIFS FAQ knowledge base",
                source_prefix="ofos/faq",
                embedding_model_arn="arn:aws:bedrock:us-east-1::foundation-model/amazon.titan-embed-text-v2:0",
            ),
        ),
        legacy_kb_arn_map={
            "arn:aws:bedrock:us-east-1:538393771272:knowledge-base/MSGZZGISQ1": "ofos",
        },
    ),
    "ocio": DomainResources(
        slug="ocio",
        flow_root="connect_flows/ocio",
        module_files={
            "BroadcastModule": "connect_flows/ocio/OCIO-SD-BroadcastModule.json",
            "Emergency-Weather Module": "connect_flows/ocio/OCIO-SD-Emergency-Weather Module.json",
            "SMS-Module": "connect_flows/ocio/OCIO-SD-SMS-Module.json",
            "OCIO-SD-Zendesk-Ticket-Creation-Module": "connect_flows/ocio/OCIO-SD-Zendesk-Ticket-Creation-Module.json",
        },
        flow_files={
            "OCFO-OCIO-Service-Desk-Flow": "connect_flows/ocio/OCIO-SD-MainFlow.json",
            "OCFO-OCIO-SD-SelfService-StatusCheck": "connect_flows/ocio/OCIO-SD-SelfService-StatusCheck-Flow.json",
            "OCFO-Service-Desk-Customer-Queue": "connect_flows/ocio/OCIO-SD-Customer-Queue.json",
            "OCFO-Agent-Whisper-Flow": "connect_flows/ocio/OCFO-Agent-Whisper-Flow.json",
        },
        survey_template="connect_flows/ocio/OCIO-SD-Survey-Flow.json",
        lex_folder_prefixes=(
            "OCIO_",
            "ServiceDesk",
            "CallBack-Bot-SD",
            "PostCall-SurveyBot-SD",
            "SendSMS-Bot-SD",
            "SDTicket",
        ),
        knowledge_bases=(
            KnowledgeBaseSpec(
                slug="ocio",
                description="OCIO Service Desk FAQ knowledge base",
                source_prefix="ocio/faq",
                embedding_model_arn="arn:aws:bedrock:us-east-1::foundation-model/amazon.titan-embed-text-v2:0",
            ),
        ),
        legacy_kb_arn_map={
            "arn:aws:bedrock:us-east-1:538393771272:knowledge-base/EYNRIAGU2R": "ocio",
        },
    ),
    "otr": DomainResources(
        slug="otr",
        flow_root="connect_flows/otr",
        module_files={},
        flow_files={
            "OCFO-Agent-Whisper-Flow": "connect_flows/otr/OCFO-Agent-Whisper-Flow.json",
        },
        survey_template=None,
        knowledge_bases=(
            KnowledgeBaseSpec(
                slug="otr",
                description="OTR knowledge base",
                source_prefix="otr/faq",
                embedding_model_arn="arn:aws:bedrock:us-east-1::foundation-model/amazon.titan-embed-text-v2:0",
            ),
        ),
    ),
}


def get_domain_resources(domain: str) -> DomainResources:
    try:
        return DOMAIN_RESOURCES[domain]
    except KeyError as exc:  # pragma: no cover - defensive guard
        known = ", ".join(sorted(DOMAIN_RESOURCES))
        raise ValueError(f"Unknown domain '{domain}'. Expected one of: {known}") from exc


def infer_domain_from_lex_folder(folder_name: str) -> str | None:
    """
    Best-effort inference that maps a Lex export folder name to a domain slug.

    Folder names follow the "{BotName}-LexJson" pattern. We peek at the outer
    folder (without the "-LexJson" suffix) and compare it against the declared
    prefixes for every domain.
    """

    base = folder_name.split("-LexJson", 1)[0]
    matches = []
    for slug, resources in DOMAIN_RESOURCES.items():
        for prefix in resources.lex_folder_prefixes:
            if base.startswith(prefix):
                matches.append(slug)
                break
    matches = list(dict.fromkeys(matches))
    if not matches:
        return None
    if len(matches) > 1:
        raise ValueError(
            f"Lex export folder '{folder_name}' matches multiple domains {matches}. "
            "Rename the folder or adjust lex_folder_prefixes to make it unambiguous."
        )
    return matches[0]

