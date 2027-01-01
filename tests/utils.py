import http
import logging

import requests
from bs4 import BeautifulSoup
from kubernetes.dynamic.exceptions import ResourceNotFoundError
from ocp_resources.virtual_machine_cluster_instance_types import (
    VirtualMachineClusterInstancetype,
)
from ocp_resources.virtual_machine_cluster_preferences import (
    VirtualMachineClusterPreference,
)
from ocp_resources.virtual_machine_instance_types import VirtualMachineInstancetype
from ocp_resources.virtual_machine_preferences import VirtualMachinePreference
from timeout_sampler import TimeoutExpiredError, TimeoutSampler

from utilities.constants import TIMEOUT_5SEC, TIMEOUT_10MIN
from utilities.virt import VirtualMachineForTests, fedora_vm_body

NUM_TEST_VMS = 3
NOT_PUBLISHED_MESSAGE = (
    "This documentation is a work in progress that aligns to preview releases of the next pending "
    "OpenShift Container Platform version"
)
LOGGER = logging.getLogger(__name__)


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
            instance_type_spec["cpu"]["dedicatedCPUPlacement"] = self.dedicated_cpu_placement
        if self.cpu_model:
            instance_type_spec["cpu"]["model"] = self.cpu_model
        if self.cpu_isolate_emulator_thread is not None:
            instance_type_spec["cpu"]["isolateEmulatorThread"] = self.cpu_isolate_emulator_thread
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


class VirtualMachineInstanceTypeForTest(InstanceTypeCommonFunctionClass, VirtualMachineInstancetype):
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
        """
        Virtual machine instance type creation

        Args:
            name (str): VM name
            namespace (str): Namespace name
            preferred_cpu_topology_value(int): value of cpu field defined in preferredCpuTopology
            memory_requests(str): memory defined in the resources and request spec
            client (DynamicClient, optional): admin client or unprivileged client
            teardown (bool, default: True)
            yaml_file (str, optional): yaml file for the resource
            dedicated_cpu_placement(bool, optional): deploy VMI on a node with enough dedicated pCPUs and pin the vCPUs
            cpu_model(str, optional): CPU model used by the VMI
            cpu_isolate_emulator_thread(bool, optional): dedicated pCPU will be allocated for the VMI
            to place the emulator thread on it
            cpu_numa(dict, optional): settings for the guest NUMA topology
            cpu_realtime(dict, optional): instructs the virt-launcher to tune the VMI for lower latency
            gpus_list(list, optional): defines any GPU devices associated with the instancetype
            host_devices_list(list, optional): defines any HostDevices associated with the instancetype
            io_thread_policy(str, optional): IOThreadsPolicy to be used by the instancetype
            launch_security(dict, optional): LaunchSecurity to be used by the instancetype
            memory_huge_pages(str, optional): hugepage size, for x86_64 architecture valid values are 1Gi and 2Mi
        """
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
            vm_preference_spec.setdefault("clock", {})["preferredTimer"] = self.clock_preferred_timer
        if self.cpu_topology:
            vm_preference_spec["cpu"] = {"preferredCPUTopology": self.cpu_topology}
        if self.devices:
            vm_preference_spec["devices"] = self.devices
        if self.features:
            vm_preference_spec["features"] = self.features
        if self.firmware:
            vm_preference_spec["firmware"] = self.firmware
        if self.machine_type:
            vm_preference_spec["machine"] = {"preferredMachineType": self.machine_type}
        if self.storage_class:
            vm_preference_spec["volumes"] = {"preferredStorageClassName": self.storage_class}
        if self.termination_grace_period:
            vm_preference_spec["preferredTerminationGracePeriodSeconds"] = self.termination_grace_period


class VirtualMachinePreferenceForTest(VirtualMachinePreferenceCommonFunctionClass, VirtualMachinePreference):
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
        machine_type=None,
        storage_class=None,
        termination_grace_period=None,
        **kwargs,
    ):
        """
        Virtual machine preference creation

        Args:
            name (str): VM name
            namespace (str): Namespace name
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
            termination_grace_period (int, optional): seconds to wait until VMI is force terminated after stopping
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
        self.termination_grace_period = termination_grace_period
        super(VirtualMachinePreference, self).__init__(
            name=name,
            namespace=namespace,
            client=client,
            teardown=teardown,
            yaml_file=yaml_file,
            **kwargs,
        )


def create_vms(
    name_prefix,
    namespace_name,
    vm_count=NUM_TEST_VMS,
    client=None,
    ssh=True,
    node_selector_labels=None,
):
    """
    Create n number of fedora vms.

    Args:
        name_prefix (str): prefix to be used to name virtualmachines
        namespace_name (str): Namespace to be used for vm creation
        vm_count (int): Number of vms to be created
        node_selector_labels (str): Labels for node selector.
        client (DynamicClient): DynamicClient object
        ssh (bool): enable SSH on the VM

    Returns:
        list: List of VirtualMachineForTests
    """
    vms_list = []
    for idx in range(vm_count):
        vm_name = f"{name_prefix}-{idx}"
        with VirtualMachineForTests(
            name=vm_name,
            namespace=namespace_name,
            body=fedora_vm_body(name=vm_name),
            node_selector_labels=node_selector_labels,
            teardown=False,
            running=True,
            ssh=ssh,
            client=client,
        ) as vm:
            vms_list.append(vm)
    return vms_list


def wait_for_cr_labels_change(expected_value, component, timeout=TIMEOUT_10MIN):
    """
    Waits for CR metadata.labels to reach expected values

    Args:
        expected_value (dict): expected value for metadata.labels
        component (Resource): Resource object

    Raises:
        TimeoutExpiredError: If the CR's metadata.labels does not match with expected value.
    """
    samplers = TimeoutSampler(
        wait_timeout=timeout,
        sleep=TIMEOUT_5SEC,
        func=lambda: component.labels,
    )
    label = None
    try:
        for label in samplers:
            if label == expected_value:
                LOGGER.info(f"For {component.name}: Found expected spec values: '{expected_value}'")
                return

    except TimeoutExpiredError:
        LOGGER.error(
            f"{component.name}: Timed out waiting for CR labels to reach expected value: '{expected_value}'"
            f" current value:'{label}'"
        )
        raise


class VirtualMachineClusterInstanceTypeForTest(InstanceTypeCommonFunctionClass, VirtualMachineClusterInstancetype):
    def __init__(
        self,
        name,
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
        """
        Virtual machine cluster instance type creation
        Args:
            name (str): VM name
            preferred_cpu_topology_value(int): value of cpu field defined in preferredCpuTopology
            memory_requests(str): memory defined in the resources and request spec
            client (DynamicClient, optional): admin client or unprivileged client
            teardown (bool, default: True)
            yaml_file (str, optional): yaml file for the resource
            dedicated_cpu_placement(bool, optional): deploy VMI on a node with enough dedicated pCPUs and pin the vCPUs
            cpu_model(str, optional): CPU model used by the VMI
            cpu_isolate_emulator_thread(bool, optional): dedicated pCPU will be allocated for the VMI
            to place the emulator thread on it
            cpu_numa(dict, optional): settings for the guest NUMA topology
            cpu_realtime(dict, optional): instructs the virt-launcher to tune the VMI for lower latency
            gpus_list(list, optional): defines any GPU devices associated with the instancetype
            host_devices_list(list, optional): defines any HostDevices associated with the instancetype
            io_thread_policy(str, optional): IOThreadsPolicy to be used by the instancetype
            launch_security(dict, optional): LaunchSecurity to be used by the instancetype
            memory_huge_pages(str, optional): hugepage size, for x86_64 architecture valid values are 1Gi and 2Mi
        """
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
        super(VirtualMachineClusterInstancetype, self).__init__(
            name=name,
            client=client,
            teardown=teardown,
            yaml_file=yaml_file,
            **kwargs,
        )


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
        termination_grace_period=None,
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
            termination_grace_period (int, optional): seconds to wait until VMI is force terminated after stopping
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
        self.termination_grace_period = termination_grace_period
        super(VirtualMachineClusterPreference, self).__init__(
            name=name, client=client, teardown=teardown, yaml_file=yaml_file, **kwargs
        )


def validate_runbook_url_exists(url, alert_name=None, production=False):
    response = requests.get(url, allow_redirects=False)
    LOGGER.info(response)
    if response.status_code != http.HTTPStatus.OK:
        return f"{url} validation failed: {response}"
    if production:
        assert alert_name
        url_link = f"#virt-runbook-{alert_name}"
        if NOT_PUBLISHED_MESSAGE in response.text:
            LOGGER.error(f"{url} found with message {NOT_PUBLISHED_MESSAGE}: {response.content}")
            return f"{url} not published yet."
        soup = BeautifulSoup(response.content)
        for link in soup.findAll("a"):
            url_str = link.get("href")
            if url_str and url_str.endswith(url_link):
                LOGGER.info(f"Alert link is found : {link}")
                return
        LOGGER.warning(f"Alert url {url} not found for alert {alert_name}")
        return f"Alert url {url} not found"


def get_image_from_csv(image_string, csv_related_images):
    for image in csv_related_images:
        if image_string in image["image"]:
            return image["image"]

    raise ResourceNotFoundError(f"no image with the string {image_string} was found in the csv_dict")


def get_image_name_from_csv(image_string, csv_related_images):
    for image in csv_related_images:
        if image_string in image["name"]:
            return image["name"]

    raise ResourceNotFoundError(f"no image with the string {image_string} was found in the csv_dict")
