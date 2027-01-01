import logging
import shlex

import pytest
from kubernetes.dynamic.exceptions import UnprocessibleEntityError
from ocp_resources.template import Template
from ocp_resources.virtual_machine_instance_migration import VirtualMachineInstanceMigration
from ocp_resources.virtual_machine_snapshot import VirtualMachineSnapshot
from pyhelper_utils.shell import run_ssh_commands
from pytest_testconfig import config as py_config
from timeout_sampler import TimeoutExpiredError, TimeoutSampler

from tests.compute.virt.utils import hotplug_resource, hotplug_resource_and_wait_hotplug_migration_finish
from utilities.constants import TIMEOUT_1SEC, TIMEOUT_10SEC, Images
from utilities.virt import (
    VirtualMachineForTestsFromTemplate,
    migrate_vm_and_verify,
    restart_vm_wait_for_running_vm,
    running_vm,
)

pytestmark = pytest.mark.usefixtures(
    "skip_when_one_node", "skip_if_no_common_modern_cpu", "skip_access_mode_rwo_scope_module"
)


LOGGER = logging.getLogger(__name__)
TESTS_CLASS_NAME = "TestCPUHotPlug"

ONE_CPU_CORE = 1
ONE_CPU_THREAD = 1
FOUR_CPU_SOCKETS = 4
SIX_CPU_SOCKETS = 6
EIGHT_CPU_SOCKETS = 8
TEN_CPU_SOCKETS = 10

FOUR_GI_MEMORY = "4Gi"
FIVE_GI_MEMORY = "5Gi"
SIX_GI_MEMORY = "6Gi"
TEN_GI_MEMORY = "10Gi"
TWELVE_GI_MEMORY = "12Gi"


def clean_up_migration_jobs(client, vm):
    for migration_job in VirtualMachineInstanceMigration.get(dyn_client=client, namespace=vm.namespace):
        migration_job.clean_up()


def get_os_cpu_count(vm):
    if "windows" in vm.name:
        cmd = shlex.split("echo %NUMBER_OF_PROCESSORS%")
    else:
        cmd = shlex.split("nproc --all")
    return int(run_ssh_commands(host=vm.ssh_exec, commands=cmd)[0].strip())


def get_os_memory_value(vm):
    cmd = shlex.split("awk \"'{print$2/1024/1024;exit}'\" /proc/meminfo")
    meminfo = run_ssh_commands(host=vm.ssh_exec, commands=cmd)[0].strip()
    return f"{round(float(meminfo))}Gi"


def assert_guest_os_cpu_count(vm, spec_cpu_amount):
    guest_os_cpu_amount = get_os_cpu_count(vm=vm)
    assert (
        guest_os_cpu_amount == spec_cpu_amount
    ), f"Wrong amount of CPUs! Guest: {guest_os_cpu_amount}; VMI: {spec_cpu_amount}"


def assert_guest_os_memory_amount(vm, spec_memory_amount):
    guest_os_memory_amount = get_os_memory_value(vm=vm)
    assert (
        guest_os_memory_amount == spec_memory_amount
    ), f"Wrong amount of memory! Guest: {guest_os_memory_amount}; VMI: {spec_memory_amount}"


def assert_restart_required_codition(vm, expected_message):
    def _get_restart_required_codition(vm):
        return [condition for condition in vm.instance.status.conditions if condition.type == "RestartRequired"][0]

    sampler = TimeoutSampler(
        wait_timeout=TIMEOUT_10SEC,
        sleep=TIMEOUT_1SEC,
        func=_get_restart_required_codition,
        vm=vm,
    )
    try:
        for sample in sampler:
            if sample and sample.message == expected_message:
                return
    except TimeoutExpiredError:
        LOGGER.error("No RestartRequired condition found on VM!")
        raise


@pytest.fixture(scope="class")
def hotplug_vm(
    request,
    namespace,
    unprivileged_client,
    golden_image_data_source_scope_class,
    modern_cpu_for_migration,
):
    with VirtualMachineForTestsFromTemplate(
        name=request.param["vm_name"],
        labels=Template.generate_template_labels(**request.param["template_labels"]),
        namespace=namespace.name,
        client=unprivileged_client,
        data_source=golden_image_data_source_scope_class,
        cpu_max_sockets=EIGHT_CPU_SOCKETS,
        memory_max_guest=TEN_GI_MEMORY,
        cpu_sockets=FOUR_CPU_SOCKETS,
        cpu_threads=ONE_CPU_THREAD,
        cpu_cores=ONE_CPU_CORE,
        memory_guest=FOUR_GI_MEMORY,
        cpu_model=modern_cpu_for_migration,
    ) as vm:
        running_vm(vm=vm)
        yield vm


@pytest.fixture(scope="class")
def hotplug_vm_snapshot(hotplug_vm):
    with VirtualMachineSnapshot(
        name=f"{hotplug_vm.name}-snapshot",
        namespace=hotplug_vm.namespace,
        vm_name=hotplug_vm.name,
    ) as snapshot:
        snapshot.wait_snapshot_done()
        yield snapshot


@pytest.fixture()
def hotplugged_four_sockets(hotplug_vm):
    hotplug_resource(vm=hotplug_vm, sockets=FOUR_CPU_SOCKETS)


@pytest.fixture()
def hotplugged_six_sockets(hotplug_vm, unprivileged_client):
    hotplug_resource_and_wait_hotplug_migration_finish(
        vm=hotplug_vm, client=unprivileged_client, sockets=SIX_CPU_SOCKETS
    )
    yield
    clean_up_migration_jobs(client=unprivileged_client, vm=hotplug_vm)


@pytest.fixture()
def hotplugged_four_gi_memory(hotplug_vm):
    hotplug_resource(vm=hotplug_vm, memory_guest=FOUR_GI_MEMORY)


@pytest.fixture()
def hotplugged_five_gi_memory(hotplug_vm, unprivileged_client):
    hotplug_resource_and_wait_hotplug_migration_finish(
        vm=hotplug_vm, client=unprivileged_client, memory_guest=FIVE_GI_MEMORY
    )
    yield
    clean_up_migration_jobs(client=unprivileged_client, vm=hotplug_vm)


@pytest.fixture()
def hotplugged_six_gi_memory(hotplug_vm, unprivileged_client):
    hotplug_resource_and_wait_hotplug_migration_finish(
        vm=hotplug_vm, client=unprivileged_client, memory_guest=SIX_GI_MEMORY
    )
    yield
    clean_up_migration_jobs(client=unprivileged_client, vm=hotplug_vm)


@pytest.mark.parametrize(
    "golden_image_data_volume_scope_class, hotplug_vm",
    [
        pytest.param(
            {
                "dv_name": "dv-rhel-latest-vm",
                "image": py_config["latest_rhel_os_dict"]["image_path"],
                "storage_class": py_config["default_storage_class"],
                "dv_size": Images.Rhel.DEFAULT_DV_SIZE,
            },
            {
                "template_labels": py_config["latest_rhel_os_dict"]["template_labels"],
                "vm_name": "rhel-latest-cpu-hotplug-vm",
            },
            id="RHEL-VM",
        ),
        pytest.param(
            {
                "dv_name": "dv-windows-latest-vm",
                "image": py_config["latest_windows_os_dict"]["image_path"],
                "storage_class": py_config["default_storage_class"],
                "dv_size": Images.Windows.DEFAULT_DV_SIZE,
            },
            {
                "template_labels": py_config["latest_windows_os_dict"]["template_labels"],
                "vm_name": "windows-latest-cpu-hotplug-vm",
            },
            id="WIN-VM",
        ),
    ],
    indirect=True,
)
class TestCPUHotPlug:
    @pytest.mark.dependency(name=f"{TESTS_CLASS_NAME}::hotplug_cpu")
    @pytest.mark.polarion("CNV-10695")
    def test_hotplug_cpu(self, hotplugged_six_sockets, hotplug_vm):
        assert_guest_os_cpu_count(vm=hotplug_vm, spec_cpu_amount=SIX_CPU_SOCKETS)

    @pytest.mark.dependency(depends=[f"{TESTS_CLASS_NAME}::hotplug_cpu"])
    @pytest.mark.polarion("CNV-10696")
    def test_migrate_snapshot_hotplugged_vm(self, hotplug_vm_snapshot, hotplug_vm):
        migrate_vm_and_verify(vm=hotplug_vm, check_ssh_connectivity=True)

    @pytest.mark.dependency(depends=[f"{TESTS_CLASS_NAME}::hotplug_cpu"])
    @pytest.mark.polarion("CNV-10697")
    def test_restart_hotplugged_vm(self, hotplug_vm):
        restart_vm_wait_for_running_vm(vm=hotplug_vm)

    @pytest.mark.dependency(depends=[f"{TESTS_CLASS_NAME}::hotplug_cpu"])
    @pytest.mark.polarion("CNV-10698")
    def test_decrease_cpu_value(self, hotplugged_four_sockets, hotplug_vm):
        assert_restart_required_codition(
            vm=hotplug_vm, expected_message="Reduction of CPU socket count requires a restart"
        )

    @pytest.mark.dependency(depends=[f"{TESTS_CLASS_NAME}::hotplug_cpu"])
    @pytest.mark.polarion("CNV-10699")
    def test_hotplug_cpu_above_max_value(self, hotplug_vm):
        with pytest.raises(UnprocessibleEntityError):
            hotplug_resource(vm=hotplug_vm, sockets=TEN_CPU_SOCKETS)
            pytest.fail("Socket value set higher then max value!")


@pytest.mark.parametrize(
    "golden_image_data_volume_scope_class, hotplug_vm",
    [
        pytest.param(
            {
                "dv_name": "dv-rhel-latest-vm",
                "image": py_config["latest_rhel_os_dict"]["image_path"],
                "storage_class": py_config["default_storage_class"],
                "dv_size": Images.Rhel.DEFAULT_DV_SIZE,
            },
            {
                "template_labels": py_config["latest_rhel_os_dict"]["template_labels"],
                "vm_name": "rhel-latest-memory-hotplug-vm",
            },
            id="RHEL-VM",
        ),
    ],
    indirect=True,
)
class TestMemoryHotPlug:
    @pytest.mark.dependency(name=f"{TESTS_CLASS_NAME}::hotplug_memory")
    @pytest.mark.polarion("CNV-10676")
    def test_hotplug_memory(self, hotplugged_six_gi_memory, hotplug_vm):
        assert_guest_os_memory_amount(vm=hotplug_vm, spec_memory_amount=SIX_GI_MEMORY)

    @pytest.mark.dependency(depends=[f"{TESTS_CLASS_NAME}::hotplug_memory"])
    @pytest.mark.polarion("CNV-10677")
    def test_migrate_snapshot_hotplugged_vm(self, hotplug_vm_snapshot, hotplug_vm):
        migrate_vm_and_verify(vm=hotplug_vm, check_ssh_connectivity=True)

    @pytest.mark.dependency(depends=[f"{TESTS_CLASS_NAME}::hotplug_memory"])
    @pytest.mark.polarion("CNV-10679")
    def test_decrease_memory_value(self, hotplugged_five_gi_memory, hotplug_vm):
        assert_guest_os_memory_amount(vm=hotplug_vm, spec_memory_amount=FIVE_GI_MEMORY)

    @pytest.mark.dependency(depends=[f"{TESTS_CLASS_NAME}::hotplug_memory"])
    @pytest.mark.polarion("CNV-10678")
    def test_restart_hotplugged_vm(self, hotplug_vm):
        restart_vm_wait_for_running_vm(vm=hotplug_vm)

    @pytest.mark.dependency(depends=[f"{TESTS_CLASS_NAME}::hotplug_memory"])
    @pytest.mark.polarion("CNV-10681")
    def test_hotplug_memory_above_max_value(self, hotplug_vm):
        with pytest.raises(UnprocessibleEntityError):
            hotplug_resource(vm=hotplug_vm, memory_guest=TWELVE_GI_MEMORY)
            pytest.fail("Memory value set higher then max value!")

    @pytest.mark.dependency(depends=[f"{TESTS_CLASS_NAME}::hotplug_memory"])
    @pytest.mark.polarion("CNV-10682")
    def test_reduce_memory_below_start_value(self, hotplugged_four_gi_memory, hotplug_vm):
        assert_restart_required_codition(
            vm=hotplug_vm,
            expected_message="memory updated in template spec to a value lower than what the VM started with",
        )
