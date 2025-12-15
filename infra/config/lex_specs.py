"""Central catalog for Lex bot and alias metadata."""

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


LEX_BOT_SPECS: Tuple[LexBotSpec, ...] = (
    # CCU Main Menu (English + Spanish aliases)
    LexBotSpec(
        logical_name="CcuMainMenu",
        bot_id="00XJ0SQDIM",
        bot_name_suffix="ccu-main-menu",
        alias_specs=(
            _alias(
                "lex_ccu_main_menu",
                "lex/ccu/mainmenu/aliasOrBot",
                "ccu-mainmenu-en",
                attribute_keys=("MainMenuBotEnglish",),
                legacy_arns=(
                    "arn:aws:lex:us-west-2:648867426675:bot-alias/00XJ0SQDIM/NTOMK17ZY1",
                ),
            ),
        ),
    ),
    LexBotSpec(
        logical_name="CcuMainMenuEs",
        bot_id=None,
        bot_name_suffix="ccu-main-menu-es",
        locales=("es_US",),
        alias_specs=(
            _alias(
                "lex_ccu_main_menu_es",
                "lex/ccu/mainmenu/es/alias",
                "ccu-mainmenu-es",
                attribute_keys=("MainMenuBotSpanish",),
                legacy_arns=(
                    "arn:aws:lex:us-west-2:648867426675:bot-alias/00XJ0SQDIM/OMUBGBAB0S",
                ),
            ),
        ),
    ),
    # CCU FAQ (English + Spanish)
    LexBotSpec(
        logical_name="CcuFaq",
        bot_id="47RGPFICWG",
        bot_name_suffix="ccu-faq",
        alias_specs=(
            _alias(
                "lex_ccu_faq_alias",
                "lex/ccu/faq/alias",
                "ccu-faq-en",
                attribute_keys=("FAQBotEnglish",),
                legacy_arns=(
                    "arn:aws:lex:us-west-2:648867426675:bot-alias/47RGPFICWG/QJ3ZE2YYKV",
                ),
            ),
            _alias(
                "lex_ccu_faq_es_alias",
                "lex/ccu/faq/es/alias",
                "ccu-faq-es",
                attribute_keys=("FAQBotSpanish",),
                legacy_arns=(
                    "arn:aws:lex:us-west-2:648867426675:bot-alias/47RGPFICWG/JEBWUMGF05",
                ),
            ),
        ),
    ),
    # Language selection bot
    LexBotSpec(
        logical_name="LanguageSelection",
        bot_id="J0UZRSYJYF",
        bot_name_suffix="language-selection",
        alias_specs=(
            _alias(
                "lex_language_selection",
                "lex/language-selection/alias",
                "language-selection",
                attribute_keys=("LanguageCheckBotARN",),
                legacy_arns=(
                    "arn:aws:lex:us-west-2:648867426675:bot-alias/J0UZRSYJYF/0VHJUWHX1Z",
                ),
            ),
        ),
    ),
    # OFT menu bot
    LexBotSpec(
        logical_name="OftMenu",
        bot_id="GMDZOTMTJI",
        bot_name_suffix="oft-menu",
        alias_specs=(
            _alias(
                "lex_oft_menu_alias",
                "lex/oft/menu/alias",
                "oft-menu",
                attribute_keys=("MenuSelectionLexBot", "OFT_LexBot"),
                legacy_arns=(
                    "arn:aws:lex:us-west-2:648867426675:bot-alias/GMDZOTMTJI/W2PGSZTMBW",
                ),
            ),
        ),
    ),
    # OFT - Get Letter ID bot
    LexBotSpec(
        logical_name="GetLetterId",
        bot_id="LGMWUQBUQ3",
        bot_name_suffix="oft-get-letter-id",
        alias_specs=(
            _alias(
                "lex_get_letter_id",
                "lex/oft/getletterid/alias",
                "oft-get-letter-id",
                attribute_keys=("GetLetterID_LexBot",),
                legacy_arns=(
                    "arn:aws:lex:us-west-2:648867426675:bot-alias/LGMWUQBUQ3/RIDZLO90JV",
                ),
            ),
        ),
    ),
    # CCU Reference Number bot (English + Spanish)
    LexBotSpec(
        logical_name="CcuReferenceNumber",
        bot_id="EQE9XDVGCZ",
        bot_name_suffix="ccu-reference-number",
        alias_specs=(
            _alias(
                "lex_reference_number_en",
                "lex/ccu/reference-number/en/alias",
                "ccu-reference-number-en",
                attribute_keys=("GetReferenceBotEnglish",),
                legacy_arns=(
                    "arn:aws:lex:us-west-2:648867426675:bot-alias/EQE9XDVGCZ/QODLFKPGS1",
                ),
            ),
            _alias(
                "lex_reference_number_es",
                "lex/ccu/reference-number/es/alias",
                "ccu-reference-number-es",
                attribute_keys=("GetReferenceBotSpanish",),
                legacy_arns=(
                    "arn:aws:lex:us-west-2:648867426675:bot-alias/EQE9XDVGCZ/DZKJKIZBQG",
                ),
            ),
        ),
    ),
    # QiC Service Desk classification bot
    LexBotSpec(
        logical_name="QicServiceDesk",
        bot_id="WONQ6G3M35",
        bot_name_suffix="qic-service-desk",
        alias_specs=(
            _alias(
                "lex_qic_service_desk",
                "lex/sd/qic/alias",
                "qic-service-desk",
                legacy_arns=(
                    "arn:aws:lex:us-west-2:648867426675:bot-alias/WONQ6G3M35/I4TAFD7TDM",
                ),
            ),
        ),
    ),
    # Service Desk main menu bot
    LexBotSpec(
        logical_name="SdMainMenu",
        bot_id="FVQ3ZTNMMO",
        bot_name_suffix="sd-main-menu",
        alias_specs=(
            _alias(
                "lex_sd_main_menu",
                "lex/sd/mainmenu/alias",
                "sd-mainmenu",
                attribute_keys=("MainMenuBot",),
                legacy_arns=(
                    "arn:aws:lex:us-west-2:648867426675:bot-alias/FVQ3ZTNMMO/YFQUZQ3VCV",
                ),
            ),
        ),
    ),
    # Service Desk other help bot
    LexBotSpec(
        logical_name="SdOtherHelp",
        bot_id="SOVM3TGXHB",
        bot_name_suffix="sd-other-help",
        alias_specs=(
            _alias(
                "lex_sd_other_help",
                "lex/sd/other-help/alias",
                "sd-other-help",
                legacy_arns=(
                    "arn:aws:lex:us-west-2:648867426675:bot-alias/SOVM3TGXHB/OBIPUPCHM4",
                ),
            ),
        ),
    ),
    # Zendesk ticket details bot
    LexBotSpec(
        logical_name="SdTicketDetails",
        bot_id="WDO1IM5KLI",
        bot_name_suffix="sd-ticket-details",
        alias_specs=(
            _alias(
                "lex_sd_ticket_details",
                "lex/sd/ticket-details/alias",
                "sd-ticket-details",
                legacy_arns=(
                    "arn:aws:lex:us-west-2:648867426675:bot-alias/WDO1IM5KLI/WA9G2D5XRH",
                ),
            ),
        ),
    ),
    # Global callback bot
    LexBotSpec(
        logical_name="CallbackBot",
        bot_id="T2IBMPC1MG",
        bot_name_suffix="callback",
        alias_specs=(
            _alias(
                "lex_callback_alias",
                "lex/callback/alias",
                "callback",
                attribute_keys=("CallbackLexBot",),
                legacy_arns=(
                    "arn:aws:lex:us-west-2:648867426675:bot-alias/T2IBMPC1MG/B5BLWZELJS",
                ),
            ),
        ),
    ),
    # QiC DIFS classification bot
    LexBotSpec(
        logical_name="QicDifs",
        bot_id="TENC0GAVYV",
        bot_name_suffix="qic-difs",
        alias_specs=(
            _alias(
                "lex_qic_difs",
                "lex/difs/qic/alias",
                "qic-difs",
                attribute_keys=("DIFS_LexBot",),
                legacy_arns=(
                    "arn:aws:lex:us-west-2:648867426675:bot-alias/TENC0GAVYV/UYGYQNNVXF",
                    "arn:aws:lex:us-west-2:648867426675:bot-alias/WVBWY072XC/9DI2QUQBQT",
                ),
            ),
        ),
    ),
    # SMS Bot (future use)
    LexBotSpec(
        logical_name="SmsBot",
        bot_id="PJ9IGDOXOY",
        bot_name_suffix="sms-bot",
        alias_specs=(
            _alias(
                "lex_sms_bot",
                "lex/sms/alias",
                "sms-bot",
            ),
        ),
    ),
)


def iter_alias_specs() -> Iterator[tuple[LexBotSpec, LexAliasSpec]]:
    """Iterate over every alias while preserving bot context."""
    for bot_spec in LEX_BOT_SPECS:
        for alias_spec in bot_spec.alias_specs:
            yield bot_spec, alias_spec


