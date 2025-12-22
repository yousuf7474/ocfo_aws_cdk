"""Central catalog for Lex bot and alias metadata, organized by domain/project."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterator, Sequence, Tuple


@dataclass(frozen=True)
class LexAliasSpec:
    """Represents an alias that should be created for a Lex bot."""

    key: str
    param_suffix: str
    alias_name: str
    attribute_keys: Tuple[str, ...] = field(default_factory=tuple)
    legacy_arns: Tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class LexBotSpec:
    """Represents a Lex bot definition sourced from exports or fallbacks."""

    logical_name: str
    bot_id: str | None
    bot_name_suffix: str
    alias_specs: Tuple[LexAliasSpec, ...]
    locales: Tuple[str, ...] = ("en_US",)
    idle_session_ttl: int = 300
    domain: str = ""  # Domain this bot belongs to (oft, ofos, ocio, otr)


def _alias(
    key: str,
    param_suffix: str,
    alias_name: str,
    *,
    attribute_keys: Sequence[str] | None = None,
    legacy_arns: Sequence[str] | None = None,
) -> LexAliasSpec:
    return LexAliasSpec(
        key=key,
        param_suffix=param_suffix,
        alias_name=alias_name,
        attribute_keys=tuple(attribute_keys or ()),
        legacy_arns=tuple(legacy_arns or ()),
    )


# =============================================================================
# OFT Domain Lex Bots (CCU + Unclaimed Property)
# =============================================================================
OFT_LEX_BOT_SPECS: Tuple[LexBotSpec, ...] = (
    # OFT-CCU Lex Bots
    LexBotSpec(
        logical_name="OftCcuFaqBot",
        bot_id="OFT_CCU_FAQ_Bot",
        bot_name_suffix="OFT-CCU-FAQ-Bot",
        domain="oft",
        alias_specs=(
            _alias(
                "lex_oft_ccu_faq",
                "lex/oft/ccu/faq/alias",
                "oft-ccu-faq",
                attribute_keys=("FAQBotEnglish", "OFT_CCU_FAQ_Bot", "CCU-FAQ-Bot"),
                legacy_arns=(
                    "arn:aws:lex:us-east-1:538393771272:bot-alias/EBZUUG7QU1/8N1UUOB4MQ",
                    # Old account (648867426675) - FAQBotEnglish and FAQBotSpanish
                    "arn:aws:lex:us-west-2:648867426675:bot-alias/47RGPFICWG/QJ3ZE2YYKV",
                    "arn:aws:lex:us-west-2:648867426675:bot-alias/47RGPFICWG/JEBWUMGF05",
                ),
            ),
        ),
    ),
    LexBotSpec(
        logical_name="OftCcuGetReferenceNumber",
        bot_id="OFT_CCU_GetReferenceNumber",
        bot_name_suffix="OFT-CCU-GetReferenceNumber",
        domain="oft",
        alias_specs=(
            _alias(
                "lex_oft_ccu_reference_number",
                "lex/oft/ccu/reference-number/alias",
                "oft-ccu-reference-number",
                attribute_keys=("GetReferenceBotEnglish", "OFT_CCU_GetReferenceNumber", "GetReferenceBot"),
                legacy_arns=(
                    "arn:aws:lex:us-east-1:538393771272:bot-alias/JYDODLAIMJ/Q1AM5A1KWS",
                ),
            ),
        ),
    ),
    LexBotSpec(
        logical_name="OftCcuLanguageSelection",
        bot_id="OFT_CCU_Language_Selection",
        bot_name_suffix="OFT-CCU-Language-Selection",
        domain="oft",
        alias_specs=(
            _alias(
                "lex_oft_ccu_language",
                "lex/oft/ccu/language/alias",
                "oft-ccu-language",
                attribute_keys=("LanguageCheckBotARN", "OFT_CCU_Language_Selection"),
                legacy_arns=(
                    "arn:aws:lex:us-east-1:538393771272:bot-alias/FZOUWZ3OBT/U1VM8TEYXX",
                ),
            ),
        ),
    ),
    LexBotSpec(
        logical_name="OftCcuMenuSelectionBot",
        bot_id="OFT_CCU_MenuSelectionBot",
        bot_name_suffix="OFT-CCU-MenuSelection",
        domain="oft",
        alias_specs=(
            _alias(
                "lex_oft_ccu_menu",
                "lex/oft/ccu/menu/alias",
                "oft-ccu-menu",
                attribute_keys=("MainMenuBotEnglish", "OFT_CCU_MenuSelectionBot"),
                legacy_arns=(
                    "arn:aws:lex:us-east-1:538393771272:bot-alias/VMQL66LJ1Q/PO5L2BLSSQ",
                ),
            ),
        ),
    ),
    LexBotSpec(
        logical_name="CallbackBotCcu",
        bot_id="CallBack-Bot-CCU",
        bot_name_suffix="CallBack-Bot-CCU",
        domain="oft",
        alias_specs=(
            _alias(
                "lex_oft_ccu_callback",
                "lex/oft/ccu/callback/alias",
                "callback-ccu",
                attribute_keys=("CallbackLexBot", "CallBack-Bot-CCU"),
                legacy_arns=(
                    "arn:aws:lex:us-east-1:538393771272:bot-alias/DHIAD2IQP0/4YBZLRKDGU",
                    # Old account (648867426675)
                    "arn:aws:lex:us-west-2:648867426675:bot-alias/T2IBMPC1MG/B5BLWZELJS",
                ),
            ),
        ),
    ),
    LexBotSpec(
        logical_name="PostCallSurveyBotCcu",
        bot_id="PostCall-SurveyBot-CCU",
        bot_name_suffix="PostCall-SurveyBot-CCU",
        domain="oft",
        alias_specs=(
            _alias(
                "lex_oft_ccu_survey",
                "lex/oft/ccu/survey/alias",
                "survey-ccu",
                attribute_keys=("PostCallSurveyBot", "PostCall-SurveyBot-CCU"),
                legacy_arns=(
                    "arn:aws:lex:us-east-1:538393771272:bot-alias/RKKYRBHO3C/LWKBOJDK1X",
                ),
            ),
        ),
    ),
    LexBotSpec(
        logical_name="OftCcuSmsBot",
        bot_id="OFT-CCU-SMS-Bot",
        bot_name_suffix="OFT-CCU-SMS-Bot",
        domain="oft",
        alias_specs=(
            _alias(
                "lex_oft_ccu_sms",
                "lex/oft/ccu/sms/alias",
                "oft-ccu-sms",
                attribute_keys=("SMSBot", "OFT-CCU-SMS-Bot"),
                legacy_arns=(),
            ),
        ),
    ),
    # OFT-UProperty (Unclaimed Property) Lex Bots
    LexBotSpec(
        logical_name="OftUpropertyMenuSelection",
        bot_id="OFT_Unclaimed_Property_MenuSelection",
        bot_name_suffix="OFT-UProperty-MenuSelection",
        domain="oft",
        alias_specs=(
            _alias(
                "lex_oft_uproperty_menu",
                "lex/oft/uproperty/menu/alias",
                "oft-uproperty-menu",
                attribute_keys=("MenuSelectionLexBot", "OFT_Unclaimed_Property_MenuSelection"),
                legacy_arns=(
                    "arn:aws:lex:us-east-1:538393771272:bot-alias/RUMDJHHY8E/S5IKG3JLK1",
                ),
            ),
        ),
    ),
    LexBotSpec(
        logical_name="OftUpropertyLettersSubMenu",
        bot_id="OFT_UProperty_LettersSubMenuSelection",
        bot_name_suffix="OFT-UProperty-LettersSubMenu",
        domain="oft",
        alias_specs=(
            _alias(
                "lex_oft_uproperty_letters_submenu",
                "lex/oft/uproperty/letters-submenu/alias",
                "oft-uproperty-letters",
                attribute_keys=("LettersSubMenuBot", "OFT_UProperty_LettersSubMenuSelection", "OFT_LexBot-SubMenu"),
                legacy_arns=(
                    "arn:aws:lex:us-east-1:538393771272:bot-alias/XRAO5U6NY9/03KQXUAUX1",
                ),
            ),
        ),
    ),
    LexBotSpec(
        logical_name="OftUpropertyGetLetterId",
        bot_id="OFT_Unclaimed_Property_GetLetterID",
        bot_name_suffix="OFT-UProperty-GetLetterID",
        domain="oft",
        alias_specs=(
            _alias(
                "lex_oft_uproperty_getletterid",
                "lex/oft/uproperty/getletterid/alias",
                "oft-uproperty-getletterid",
                attribute_keys=("GetLetterID_LexBot", "OFT_Unclaimed_Property_GetLetterID"),
                legacy_arns=(
                    "arn:aws:lex:us-east-1:538393771272:bot-alias/PAOEZXTWEZ/DMVGXJNBVT",
                ),
            ),
        ),
    ),
    LexBotSpec(
        logical_name="CallbackBotUproperty",
        bot_id="CallBack-Bot-UProperty",
        bot_name_suffix="CallBack-Bot-UProperty",
        domain="oft",
        alias_specs=(
            _alias(
                "lex_oft_uproperty_callback",
                "lex/oft/uproperty/callback/alias",
                "callback-uproperty",
                attribute_keys=("CallbackLexBot", "CallBack-Bot-UProperty"),
                legacy_arns=(
                    "arn:aws:lex:us-east-1:538393771272:bot-alias/JROQA5VMRU/BCS7O3RECV",
                ),
            ),
        ),
    ),
    LexBotSpec(
        logical_name="PostCallSurveyBotUproperty",
        bot_id="PostCall-SurveyBot-UProperty",
        bot_name_suffix="PostCall-SurveyBot-UProperty",
        domain="oft",
        alias_specs=(
            _alias(
                "lex_oft_uproperty_survey",
                "lex/oft/uproperty/survey/alias",
                "survey-uproperty",
                attribute_keys=("PostCallSurveyBot", "PostCall-SurveyBot-UProperty"),
                legacy_arns=(
                    "arn:aws:lex:us-east-1:538393771272:bot-alias/VX1UN8ZPSN/TYPWCBQODD",
                ),
            ),
        ),
    ),
    LexBotSpec(
        logical_name="SendSmsBotUproperty",
        bot_id="SendSMS-Bot-UProperty",
        bot_name_suffix="SendSMS-Bot-UProperty",
        domain="oft",
        alias_specs=(
            _alias(
                "lex_oft_uproperty_sms",
                "lex/oft/uproperty/sms/alias",
                "sms-uproperty",
                attribute_keys=("SendSMSBot", "SendSMS-Bot-UProperty", "SMS-Bot-UProperty", "OFT_LexBot"),
                legacy_arns=(
                    "arn:aws:lex:us-east-1:538393771272:bot-alias/U5YPWR3TV3/5WXUKMSYER",
                ),
            ),
        ),
    ),
    LexBotSpec(
        logical_name="OftUproprtySmsConnectAgent",
        bot_id="OFT_Unclaimed_Property_SMS_ConnectAgent",
        bot_name_suffix="OFT-UProperty-SMS-ConnectAgent",
        domain="oft",
        alias_specs=(
            _alias(
                "lex_oft_uproperty_sms_agent",
                "lex/oft/uproperty/sms-agent/alias",
                "sms-agent-uproperty",
                attribute_keys=("SMSConnectAgentBot", "OFT_Unclaimed_Property_SMS_ConnectAgent", "OFT_LexBot-SMS-Agent-Menu"),
                legacy_arns=(
                    "arn:aws:lex:us-east-1:538393771272:bot-alias/MIEIQGSSFH/APKQAWRII1",
                ),
            ),
        ),
    ),
)

# =============================================================================
# OFOS Domain Lex Bots (DIFS)
# =============================================================================
OFOS_LEX_BOT_SPECS: Tuple[LexBotSpec, ...] = (
    LexBotSpec(
        logical_name="DifsMenuSelectionBot",
        bot_id="DIFS_Menu_Selection_Bot",
        bot_name_suffix="DIFS-Menu-Selection",
        domain="ofos",
        alias_specs=(
            _alias(
                "lex_ofos_difs_menu",
                "lex/ofos/difs/menu/alias",
                "difs-menu",
                attribute_keys=("MainMenuBot", "DIFS_Menu_Selection_Bot", "DIFS_LexBot"),
                legacy_arns=(
                    "arn:aws:lex:us-east-1:538393771272:bot-alias/IIFGFCQ42E/M7CEGZJCOL",
                ),
            ),
        ),
    ),
    LexBotSpec(
        logical_name="DifsFaqBot",
        bot_id="DIFS-FAQ-Bot",
        bot_name_suffix="DIFS-FAQ-Bot",
        domain="ofos",
        alias_specs=(
            _alias(
                "lex_ofos_difs_faq",
                "lex/ofos/difs/faq/alias",
                "difs-faq",
                attribute_keys=("FAQBot", "DIFS-FAQ-Bot", "DIFS-FAQ-LexBot"),
                legacy_arns=(
                    "arn:aws:lex:us-east-1:538393771272:bot-alias/DHJHLAJ1R5/WHPLOB607W",
                ),
            ),
        ),
    ),
    LexBotSpec(
        logical_name="CallbackBotDifs",
        bot_id="CallBack-Bot-DIFS",
        bot_name_suffix="CallBack-Bot-DIFS",
        domain="ofos",
        alias_specs=(
            _alias(
                "lex_ofos_difs_callback",
                "lex/ofos/difs/callback/alias",
                "callback-difs",
                attribute_keys=("CallbackLexBot-DIFS", "CallBack-Bot-DIFS"),
                legacy_arns=(
                    "arn:aws:lex:us-east-1:538393771272:bot-alias/UYGWYHFRSO/W1OMOZSAOV",
                ),
            ),
        ),
    ),
    LexBotSpec(
        logical_name="PostCallSurveyBotDifs",
        bot_id="PostCall-SurveyBot-DIFS",
        bot_name_suffix="PostCall-SurveyBot-DIFS",
        domain="ofos",
        alias_specs=(
            _alias(
                "lex_ofos_difs_survey",
                "lex/ofos/difs/survey/alias",
                "survey-difs",
                attribute_keys=("PostCallSurveyBot-DIFS", "PostCall-SurveyBot-DIFS", "OFOS-DIFS-Survey-LexBot"),
                legacy_arns=(
                    "arn:aws:lex:us-east-1:538393771272:bot-alias/4WWAWIX4MI/0GATF3CLIY",
                ),
            ),
        ),
    ),
    LexBotSpec(
        logical_name="SendSmsBotDifs",
        bot_id="SendSMS-Bot-DIFS",
        bot_name_suffix="SendSMS-Bot-DIFS",
        domain="ofos",
        alias_specs=(
            _alias(
                "lex_ofos_difs_sms",
                "lex/ofos/difs/sms/alias",
                "sms-difs",
                attribute_keys=("SendSMSBot-DIFS", "SendSMS-Bot-DIFS", "SMS-Bot-DIFS"),
                legacy_arns=(
                    "arn:aws:lex:us-east-1:538393771272:bot-alias/FEFGEGT0HF/RBTITAQEK8",
                ),
            ),
        ),
    ),
)

# =============================================================================
# OCIO Domain Lex Bots (Service Desk)
# =============================================================================
OCIO_LEX_BOT_SPECS: Tuple[LexBotSpec, ...] = (
    LexBotSpec(
        logical_name="SdMenuSelectionBot",
        bot_id="OCIO_ServiceDesk_MenuSelection",
        bot_name_suffix="SD-Menu-Selection",
        domain="ocio",
        alias_specs=(
            _alias(
                "lex_ocio_sd_menu",
                "lex/ocio/sd/menu/alias",
                "sd-menu",
                attribute_keys=("MainMenuBot", "OCIO_ServiceDesk_MenuSelection", "SDMainMenuBot"),
                legacy_arns=(
                    "arn:aws:lex:us-east-1:538393771272:bot-alias/IG5YKJBP1G/99BBIJ9ID6",
                ),
            ),
        ),
    ),
    LexBotSpec(
        logical_name="SdFaqBot",
        bot_id="ServiceDesk-FAQ-Bot",
        bot_name_suffix="ServiceDesk-FAQ-Bot",
        domain="ocio",
        alias_specs=(
            _alias(
                "lex_ocio_sd_faq",
                "lex/ocio/sd/faq/alias",
                "sd-faq",
                attribute_keys=("FAQBot", "ServiceDesk-FAQ-Bot", "SD-FAQ-Bot"),
                legacy_arns=(
                    "arn:aws:lex:us-east-1:538393771272:bot-alias/UNT6CD7H9C/XJAE7F66ML",
                ),
            ),
        ),
    ),
    LexBotSpec(
        logical_name="SdCollectTicketDetails",
        bot_id="ServiceDesk-CollectTicketDetails",
        bot_name_suffix="ServiceDesk-CollectTicketDetails",
        domain="ocio",
        alias_specs=(
            _alias(
                "lex_ocio_sd_ticket_details",
                "lex/ocio/sd/ticket-details/alias",
                "sd-ticket-details",
                attribute_keys=("TicketDetailsBot", "ServiceDesk-CollectTicketDetails"),
                legacy_arns=(
                    "arn:aws:lex:us-east-1:538393771272:bot-alias/JHCTNEFWWF/RIRCLBM02T",
                ),
            ),
        ),
    ),
    LexBotSpec(
        logical_name="SdOtherHelp",
        bot_id="OCIO_ServiceDesk_OtherHelp",
        bot_name_suffix="SD-OtherHelp",
        domain="ocio",
        alias_specs=(
            _alias(
                "lex_ocio_sd_other_help",
                "lex/ocio/sd/other-help/alias",
                "sd-other-help",
                attribute_keys=("OtherHelpBot", "OCIO_ServiceDesk_OtherHelp", "SD-OtherHelpBot", "SD-Other-Help-Bot"),
                legacy_arns=(),
            ),
        ),
    ),
    LexBotSpec(
        logical_name="SdTicketNumberStatus",
        bot_id="SDTicketNumberStatus",
        bot_name_suffix="SD-TicketNumberStatus",
        domain="ocio",
        alias_specs=(
            _alias(
                "lex_ocio_sd_ticket_status",
                "lex/ocio/sd/ticket-status/alias",
                "sd-ticket-status",
                attribute_keys=("TicketStatusBot", "SDTicketNumberStatus"),
                legacy_arns=(),
            ),
        ),
    ),
    LexBotSpec(
        logical_name="CallbackBotSd",
        bot_id="CallBack-Bot-SD",
        bot_name_suffix="CallBack-Bot-SD",
        domain="ocio",
        alias_specs=(
            _alias(
                "lex_ocio_sd_callback",
                "lex/ocio/sd/callback/alias",
                "callback-sd",
                attribute_keys=("CallbackLexBot", "CallBack-Bot-SD"),
                legacy_arns=(
                    "arn:aws:lex:us-east-1:538393771272:bot-alias/YIBNJZMLQE/KAVLZXST67",
                ),
            ),
        ),
    ),
    LexBotSpec(
        logical_name="PostCallSurveyBotSd",
        bot_id="PostCall-SurveyBot-SD",
        bot_name_suffix="PostCall-SurveyBot-SD",
        domain="ocio",
        alias_specs=(
            _alias(
                "lex_ocio_sd_survey",
                "lex/ocio/sd/survey/alias",
                "survey-sd",
                attribute_keys=("PostCallSurveyBot", "PostCall-SurveyBot-SD"),
                legacy_arns=(),
            ),
        ),
    ),
    LexBotSpec(
        logical_name="SendSmsBotSd",
        bot_id="SendSMS-Bot-SD",
        bot_name_suffix="SendSMS-Bot-SD",
        domain="ocio",
        alias_specs=(
            _alias(
                "lex_ocio_sd_sms",
                "lex/ocio/sd/sms/alias",
                "sms-sd",
                attribute_keys=("SendSMSBot", "SendSMS-Bot-SD"),
                legacy_arns=(),
            ),
        ),
    ),
)

# =============================================================================
# Combined LEX_BOT_SPECS for backward compatibility
# =============================================================================
LEX_BOT_SPECS: Tuple[LexBotSpec, ...] = OFT_LEX_BOT_SPECS + OFOS_LEX_BOT_SPECS + OCIO_LEX_BOT_SPECS


def get_lex_bot_specs_for_domain(domain: str) -> Tuple[LexBotSpec, ...]:
    """Get Lex bot specs for a specific domain."""
    if domain == "oft":
        return OFT_LEX_BOT_SPECS
    elif domain == "ofos":
        return OFOS_LEX_BOT_SPECS
    elif domain == "ocio":
        return OCIO_LEX_BOT_SPECS
    elif domain == "otr":
        # OTR doesn't have its own Lex bots
        return ()
    else:
        raise ValueError(f"Unknown domain: {domain}")


def iter_alias_specs() -> Iterator[tuple[LexBotSpec, LexAliasSpec]]:
    """Iterate over every alias while preserving bot context."""
    for bot_spec in LEX_BOT_SPECS:
        for alias_spec in bot_spec.alias_specs:
            yield bot_spec, alias_spec


def iter_alias_specs_for_domain(domain: str) -> Iterator[tuple[LexBotSpec, LexAliasSpec]]:
    """Iterate over every alias for a specific domain."""
    for bot_spec in get_lex_bot_specs_for_domain(domain):
        for alias_spec in bot_spec.alias_specs:
            yield bot_spec, alias_spec

