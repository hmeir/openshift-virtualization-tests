import pytest
from kubernetes.dynamic.exceptions import ResourceNotFoundError
from timeout_sampler import TimeoutExpiredError, TimeoutSampler

from tests.virt.node.gpu.constants import (
    GPU_CARDS_MAP,
    NVIDIA_VGPU_MANAGER_DS,
)
from tests.virt.node.gpu.utils import (
    filter_out_nodes_with_unsupported_gpus,
    get_nodes_gpu_info,
    wait_for_manager_pods_deployed,
)
from tests.virt.utils import patch_hco_cr_with_mdev_permitted_hostdevices
from utilities.constants import AMD, INTEL, TIMEOUT_5SEC, TIMEOUT_20SEC
from utilities.infra import ExecCommandOnPod, label_nodes


@pytest.fixture(scope="session")
def hco_cr_with_mdev_permitted_hostdevices_scope_session(hyperconverged_resource_scope_session, supported_gpu_device):
    yield from patch_hco_cr_with_mdev_permitted_hostdevices(
        hyperconverged_resource=hyperconverged_resource_scope_session, supported_gpu_device=supported_gpu_device
    )


@pytest.fixture(scope="session")
def nodes_intel_cpu_model(cluster_common_modern_node_cpu, nodes_cpu_vendor):
    return cluster_common_modern_node_cpu if nodes_cpu_vendor == INTEL else None


@pytest.fixture(scope="session")
def nodes_cpu_virt_extension(nodes_cpu_vendor):
    if nodes_cpu_vendor == INTEL:
        return "vmx"
    elif nodes_cpu_vendor == AMD:
        return "svm"
    else:
        return None


@pytest.fixture(scope="session")
def vm_cpu_flags(nodes_cpu_virt_extension):
    return (
        {
            "features": [
                {
                    "name": nodes_cpu_virt_extension,
                    "policy": "require",
                }
            ]
        }
        if nodes_cpu_virt_extension
        else None
    )


@pytest.fixture(scope="module")
def skip_if_no_rwx_fs_storage(rwx_fs_available_storage_classes_names):
    if not rwx_fs_available_storage_classes_names:
        pytest.skip("No RWX FS supported storage class available on cluster!")


@pytest.fixture(scope="session")
def nodes_with_supported_gpus(skip_if_no_gpu_node, gpu_nodes, workers_utility_pods):
    filtered_gpu_nodes = filter_out_nodes_with_unsupported_gpus(node_list=gpu_nodes, utility_pods=workers_utility_pods)
    if not filtered_gpu_nodes:
        pytest.skip("Only run on a Cluster with at-least one GPU Worker node")
    return filtered_gpu_nodes


@pytest.fixture(scope="session")
def gpu_nodes_labeled_with_vm_vgpu(nodes_with_supported_gpus):
    yield from label_nodes(nodes=nodes_with_supported_gpus, labels={"nvidia.com/gpu.workload.config": "vm-vgpu"})


@pytest.fixture(scope="session")
def vgpu_ready_nodes(admin_client, gpu_nodes_labeled_with_vm_vgpu):
    wait_for_manager_pods_deployed(admin_client=admin_client, ds_name=NVIDIA_VGPU_MANAGER_DS)
    yield gpu_nodes_labeled_with_vm_vgpu


@pytest.fixture(scope="session")
def non_existent_mdev_bus_nodes(workers_utility_pods, vgpu_ready_nodes):
    """
    Check if the mdev_bus needed for vGPU is availble.

    On the Worker Node on which GPU Device exists, Check if the
    mdev_bus needed for vGPU is availble.
    If it's not available, this means the nvidia-vgpu-manager-daemonset
    Pod might not be in running state in nvidia-gpu-operator namespace.
    """
    desired_bus = "mdev_bus"
    non_existent_mdev_bus_nodes = []
    for node in vgpu_ready_nodes:
        pod_exec = ExecCommandOnPod(utility_pods=workers_utility_pods, node=node)
        try:
            for sample in TimeoutSampler(
                wait_timeout=TIMEOUT_20SEC,
                sleep=TIMEOUT_5SEC,
                func=pod_exec.exec,
                command=f"ls /sys/class | grep {desired_bus} || true",
            ):
                if sample:
                    return
        except TimeoutExpiredError:
            non_existent_mdev_bus_nodes.append(node.name)
    if non_existent_mdev_bus_nodes:
        pytest.fail(
            reason=(
                f"On these nodes: {non_existent_mdev_bus_nodes} {desired_bus} is not available."
                "Ensure that in 'nvidia-gpu-operator' namespace nvidia-vgpu-manager-daemonset Pod is Running."
            )
        )


@pytest.fixture(scope="session")
def supported_gpu_device(workers_utility_pods, nodes_with_supported_gpus):
    gpu_info = get_nodes_gpu_info(util_pods=workers_utility_pods, node=nodes_with_supported_gpus[0])
    for gpu_id in GPU_CARDS_MAP:
        if gpu_id in gpu_info:
            return GPU_CARDS_MAP[gpu_id]

    raise ResourceNotFoundError("GPU device ID not in current GPU_CARDS_MAP!")


@pytest.fixture(scope="session")
def skip_on_psi_cluster(is_psi_cluster):
    if is_psi_cluster:
        pytest.skip("This test should be skipped on a PSI cluster")
