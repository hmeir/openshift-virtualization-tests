from ocp_resources.resource import Resource
from ocp_resources.virtual_machine_cluster_preferences import (
    VirtualMachineClusterPreference,
)

from tests.utils import VirtualMachinePreferenceCommonFunctionClass


def get_mismatch_vendor_label(resources_list):
    failed_labels = {}
    for resource in resources_list:
        vendor_label = resource.labels[
            f"{Resource.ApiGroup.INSTANCETYPE_KUBEVIRT_IO}/vendor"
        ]
        if vendor_label != "redhat.com":
            failed_labels[resource.name] = vendor_label
    return failed_labels


def assert_mismatch_vendor_label(resources_list):
    failed_labels = get_mismatch_vendor_label(resources_list=resources_list)
    assert (
        not failed_labels
    ), f"The following resources have miss match vendor label: {failed_labels}"


class VirtualMachineClusterPreferenceForTest(
    VirtualMachinePreferenceCommonFunctionClass, VirtualMachineClusterPreference
):
    def __init__(
        self,
        name,
        client=None,
        teardown=True,
        yaml_file=None,
        clock_timezone=None,
        clock_utc_seconds_offset=None,
        clock_preferred_timer=None,
        cpu_topology=None,
        devices=None,
        features=None,
        firmware=None,
        machine_type=None,
        storage_class=None,
        **kwargs,
    ):
        """
        Virtual machine cluster preference creation

        Args:
            name (str): VM name
            client (:obj:`DynamicClient`, optional): admin client or unprivileged client
            teardown (bool, default: True)
            yaml_file (str, optional): yaml file for the resource
            clock_timezone (str, optional): preferred time zone
            clock_utc_seconds_offset (int, optional): preferred offset in seconds relative to UTC
            clock_preferred_timer (dict, optional): preferences of timers attached to the vmi
            cpu_topology (str, optional): preferred CPU topology
            devices (dict, optional): preferences associated with the Devices attribute of a VMI DomainSpec
            features (dict, optional): preferences associated with the Features attribute of a VMI DomainSpec
            firmware (dict, optional): preferences associated with the Firmware attribute of a VMI DomainSpec
            machine_type (str, optional): preferred machine type to use
            storage_class (str, optional): preferred storage class name to use
        """
        self.clock_timezone = clock_timezone
        self.clock_utc_seconds_offset = clock_utc_seconds_offset
        self.clock_preferred_timer = clock_preferred_timer
        self.cpu_topology = cpu_topology
        self.devices = devices
        self.features = features
        self.firmware = firmware
        self.machine_type = machine_type
        self.storage_class = storage_class
        super(VirtualMachineClusterPreference, self).__init__(
            name=name, client=client, teardown=teardown, yaml_file=yaml_file, **kwargs
        )
