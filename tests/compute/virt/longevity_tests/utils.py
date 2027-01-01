import logging
import shutil

from ocp_resources.data_source import DataSource
from ocp_resources.datavolume import DataVolume
from ocp_resources.template import Template
from ocp_resources.utils import TimeoutExpiredError
from ocp_utilities.infra import cluster_resource

from tests.compute.virt.longevity_tests.constants import PROC_PER_OS_DICT
from tests.compute.virt.utils import (
    migrate_and_verify_multi_vms,
    verify_wsl2_guest_running,
)
from utilities.constants import INTEL, TIMEOUT_30MIN
from utilities.infra import (
    cleanup_artifactory_secret_and_config_map,
    get_artifactory_config_map,
    get_artifactory_secret,
)
from utilities.storage import get_images_server_url
from utilities.virt import (
    VirtualMachineForTests,
    VirtualMachineForTestsFromTemplate,
    fedora_vm_body,
    running_vm,
)


LOGGER = logging.getLogger(__name__)


def run_migration_loop(iterations, vms_with_pids, os_type, wsl2_guest=False):
    def decorate_log(msg):
        terminal_width = int(shutil.get_terminal_size(fallback=(120, 40))[0])
        msg_decor = "-" * round(terminal_width / 4 - 30)
        return f"{msg_decor}{msg}{msg_decor}"

    for iteration in range(iterations):
        LOGGER.info(decorate_log(f"Iteration {iteration + 1}"))
        LOGGER.info(decorate_log("VM Migration"))
        migrate_and_verify_multi_vms(
            vm_list=[vms_with_pids[vm_name]["vm"] for vm_name in vms_with_pids]
        )
        LOGGER.info(decorate_log("PID check"))
        verify_pid_after_migrate_multi_vms(vms_with_pids=vms_with_pids, os_type=os_type)
        if wsl2_guest:
            verify_wsl2_guest_running_multi_vm(
                vm_list=[vms_with_pids[vm_name]["vm"] for vm_name in vms_with_pids]
            )


def start_process_in_guest(vm, os_type):
    vm_and_pid = {}
    os_dict = PROC_PER_OS_DICT[os_type]
    params = {"vm": vm, "process_name": os_dict["proc_name"]}
    if os_dict.get("proc_args"):
        params.update({"args": os_dict["proc_args"]})

    vm_and_pid[vm.name] = {"vm": vm, "pid": os_dict["create_proc"](**params)}
    return vm_and_pid


def verify_pid_after_migrate_multi_vms(vms_with_pids, os_type):
    vms_with_wrong_pids_dict = {}
    os_dict = PROC_PER_OS_DICT[os_type]

    for vm_name in vms_with_pids:
        orig_pid = vms_with_pids[vm_name]["pid"]
        new_pid = None
        try:
            new_pid = os_dict["fetch_pid"](
                vm=vms_with_pids[vm_name]["vm"], process_name=os_dict["proc_name"]
            )
        except (AssertionError, ValueError):
            vms_with_wrong_pids_dict[vm_name] = {
                "orig_pid": orig_pid,
                "new_pid": new_pid,
            }
            continue
        if orig_pid != new_pid:
            vms_with_wrong_pids_dict[vm_name] = {
                "orig_pid": orig_pid,
                "new_pid": new_pid,
            }

    assert (
        not vms_with_wrong_pids_dict
    ), f"Some VMs have wrong pids after migration - {vms_with_wrong_pids_dict}"


def verify_wsl2_guest_running_multi_vm(vm_list):
    failed_vm_list = []
    for vm in vm_list:
        try:
            verify_wsl2_guest_running(vm=vm)
        except TimeoutExpiredError:
            failed_vm_list.append(vm.name)
    assert (
        not failed_vm_list
    ), f"Some VMs have no WSL2 guests running! Failed VMs: {failed_vm_list}"


def wait_vms_booted_and_start_processes(vms_list, os_type, wsl2_guest=False):
    vms_and_pids = {}

    for vm in vms_list:
        running_vm(vm=vm)
        if wsl2_guest:
            verify_wsl2_guest_running(vm=vm)
        vms_and_pids.update(start_process_in_guest(vm=vm, os_type=os_type))

    return vms_and_pids


def deploy_and_start_vms(vm_list):
    try:
        for vm in vm_list:
            vm.deploy()
            vm.start()
        yield vm_list
    finally:
        for vm in vm_list:
            vm.clean_up()


def deploy_and_wait_for_dvs(dv_dict):
    dv_list = dv_dict.values()
    try:
        for dv in dv_list:
            dv.deploy()
        for dv in dv_list:
            dv.wait_for_dv_success(timeout=TIMEOUT_30MIN)
        yield dv_dict
    finally:
        for dv in dv_list:
            dv.clean_up()


def deploy_datasources(datasource_dict):
    datasource_list = datasource_dict.values()
    try:
        for ds in datasource_list:
            ds.deploy()
        yield datasource_dict
    finally:
        for ds in datasource_list:
            ds.clean_up()


def create_containerdisk_vms(vm_deploys, client, name, namespace):
    vms = [
        cluster_resource(VirtualMachineForTests)(
            name=f"{name}-{deployment + 1}",
            namespace=namespace.name,
            body=fedora_vm_body(name=name),
            client=client,
            eviction=True,
        )
        for deployment in range(vm_deploys)
    ]

    yield from deploy_and_start_vms(vm_list=vms)


def create_dv_vms(
    vm_deploys,
    client,
    namespace,
    vm_params,
    datasources,
    skip_win11_deploys=False,
    nodes_common_cpu_model=None,
    nodes_cpu_architecture=None,
):
    vms = []
    for vm in vm_params:
        vm_name = [*vm][0]
        cpu_flags = (
            {
                "features": [
                    {
                        "name": vm[vm_name]
                        .get("cpu_features")
                        .get(nodes_cpu_architecture),
                        "policy": "require",
                    }
                ]
            }
            if vm[vm_name].get("cpu_features")
            else None
        )
        if "win11" in vm_name and skip_win11_deploys:
            continue
        vms_per_type = [
            cluster_resource(VirtualMachineForTestsFromTemplate)(
                name=f"{vm_name}-{deployment + 1}",
                labels=Template.generate_template_labels(
                    **vm[vm_name].get("os_labels")
                ),
                namespace=namespace.name,
                client=client,
                cpu_cores=vm[vm_name].get("cpu_cores"),
                cpu_threads=vm[vm_name].get("cpu_threads"),
                memory_requests=vm[vm_name].get("memory_requests"),
                cpu_flags=cpu_flags,
                cpu_model=nodes_common_cpu_model
                if nodes_cpu_architecture == INTEL and "wsl2" in vm_name
                else None,
                data_source=datasources[vm[vm_name].get("datasource_name")],
                cloud_init_data=vm[vm_name].get("cloud_init_data"),
                attached_secret=vm[vm_name].get("attached_secret"),
            )
            for deployment in range(vm_deploys)
        ]
        vms.extend(vms_per_type)

    yield from deploy_and_start_vms(vm_list=vms)


def create_multi_dvs(namespace, client, dv_params, skip_win11_deploys=False):
    namespace_name = namespace.name
    artifactory_secret = get_artifactory_secret(namespace=namespace_name)
    artifactory_config_map = get_artifactory_config_map(namespace=namespace_name)
    dvs = {}
    for dv in dv_params:
        dv_name = [*dv][0]
        if "win11" in dv_name and skip_win11_deploys:
            continue
        dvs[dv_name] = cluster_resource(DataVolume)(
            name=dv_name,
            client=client,
            namespace=namespace_name,
            source="http",
            size=dv[dv_name].get("dv_size"),
            storage_class=dv[dv_name].get("storage_class"),
            url=f"{get_images_server_url()}{dv[dv_name].get('image_path')}",
            api_name="storage",
            secret=artifactory_secret,
            cert_configmap=artifactory_config_map.name,
        )

    yield from deploy_and_wait_for_dvs(dv_dict=dvs)
    cleanup_artifactory_secret_and_config_map(
        artifactory_secret=artifactory_secret,
        artifactory_config_map=artifactory_config_map,
    )


def create_multi_datasources(client, dvs):
    datasources_dict = {}
    for dv_name in dvs:
        datasources_dict[dv_name] = cluster_resource(DataSource)(
            name=dv_name,
            namespace=dvs[dv_name].namespace,
            client=client,
            source={"pvc": {"name": dv_name, "namespace": dvs[dv_name].namespace}},
        )

    yield from deploy_datasources(datasource_dict=datasources_dict)
