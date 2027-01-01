"""
GPU PCI Passthrough and vGPU Testing
"""

import pytest

from tests.compute.virt.gpu.utils import install_nvidia_drivers_on_windows_vm
from utilities.constants import OS_FLAVOR_WINDOWS
from utilities.virt import vm_instance_from_template


@pytest.fixture(scope="session")
def skip_if_only_one_gpu_node(skip_if_no_gpu_node, gpu_nodes):
    if len(gpu_nodes) < 2:
        pytest.skip("Only run on a Cluster with at-least two GPU Worker nodes")


@pytest.fixture(scope="class")
def gpu_vma(
    request,
    unprivileged_client,
    namespace,
    golden_image_dv_scope_module_data_source_scope_class,
    gpu_nodes,
):
    """
    VM Fixture for both GPU Passthrough and vGPU based Tests.
    """
    with vm_instance_from_template(
        request=request,
        unprivileged_client=unprivileged_client,
        namespace=namespace,
        data_source=golden_image_dv_scope_module_data_source_scope_class,
        node_selector=[*gpu_nodes][0].name,
    ) as gpu_vm:
        if gpu_vm.os_flavor.startswith(OS_FLAVOR_WINDOWS):
            install_nvidia_drivers_on_windows_vm(vm=gpu_vm)
        yield gpu_vm
