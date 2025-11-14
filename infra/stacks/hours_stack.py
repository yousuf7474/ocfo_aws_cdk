from typing import Dict

import aws_cdk as cdk
from aws_cdk import Stack, aws_connect as connect, aws_ssm as ssm


class HoursStack(Stack):
    def __init__(
        self,
        scope: cdk.App,
        construct_id: str,
        *,
        project: str,
        environment_name: str,
        connect_instance_arn_ssm_param: str,
        **kwargs,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        instance_arn = ssm.StringParameter.from_string_parameter_attributes(
            self,
            "InstanceIdParam",
            parameter_name=connect_instance_arn_ssm_param,
            simple_name=False,
        ).string_value

        # Simplified business hours definitions matching what flows expect
        self.ccu_hours = connect.CfnHoursOfOperation(
            self,
            "CcuHours",
            instance_arn=instance_arn,
            config=[
                connect.CfnHoursOfOperation.HoursOfOperationConfigProperty(
                    day="MONDAY",
                    start_time=connect.CfnHoursOfOperation.HoursOfOperationTimeSliceProperty(hours=8, minutes=15),
                    end_time=connect.CfnHoursOfOperation.HoursOfOperationTimeSliceProperty(hours=16, minutes=30),
                ),
                connect.CfnHoursOfOperation.HoursOfOperationConfigProperty(
                    day="TUESDAY",
                    start_time=connect.CfnHoursOfOperation.HoursOfOperationTimeSliceProperty(hours=8, minutes=15),
                    end_time=connect.CfnHoursOfOperation.HoursOfOperationTimeSliceProperty(hours=16, minutes=30),
                ),
                connect.CfnHoursOfOperation.HoursOfOperationConfigProperty(
                    day="WEDNESDAY",
                    start_time=connect.CfnHoursOfOperation.HoursOfOperationTimeSliceProperty(hours=8, minutes=15),
                    end_time=connect.CfnHoursOfOperation.HoursOfOperationTimeSliceProperty(hours=16, minutes=30),
                ),
                connect.CfnHoursOfOperation.HoursOfOperationConfigProperty(
                    day="THURSDAY",
                    start_time=connect.CfnHoursOfOperation.HoursOfOperationTimeSliceProperty(hours=8, minutes=15),
                    end_time=connect.CfnHoursOfOperation.HoursOfOperationTimeSliceProperty(hours=16, minutes=30),
                ),
                connect.CfnHoursOfOperation.HoursOfOperationConfigProperty(
                    day="FRIDAY",
                    start_time=connect.CfnHoursOfOperation.HoursOfOperationTimeSliceProperty(hours=8, minutes=15),
                    end_time=connect.CfnHoursOfOperation.HoursOfOperationTimeSliceProperty(hours=16, minutes=30),
                ),
            ],
            name=f"{project}-{environment_name}-ccu-hours",
            time_zone="America/New_York",
        )

        # OFT hours differ slightly (8:00 AM – 4:30 PM)
        self.oft_hours = connect.CfnHoursOfOperation(
            self,
            "OftHours",
            instance_arn=instance_arn,
            config=[
                connect.CfnHoursOfOperation.HoursOfOperationConfigProperty(
                    day="MONDAY",
                    start_time=connect.CfnHoursOfOperation.HoursOfOperationTimeSliceProperty(hours=8, minutes=0),
                    end_time=connect.CfnHoursOfOperation.HoursOfOperationTimeSliceProperty(hours=16, minutes=30),
                ),
                connect.CfnHoursOfOperation.HoursOfOperationConfigProperty(
                    day="TUESDAY",
                    start_time=connect.CfnHoursOfOperation.HoursOfOperationTimeSliceProperty(hours=8, minutes=0),
                    end_time=connect.CfnHoursOfOperation.HoursOfOperationTimeSliceProperty(hours=16, minutes=30),
                ),
                connect.CfnHoursOfOperation.HoursOfOperationConfigProperty(
                    day="WEDNESDAY",
                    start_time=connect.CfnHoursOfOperation.HoursOfOperationTimeSliceProperty(hours=8, minutes=0),
                    end_time=connect.CfnHoursOfOperation.HoursOfOperationTimeSliceProperty(hours=16, minutes=30),
                ),
                connect.CfnHoursOfOperation.HoursOfOperationConfigProperty(
                    day="THURSDAY",
                    start_time=connect.CfnHoursOfOperation.HoursOfOperationTimeSliceProperty(hours=8, minutes=0),
                    end_time=connect.CfnHoursOfOperation.HoursOfOperationTimeSliceProperty(hours=16, minutes=30),
                ),
                connect.CfnHoursOfOperation.HoursOfOperationConfigProperty(
                    day="FRIDAY",
                    start_time=connect.CfnHoursOfOperation.HoursOfOperationTimeSliceProperty(hours=8, minutes=0),
                    end_time=connect.CfnHoursOfOperation.HoursOfOperationTimeSliceProperty(hours=16, minutes=30),
                ),
            ],
            name=f"{project}-{environment_name}-oft-hours",
            time_zone="America/New_York",
        )

        self.ccu_hours_param = ssm.StringParameter(
            self,
            "CcuHoursParam",
            parameter_name=f"/connect/{project}/{environment_name}/hours/ccu",
            string_value=self.ccu_hours.attr_hours_of_operation_arn,
        )
        self.ccu_hours_id_param = ssm.StringParameter(
            self,
            "CcuHoursIdParam",
            parameter_name=f"/connect/{project}/{environment_name}/hours/ccu/id",
            string_value=self.ccu_hours.ref,
        )
        self.oft_hours_param = ssm.StringParameter(
            self,
            "OftHoursParam",
            parameter_name=f"/connect/{project}/{environment_name}/hours/oft",
            string_value=self.oft_hours.attr_hours_of_operation_arn,
        )
        self.oft_hours_id_param = ssm.StringParameter(
            self,
            "OftHoursIdParam",
            parameter_name=f"/connect/{project}/{environment_name}/hours/oft/id",
            string_value=self.oft_hours.ref,
        )

        # OCIO Service Desk hours (8:00 AM – 5:00 PM)
        self.ocio_hours = connect.CfnHoursOfOperation(
            self,
            "OcioHours",
            instance_arn=instance_arn,
            config=[
                connect.CfnHoursOfOperation.HoursOfOperationConfigProperty(
                    day="MONDAY",
                    start_time=connect.CfnHoursOfOperation.HoursOfOperationTimeSliceProperty(hours=8, minutes=0),
                    end_time=connect.CfnHoursOfOperation.HoursOfOperationTimeSliceProperty(hours=17, minutes=0),
                ),
                connect.CfnHoursOfOperation.HoursOfOperationConfigProperty(
                    day="TUESDAY",
                    start_time=connect.CfnHoursOfOperation.HoursOfOperationTimeSliceProperty(hours=8, minutes=0),
                    end_time=connect.CfnHoursOfOperation.HoursOfOperationTimeSliceProperty(hours=17, minutes=0),
                ),
                connect.CfnHoursOfOperation.HoursOfOperationConfigProperty(
                    day="WEDNESDAY",
                    start_time=connect.CfnHoursOfOperation.HoursOfOperationTimeSliceProperty(hours=8, minutes=0),
                    end_time=connect.CfnHoursOfOperation.HoursOfOperationTimeSliceProperty(hours=17, minutes=0),
                ),
                connect.CfnHoursOfOperation.HoursOfOperationConfigProperty(
                    day="THURSDAY",
                    start_time=connect.CfnHoursOfOperation.HoursOfOperationTimeSliceProperty(hours=8, minutes=0),
                    end_time=connect.CfnHoursOfOperation.HoursOfOperationTimeSliceProperty(hours=17, minutes=0),
                ),
                connect.CfnHoursOfOperation.HoursOfOperationConfigProperty(
                    day="FRIDAY",
                    start_time=connect.CfnHoursOfOperation.HoursOfOperationTimeSliceProperty(hours=8, minutes=0),
                    end_time=connect.CfnHoursOfOperation.HoursOfOperationTimeSliceProperty(hours=17, minutes=0),
                ),
            ],
            name=f"{project}-{environment_name}-ocio-hours",
            time_zone="America/New_York",
        )

        self.ocio_hours_param = ssm.StringParameter(
            self,
            "OcioHoursParam",
            parameter_name=f"/connect/{project}/{environment_name}/hours/ocio",
            string_value=self.ocio_hours.attr_hours_of_operation_arn,
        )
        self.ocio_hours_id_param = ssm.StringParameter(
            self,
            "OcioHoursIdParam",
            parameter_name=f"/connect/{project}/{environment_name}/hours/ocio/id",
            string_value=self.ocio_hours.ref,
        )

        # OFT-Unclaimed Property - Callback Hours (used by OFT Customer Queue flow)
        # Same hours as OFT but may differ in practice - using same config for now
        self.oft_callback_hours = connect.CfnHoursOfOperation(
            self,
            "OftCallbackHours",
            instance_arn=instance_arn,
            config=[
                connect.CfnHoursOfOperation.HoursOfOperationConfigProperty(
                    day="MONDAY",
                    start_time=connect.CfnHoursOfOperation.HoursOfOperationTimeSliceProperty(hours=8, minutes=0),
                    end_time=connect.CfnHoursOfOperation.HoursOfOperationTimeSliceProperty(hours=16, minutes=30),
                ),
                connect.CfnHoursOfOperation.HoursOfOperationConfigProperty(
                    day="TUESDAY",
                    start_time=connect.CfnHoursOfOperation.HoursOfOperationTimeSliceProperty(hours=8, minutes=0),
                    end_time=connect.CfnHoursOfOperation.HoursOfOperationTimeSliceProperty(hours=16, minutes=30),
                ),
                connect.CfnHoursOfOperation.HoursOfOperationConfigProperty(
                    day="WEDNESDAY",
                    start_time=connect.CfnHoursOfOperation.HoursOfOperationTimeSliceProperty(hours=8, minutes=0),
                    end_time=connect.CfnHoursOfOperation.HoursOfOperationTimeSliceProperty(hours=16, minutes=30),
                ),
                connect.CfnHoursOfOperation.HoursOfOperationConfigProperty(
                    day="THURSDAY",
                    start_time=connect.CfnHoursOfOperation.HoursOfOperationTimeSliceProperty(hours=8, minutes=0),
                    end_time=connect.CfnHoursOfOperation.HoursOfOperationTimeSliceProperty(hours=16, minutes=30),
                ),
                connect.CfnHoursOfOperation.HoursOfOperationConfigProperty(
                    day="FRIDAY",
                    start_time=connect.CfnHoursOfOperation.HoursOfOperationTimeSliceProperty(hours=8, minutes=0),
                    end_time=connect.CfnHoursOfOperation.HoursOfOperationTimeSliceProperty(hours=16, minutes=30),
                ),
            ],
            name=f"{project}-{environment_name}-oft-callback-hours",
            time_zone="America/New_York",
        )

        self.oft_callback_hours_param = ssm.StringParameter(
            self,
            "OftCallbackHoursParam",
            parameter_name=f"/connect/{project}/{environment_name}/hours/oft/callback",
            string_value=self.oft_callback_hours.attr_hours_of_operation_arn,
        )
        self.oft_callback_hours_id_param = ssm.StringParameter(
            self,
            "OftCallbackHoursIdParam",
            parameter_name=f"/connect/{project}/{environment_name}/hours/oft/callback/id",
            string_value=self.oft_callback_hours.ref,
        )


