"""
CDI Import
"""

import logging

import pytest
from ocp_resources.datavolume import DataVolume
from ocp_resources.persistent_volume_claim import PersistentVolumeClaim
from ocp_resources.storage_profile import StorageProfile
from ocp_resources.utils import TimeoutSampler
from ocp_utilities.infra import cluster_resource

from tests.storage.constants import FEDORA_IMAGE, HPP_STORAGE_CLASSES
from tests.storage.utils import (
    clean_up_multiprocess,
    wait_for_processes_exit_successfully,
)
from utilities.constants import (
    LINUX_BRIDGE,
    OS_FLAVOR_FEDORA,
    TIMEOUT_1MIN,
    TIMEOUT_4MIN,
    TIMEOUT_20SEC,
    Images,
)
from utilities.exceptions import ProcessWithException
from utilities.network import network_device, network_nad
from utilities.storage import PodWithPVC, sc_volume_binding_mode_is_wffc
from utilities.virt import VirtualMachineForTests


LOGGER = logging.getLogger(__name__)
BRIDGE_NAME = "br1-dv"


@pytest.fixture()
def skip_non_shared_storage(storage_class_matrix__function__):
    if [*storage_class_matrix__function__][0] in HPP_STORAGE_CLASSES:
        pytest.skip("Skipping when storage is non-shared")


@pytest.fixture()
def bridge_on_node():
    with network_device(
        interface_type=LINUX_BRIDGE,
        nncp_name=BRIDGE_NAME,
        interface_name=BRIDGE_NAME,
    ) as br:
        yield br


@pytest.fixture()
def linux_nad(namespace, bridge_on_node):
    with network_nad(
        namespace=namespace,
        nad_type=LINUX_BRIDGE,
        nad_name=f"{BRIDGE_NAME}-nad",
        interface_name=bridge_on_node.bridge_name,
    ) as nad:
        yield nad


@pytest.fixture()
def cirros_pvc(
    data_volume_template_metadata,
):
    return PersistentVolumeClaim(
        name=data_volume_template_metadata["name"],
        namespace=data_volume_template_metadata["namespace"],
    )


@pytest.fixture()
def pvc_original_timestamp(
    cirros_pvc,
):
    return cirros_pvc.instance.metadata.creationTimestamp


@pytest.fixture()
def recreated_pvc(multi_storage_cirros_vm, cirros_pvc, pvc_original_timestamp):
    multi_storage_cirros_vm.stop(wait=True)
    cirros_pvc.delete(wait=True)
    multi_storage_cirros_vm.start(wait=True)
    for sample in TimeoutSampler(
        wait_timeout=TIMEOUT_20SEC,
        sleep=1,
        func=lambda: cirros_pvc.instance.metadata.creationTimestamp
        != pvc_original_timestamp,
    ):
        if sample:
            break
    yield cirros_pvc


@pytest.fixture()
def running_pod_with_cirros_pvc(
    recreated_pvc, storage_class_matrix__function__, cirros_pvc
):
    with cluster_resource(PodWithPVC)(
        namespace=recreated_pvc.namespace,
        name=f"{cirros_pvc.name}-pod",
        pvc_name=cirros_pvc.name,
        volume_mode=StorageProfile(
            name=[*storage_class_matrix__function__][0],
        ).instance.status["claimPropertySets"][0]["volumeMode"],
    ) as pod:
        pod.wait_for_status(status=pod.Status.RUNNING)
        yield pod


@pytest.fixture()
def dv_list_created_by_multiprocess(
    namespace, storage_class_name_scope_module, number_of_processes
):
    dvs_list = []
    processes = {}
    for i in range(number_of_processes):
        dv = cluster_resource(DataVolume)(
            source="blank",
            name=f"dv-{i}",
            namespace=namespace.name,
            size=Images.Fedora.DEFAULT_DV_SIZE,
            storage_class=storage_class_name_scope_module,
            api_name="storage",
        )
        dv_process = ProcessWithException(target=dv.create)
        dv_process.start()
        processes[dv.name] = dv_process
        dvs_list.append(dv)
    wait_for_processes_exit_successfully(processes=processes, timeout=TIMEOUT_1MIN)
    yield dvs_list
    clean_up_multiprocess(processes=processes, object_list=dvs_list)


@pytest.fixture()
def vm_list_created_by_multiprocess(
    dv_list_created_by_multiprocess, storage_class_name_scope_module
):
    vms_list = []
    processes = {}
    for dv in dv_list_created_by_multiprocess:
        if sc_volume_binding_mode_is_wffc(sc=storage_class_name_scope_module):
            dv.wait_for_status(
                status=DataVolume.Status.WAIT_FOR_FIRST_CONSUMER, timeout=TIMEOUT_1MIN
            )
        else:
            dv.wait_for_dv_success(timeout=TIMEOUT_1MIN)
        vm = cluster_resource(VirtualMachineForTests)(
            name=f"vm-{dv.name}",
            namespace=dv.namespace,
            os_flavor=OS_FLAVOR_FEDORA,
            data_volume=dv,
            image=FEDORA_IMAGE,
            memory_requests=Images.Fedora.DEFAULT_MEMORY_SIZE,
        )
        vm.deploy()
        vms_list.append(vm)
    for vm in vms_list:
        vm_process = ProcessWithException(target=vm.start)
        vm_process.start()
        processes[vm.name] = vm_process

    wait_for_processes_exit_successfully(processes=processes, timeout=TIMEOUT_4MIN)
    yield vms_list
    clean_up_multiprocess(processes=processes, object_list=vms_list)
