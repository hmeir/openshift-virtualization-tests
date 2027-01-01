import logging
import shlex

import pytest
from kubernetes.dynamic.exceptions import UnprocessibleEntityError
from ocp_resources.resource import ResourceEditor
from ocp_resources.template import Template
from ocp_resources.virtual_machine_instance_migration import (
    VirtualMachineInstanceMigration,
)
from ocp_resources.virtual_machine_snapshot import VirtualMachineSnapshot
from ocp_utilities.infra import cluster_resource
from pyhelper_utils.shell import run_ssh_commands
from pytest_testconfig import config as py_config
from timeout_sampler import TimeoutExpiredError, TimeoutSampler

from tests.compute.virt.utils import append_feature_gate_to_hco
from utilities.constants import TIMEOUT_1MIN, TIMEOUT_30MIN, Images
from utilities.virt import (
    VirtualMachineForTestsFromTemplate,
    migrate_vm_and_verify,
    restart_vm_wait_for_running_vm,
    running_vm,
)

pytestmark = pytest.mark.usefixtures(
    "skip_when_one_node",
    "skip_if_no_common_modern_cpu",
    "skip_rwo_default_access_mode",
    "skip_if_not_live_migrate_workload_update_method",
    "enabled_vm_live_update_features_featuregate",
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


def hotplug_resource_and_wait_hotplug_migration_finish(
    vm, client, sockets=None, memory_guest=None
):
    assert sockets or memory_guest, "No resource for update provided!!!"
    assert not (
        sockets and memory_guest
    ), "Hotpluging both cpu and memory at once is not supported!"

    patch = {
        vm: {
            "spec": {
                "template": {
                    "spec": {
                        "domain": {"cpu": {"sockets": sockets}}
                        if sockets
                        else {"memory": {"guest": memory_guest}}
                    }
                }
            }
        }
    }

    ResourceEditor(patches=patch).update()
    wait_hotplug_migration_finish(vm=vm, client=client)

    assert (
        vm.vmi.instance.spec.domain.cpu.sockets == sockets
        if sockets
        else vm.vmi.instance.spec.domain.memory.guest == memory_guest
    ), "Hotplug resource not added to VMI spec!"


def wait_hotplug_migration_finish(client, vm):
    sampler = TimeoutSampler(
        wait_timeout=TIMEOUT_30MIN,
        sleep=TIMEOUT_1MIN,
        func=VirtualMachineInstanceMigration.get,
        dyn_client=client,
        namespace=vm.namespace,
    )

    try:
        for sample in sampler:
            for migration_job in sample:
                if (
                    migration_job.instance.spec.vmiName == vm.name
                    and migration_job.status == migration_job.Status.SUCCEEDED
                ):
                    return
    except TimeoutExpiredError:
        LOGGER.error("Failed to migrate hotplugged VM!")
        raise


def clean_up_migration_jobs(client, vm):
    for migration_job in VirtualMachineInstanceMigration.get(
        dyn_client=client, namespace=vm.namespace
    ):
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


@pytest.fixture()
def skip_test_if_win_os(hotplug_vm):
    if "windows" in hotplug_vm.name:
        pytest.skip("Skipping for WIN OS because feature is not supported!")


@pytest.fixture(scope="module")
def enabled_vm_live_update_features_featuregate(
    admin_client,
    hco_namespace,
    hyperconverged_resource_scope_module,
    kubevirt_feature_gates_scope_module,
):
    kubevirt_feature_gates_scope_module.append("VMLiveUpdateFeatures")
    with append_feature_gate_to_hco(
        feature_gate=kubevirt_feature_gates_scope_module,
        resource=hyperconverged_resource_scope_module,
        client=admin_client,
        namespace=hco_namespace,
    ):
        yield


@pytest.fixture(scope="module")
def skip_if_not_live_migrate_workload_update_method(
    hyperconverged_resource_scope_module,
):
    if (
        not hyperconverged_resource_scope_module.instance.spec.workloadUpdateStrategy.workloadUpdateMethods
        == ["LiveMigrate"]
    ):
        pytest.skip("workloadUpdateMethods is not LiveMigrate in HCO!")


@pytest.fixture(scope="class")
def hotplug_vm(
    request,
    namespace,
    unprivileged_client,
    golden_image_data_source_scope_class,
    modern_cpu_for_migration,
):
    with cluster_resource(VirtualMachineForTestsFromTemplate)(
        name=request.param["vm_name"],
        labels=Template.generate_template_labels(**request.param["template_labels"]),
        namespace=namespace.name,
        client=unprivileged_client,
        data_source=golden_image_data_source_scope_class,
        live_update_features_cpu=request.param.get("live_update_features_cpu"),
        live_update_features_memory=request.param.get("live_update_features_memory"),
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
    hotplug_vm.stop(wait=True)
    with cluster_resource(VirtualMachineSnapshot)(
        name=f"{hotplug_vm.name}-snapshot",
        namespace=hotplug_vm.namespace,
        vm_name=hotplug_vm.name,
    ) as snapshot:
        snapshot.wait_snapshot_done()
        running_vm(vm=hotplug_vm)
        yield snapshot


@pytest.fixture()
def hotplugged_four_sockets(hotplug_vm, unprivileged_client):
    hotplug_resource_and_wait_hotplug_migration_finish(
        vm=hotplug_vm, client=unprivileged_client, sockets=FOUR_CPU_SOCKETS
    )
    yield
    clean_up_migration_jobs(client=unprivileged_client, vm=hotplug_vm)


@pytest.fixture()
def hotplugged_six_sockets(hotplug_vm, unprivileged_client):
    hotplug_resource_and_wait_hotplug_migration_finish(
        vm=hotplug_vm, client=unprivileged_client, sockets=SIX_CPU_SOCKETS
    )
    yield
    clean_up_migration_jobs(client=unprivileged_client, vm=hotplug_vm)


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
                "live_update_features_cpu": {"maxSockets": EIGHT_CPU_SOCKETS},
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
                "template_labels": py_config["latest_windows_os_dict"][
                    "template_labels"
                ],
                "vm_name": "windows-latest-cpu-hotplug-vm",
                "live_update_features_cpu": {"maxSockets": EIGHT_CPU_SOCKETS},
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
    def test_decrease_cpu_value(
        self, skip_test_if_win_os, hotplugged_four_sockets, hotplug_vm
    ):
        assert_guest_os_cpu_count(vm=hotplug_vm, spec_cpu_amount=FOUR_CPU_SOCKETS)

    @pytest.mark.dependency(depends=[f"{TESTS_CLASS_NAME}::hotplug_cpu"])
    @pytest.mark.polarion("CNV-10699")
    def test_hotplug_cpu_above_max_value(self, unprivileged_client, hotplug_vm):
        with pytest.raises(UnprocessibleEntityError):
            hotplug_resource_and_wait_hotplug_migration_finish(
                vm=hotplug_vm, client=unprivileged_client, sockets=TEN_CPU_SOCKETS
            )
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
                "live_update_features_memory": {"maxGuest": TEN_GI_MEMORY},
            },
            id="RHEL-VM",
        ),
    ],
    indirect=True,
)
class TestMemoryHotPlug:
    @pytest.mark.dependency(name=f"{TESTS_CLASS_NAME}::hotplug_memory")
    @pytest.mark.polarion("CNV-10676")
    def test_hotplug_memory(self, hotplugged_five_gi_memory, hotplug_vm):
        assert_guest_os_memory_amount(vm=hotplug_vm, spec_memory_amount=FIVE_GI_MEMORY)

    @pytest.mark.dependency(depends=[f"{TESTS_CLASS_NAME}::hotplug_memory"])
    @pytest.mark.polarion("CNV-10677")
    def test_migrate_snapshot_hotplugged_vm(self, hotplug_vm_snapshot, hotplug_vm):
        migrate_vm_and_verify(vm=hotplug_vm, check_ssh_connectivity=True)

    @pytest.mark.dependency(depends=[f"{TESTS_CLASS_NAME}::hotplug_memory"])
    @pytest.mark.polarion("CNV-10678")
    def test_restart_hotplugged_vm(self, hotplug_vm):
        restart_vm_wait_for_running_vm(vm=hotplug_vm)

    @pytest.mark.dependency(depends=[f"{TESTS_CLASS_NAME}::hotplug_memory"])
    @pytest.mark.polarion("CNV-10679")
    def test_increase_memory_value(self, hotplugged_six_gi_memory, hotplug_vm):
        assert_guest_os_memory_amount(vm=hotplug_vm, spec_memory_amount=SIX_GI_MEMORY)

    @pytest.mark.dependency(depends=[f"{TESTS_CLASS_NAME}::hotplug_memory"])
    @pytest.mark.polarion("CNV-10681")
    def test_hotplug_memory_above_max_value(self, unprivileged_client, hotplug_vm):
        with pytest.raises(UnprocessibleEntityError):
            hotplug_resource_and_wait_hotplug_migration_finish(
                vm=hotplug_vm, client=unprivileged_client, memory_guest=TWELVE_GI_MEMORY
            )
            pytest.fail("Memory value set higher then max value!")

    @pytest.mark.dependency(depends=[f"{TESTS_CLASS_NAME}::hotplug_memory"])
    @pytest.mark.polarion("CNV-10682")
    def test_reduce_memory_value(self, unprivileged_client, hotplug_vm):
        with pytest.raises(UnprocessibleEntityError):
            hotplug_resource_and_wait_hotplug_migration_finish(
                vm=hotplug_vm, client=unprivileged_client, memory_guest=FOUR_GI_MEMORY
            )
            pytest.fail("Memory value set lower then current value!")
