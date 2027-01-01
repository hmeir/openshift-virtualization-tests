from ocp_resources.utils import LOGGER, TimeoutExpiredError, TimeoutSampler
from ocp_resources.virtual_machine_instance_types import VirtualMachineInstancetype
from ocp_resources.virtual_machine_preferences import VirtualMachinePreference
from ocp_utilities.infra import cluster_resource

from utilities.constants import TIMEOUT_10MIN
from utilities.virt import VirtualMachineForTests, fedora_vm_body

NUM_TEST_VMS = 3


class InstanceTypeCommonFunctionClass:
    """Class for functions sharing the same functions of cluster/instanceType"""

    def __init__(self):
        if type(self) is InstanceTypeCommonFunctionClass:
            raise NotImplementedError(
                "InstanceTypeCommonFunctionClass is an abstract class and cannot be instantiated directly, You can use "
                "it by creating the VirtualMachineInstanceTypeForTest/VirtualMachineClusterInstanceTypeForTest class"
            )

    def to_dict(self):
        # Will call Resource/NamespacedResource function depending on the inherited class:
        # VirtualMachineInstanceTypeForTest/VirtualMachineClusterInstanceTypeForTest
        super().to_dict()
        instance_type_spec = {
            "cpu": {"guest": self.preferred_cpu_topology_value},
            "memory": {"guest": self.memory_requests},
        }
        self.add_optional_spec(instance_type_spec=instance_type_spec)
        self.res["spec"] = instance_type_spec

    def add_optional_spec(self, instance_type_spec):
        if self.dedicated_cpu_placement is not None:
            instance_type_spec["cpu"]["dedicatedCPUPlacement"] = (
                self.dedicated_cpu_placement
            )
        if self.cpu_model:
            instance_type_spec["cpu"]["model"] = self.cpu_model
        if self.cpu_isolate_emulator_thread is not None:
            instance_type_spec["cpu"]["isolateEmulatorThread"] = (
                self.cpu_isolate_emulator_thread
            )
        if self.cpu_numa:
            instance_type_spec["cpu"]["numa"] = self.cpu_numa
        if self.cpu_realtime:
            instance_type_spec["cpu"]["realtime"] = self.cpu_realtime
        if self.gpus_list:
            instance_type_spec["gpus"] = self.gpus_list
        if self.host_devices_list:
            instance_type_spec["hostDevices"] = self.host_devices_list
        if self.io_thread_policy:
            instance_type_spec["ioThreadsPolicy"] = self.io_thread_policy
        if self.launch_security:
            instance_type_spec["launchSecurity"] = self.launch_security
        if self.memory_huge_pages:
            instance_type_spec["memory"]["hugepages"] = self.memory_huge_pages


class VirtualMachineInstanceTypeForTest(
    InstanceTypeCommonFunctionClass, VirtualMachineInstancetype
):
    def __init__(
        self,
        name,
        namespace,
        preferred_cpu_topology_value,
        memory_requests,
        client=None,
        teardown=True,
        yaml_file=None,
        dedicated_cpu_placement=None,
        cpu_model=None,
        cpu_isolate_emulator_thread=None,
        cpu_numa=None,
        cpu_realtime=None,
        gpus_list=None,
        host_devices_list=None,
        io_thread_policy=None,
        launch_security=None,
        memory_huge_pages=None,
        **kwargs,
    ):
        self.preferred_cpu_topology_value = preferred_cpu_topology_value
        self.memory_requests = memory_requests
        self.dedicated_cpu_placement = dedicated_cpu_placement
        self.cpu_model = cpu_model
        self.cpu_isolate_emulator_thread = cpu_isolate_emulator_thread
        self.cpu_numa = cpu_numa
        self.cpu_realtime = cpu_realtime
        self.gpus_list = gpus_list
        self.host_devices_list = host_devices_list
        self.io_thread_policy = io_thread_policy
        self.launch_security = launch_security
        self.memory_huge_pages = memory_huge_pages
        super(VirtualMachineInstancetype, self).__init__(
            name=name,
            namespace=namespace,
            client=client,
            teardown=teardown,
            yaml_file=yaml_file,
            **kwargs,
        )


class VirtualMachinePreferenceCommonFunctionClass:
    def __init__(self):
        if isinstance(self, VirtualMachinePreferenceCommonFunctionClass):
            raise NotImplementedError(
                "VirtualMachinePreferenceCommonFunctionClass is an abstract class and cannot be instantiated directly, "
                "You can use it by creating the "
                "VirtualMachinePreferenceForTest/VirtualMachineClusterPreferenceForTest class"
            )

    def to_dict(self):
        # Will call Resource/NamespacedResource function depending on the inherited class:
        # VirtualMachinePreferenceForTest/VirtualMachineClusterPreferenceForTest
        super().to_dict()
        if not self.yaml_file:
            vm_preference_spec = {}
            self.add_optional_spec(vm_preference_spec=vm_preference_spec)
            self.res["spec"] = vm_preference_spec

    def add_optional_spec(self, vm_preference_spec):
        if self.clock_timezone or self.clock_utc_seconds_offset:
            vm_preference_spec["clock"] = {
                "preferredClockOffset": {
                    "timezone": self.clock_timezone,
                    "utc": {"offsetSeconds": self.clock_utc_seconds_offset},
                }
            }
        if self.clock_preferred_timer:
            vm_preference_spec.setdefault("clock", {})["preferredTimer"] = (
                self.clock_preferred_timer
            )
        if self.cpu_topology:
            vm_preference_spec["cpu"] = {"preferredCPUTopology": self.cpu_topology}
        if self.devices:
            vm_preference_spec["devices"] = self.devices
        if self.features:
            vm_preference_spec["features"] = self.features
        if self.firmware:
            vm_preference_spec["firmware"] = self.firmware
        if self.machine:
            vm_preference_spec["machine"] = self.machine
        if self.storage_class:
            vm_preference_spec["volumes"] = {
                "preferredStorageClassName": self.storage_class
            }


class VirtualMachinePreferenceForTest(
    VirtualMachinePreferenceCommonFunctionClass, VirtualMachinePreference
):
    def __init__(
        self,
        name,
        namespace,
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
        machine=None,
        storage_class=None,
        **kwargs,
    ):
        self.clock_timezone = clock_timezone
        self.clock_utc_seconds_offset = clock_utc_seconds_offset
        self.clock_preferred_timer = clock_preferred_timer
        self.cpu_topology = cpu_topology
        self.devices = devices
        self.features = features
        self.firmware = firmware
        self.machine = machine
        self.storage_class = storage_class
        super(VirtualMachinePreference, self).__init__(
            name=name,
            namespace=namespace,
            client=client,
            teardown=teardown,
            yaml_file=yaml_file,
            **kwargs,
        )


def create_vms(
    name_prefix, namespace_name, vm_count=NUM_TEST_VMS, client=None, ssh=True
):
    """
    Create n number of fedora vms.

    Args:
        name_prefix (str): prefix to be used to name virtualmachines
        namespace_name (str): Namespace to be used for vm creation
        vm_count (int): Number of vms to be created
        client (DynamicClient): DynamicClient object
        ssh (bool): enable SSH on the VM

    Returns:
        list: List of VirtualMachineForTests
    """
    vms_list = []
    for idx in range(vm_count):
        vm_name = f"{name_prefix}-{idx}"
        with cluster_resource(VirtualMachineForTests)(
            name=vm_name,
            namespace=namespace_name,
            body=fedora_vm_body(name=vm_name),
            teardown=False,
            running=True,
            ssh=ssh,
            client=client,
        ) as vm:
            vms_list.append(vm)
    return vms_list


def wait_for_cr_labels_change(expected_value, component):
    """
    Waits for CR metadata.labels to reach expected values

    Args:
        expected_value (dict): expected value for metadata.labels
        component (Resource): Resource object

    Returns:
        bool: Indicates a match is found

    Raises:
        TimeoutExpiredError: If the CR's metadata.labels does not match with expected value.
    """
    samplers = TimeoutSampler(
        wait_timeout=TIMEOUT_10MIN,
        sleep=5,
        func=lambda: component.instance.metadata.labels,
    )
    label = None
    try:
        for label in samplers:
            if label == expected_value:
                LOGGER.info(
                    f"For {component.name}: Found expected spec values: '{expected_value}'"
                )
                return True

    except TimeoutExpiredError:
        LOGGER.error(
            f"{component.name}: Timed out waiting for CR labels to reach expected value: '{expected_value}'"
            f" current value:'{label}'"
        )
        raise
