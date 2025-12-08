from __future__ import annotations

from typing import Dict, Iterable, List

import aws_cdk as cdk
from aws_cdk import Stack, aws_connect as connect, aws_ssm as ssm


def _nyc_schedule(start_hour: int, start_minute: int, end_hour: int, end_minute: int) -> List[connect.CfnHoursOfOperation.HoursOfOperationConfigProperty]:
    """Helper to build a Monday–Friday schedule."""
    props: List[connect.CfnHoursOfOperation.HoursOfOperationConfigProperty] = []
    for day in ("MONDAY", "TUESDAY", "WEDNESDAY", "THURSDAY", "FRIDAY"):
        props.append(
            connect.CfnHoursOfOperation.HoursOfOperationConfigProperty(
                day=day,
                start_time=connect.CfnHoursOfOperation.HoursOfOperationTimeSliceProperty(hours=start_hour, minutes=start_minute),
                end_time=connect.CfnHoursOfOperation.HoursOfOperationTimeSliceProperty(hours=end_hour, minutes=end_minute),
            )
        )
    return props


class HoursStack(Stack):
    """Creates only the hours-of-operation resources needed for a given project profile."""

    _ALL_KEYS = frozenset({
        "ccu", "ccu_callback",
        "oft", "oft_callback",
        "ocio", "ocio_callback",
        "difs", "difs_callback",
        "sd_callback",
    })

    def __init__(
        self,
        scope: cdk.App,
        construct_id: str,
        *,
        project: str,
        environment_name: str,
        connect_instance_arn_ssm_param: str,
        enabled_hours: Iterable[str] | None = None,
        **kwargs,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        instance_arn = ssm.StringParameter.from_string_parameter_attributes(
            self,
            "InstanceIdParam",
            parameter_name=connect_instance_arn_ssm_param,
            simple_name=False,
        ).string_value

        # Use provided whitelist if it's not None, otherwise default to all hours
        # Note: Empty iterable means "no hours" - don't confuse with None (all hours)
        requested_hours = set(enabled_hours if enabled_hours is not None else self._ALL_KEYS)
        unknown = requested_hours - self._ALL_KEYS
        if unknown:
            raise ValueError(f"Unsupported hours keys requested: {', '.join(sorted(unknown))}")

        self.hours_param_names: Dict[str, str] = {}
        self.hours_id_param_names: Dict[str, str] = {}
        self.hours_arn_by_key: Dict[str, str] = {}

        def _ssm_path(suffix: str) -> str:
            return f"/connect/{project}/{environment_name}/{suffix}"

        def _create_hours(
            *,
            key: str,
            logical_id: str,
            display_name: str,
            ssm_suffix: str,
            config: List[connect.CfnHoursOfOperation.HoursOfOperationConfigProperty],
            time_zone: str = "America/New_York",
        ) -> connect.CfnHoursOfOperation:
            resource = connect.CfnHoursOfOperation(
                self,
                logical_id,
                instance_arn=instance_arn,
                name=display_name,
                config=config,
                time_zone=time_zone,
            )
            arn_param = ssm.StringParameter(
                self,
                f"{logical_id}ArnParam",
                parameter_name=_ssm_path(ssm_suffix),
                string_value=resource.attr_hours_of_operation_arn,
            )
            id_param = ssm.StringParameter(
                self,
                f"{logical_id}IdParam",
                parameter_name=_ssm_path(f"{ssm_suffix}/id"),
                string_value=resource.ref,
            )
            self.hours_param_names[key] = arn_param.parameter_name
            self.hours_id_param_names[key] = id_param.parameter_name
            self.hours_arn_by_key[key] = resource.attr_hours_of_operation_arn
            return resource

        # CCU weekday hours (08:15–16:30 ET)
        self.ccu_hours = None
        if "ccu" in requested_hours:
            self.ccu_hours = _create_hours(
                key="ccu",
                logical_id="CcuHours",
                display_name="CCU-Hours",
                ssm_suffix="hours/ccu",
                config=_nyc_schedule(8, 15, 16, 30),
            )

        self.ccu_callback_hours = None
        if "ccu_callback" in requested_hours:
            self.ccu_callback_hours = _create_hours(
                key="ccu_callback",
                logical_id="CcuCallbackHours",
                display_name="CCU-Callback-Hours",
                ssm_suffix="hours/ccu/callback",
                config=_nyc_schedule(8, 15, 16, 30),
            )

        # OFT weekday hours (08:00–16:30 ET)
        self.oft_hours = None
        if "oft" in requested_hours:
            self.oft_hours = _create_hours(
                key="oft",
                logical_id="OftHours",
                display_name="OFT-Hours",
                ssm_suffix="hours/oft",
                config=_nyc_schedule(8, 0, 16, 30),
            )

        self.oft_callback_hours = None
        if "oft_callback" in requested_hours:
            self.oft_callback_hours = _create_hours(
                key="oft_callback",
                logical_id="OftCallbackHours",
                display_name="OFT-Callback-Hours",
                ssm_suffix="hours/oft/callback",
                config=_nyc_schedule(8, 0, 16, 30),
            )

        # OCIO Service Desk weekday hours (08:00–17:00 ET)
        self.ocio_hours = None
        if "ocio" in requested_hours:
            self.ocio_hours = _create_hours(
                key="ocio",
                logical_id="OcioHours",
                display_name="OCIO-Hours",
                ssm_suffix="hours/ocio",
                config=_nyc_schedule(8, 0, 17, 0),
            )

        self.ocio_callback_hours = None
        if "ocio_callback" in requested_hours:
            self.ocio_callback_hours = _create_hours(
                key="ocio_callback",
                logical_id="OcioCallbackHours",
                display_name="OCIO-Callback-Hours",
                ssm_suffix="hours/ocio/callback",
                config=_nyc_schedule(8, 0, 17, 0),
            )

        # DIFS weekday hours (08:30–16:30 ET)
        self.difs_hours = None
        if "difs" in requested_hours:
            self.difs_hours = _create_hours(
                key="difs",
                logical_id="DifsHours",
                display_name="DIFS-Hours",
                ssm_suffix="hours/difs",
                config=_nyc_schedule(8, 30, 16, 30),
            )

        self.difs_callback_hours = None
        if "difs_callback" in requested_hours:
            self.difs_callback_hours = _create_hours(
                key="difs_callback",
                logical_id="DifsCallbackHours",
                display_name="DIFS-Callback-Hours",
                ssm_suffix="hours/difs/callback",
                config=_nyc_schedule(8, 30, 16, 30),
            )

        # Service Desk Callback hours (alias for ocio_callback, same schedule)
        self.sd_callback_hours = None
        if "sd_callback" in requested_hours:
            self.sd_callback_hours = _create_hours(
                key="sd_callback",
                logical_id="SdCallbackHours",
                display_name="SD-Callback-Hours",
                ssm_suffix="hours/sd/callback",
                config=_nyc_schedule(8, 0, 17, 0),
            )

