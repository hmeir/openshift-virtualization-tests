import logging

import pytest
from ocp_resources.persistent_volume_claim import PersistentVolumeClaim
from ocp_resources.pod import Pod
from pytest_testconfig import py_config

from tests.compute.utils import generate_rhsm_secret
from tests.compute.virt.utils import append_feature_gate_to_hco
from utilities.constants import AMD, INTEL
from utilities.storage import create_or_update_data_source
from utilities.virt import vm_instance_from_template

LOGGER = logging.getLogger(__name__)


@pytest.fixture(scope="session")
def nodes_intel_cpu_model(cluster_common_modern_node_cpu, nodes_cpu_vendor):
    return cluster_common_modern_node_cpu if nodes_cpu_vendor == INTEL else None


@pytest.fixture()
def skip_rwo_default_access_mode():
    if py_config["default_access_mode"] == PersistentVolumeClaim.AccessMode.RWO:
        pytest.skip("Skipping, default storage access mode is RWO")


@pytest.fixture()
def enabled_featuregate_scope_function(
    request,
    hyperconverged_resource_scope_function,
    kubevirt_feature_gates,
    admin_client,
    hco_namespace,
):
    feature_gate = request.param
    kubevirt_feature_gates.append(feature_gate)
    with append_feature_gate_to_hco(
        feature_gate=kubevirt_feature_gates,
        resource=hyperconverged_resource_scope_function,
        client=admin_client,
        namespace=hco_namespace,
    ):
        yield


@pytest.fixture(scope="class")
def golden_image_dv_scope_module_data_source_scope_class(
    admin_client, golden_image_data_volume_scope_module
):
    yield from create_or_update_data_source(
        admin_client=admin_client, dv=golden_image_data_volume_scope_module
    )


@pytest.fixture(scope="module")
def virt_pods(request, admin_client, hco_namespace):
    podprefix = request.param
    pods_list = list(
        Pod.get(
            admin_client,
            namespace=hco_namespace.name,
            label_selector=f"kubevirt.io={podprefix}",
        )
    )
    assert pods_list, f"No pods found for {podprefix}"
    yield pods_list


@pytest.fixture()
def rhsm_created_secret(namespace):
    yield from generate_rhsm_secret(namespace=namespace)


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


@pytest.fixture()
def vm_with_memory_load(
    request,
    unprivileged_client,
    namespace,
    golden_image_data_source_scope_function,
    nodes_intel_cpu_model,
    vm_cpu_flags,
):
    with vm_instance_from_template(
        request=request,
        unprivileged_client=unprivileged_client,
        namespace=namespace,
        data_source=golden_image_data_source_scope_function,
        vm_cpu_model=nodes_intel_cpu_model,
        vm_cpu_flags=vm_cpu_flags,
    ) as vm:
        yield vm


@pytest.fixture(scope="session")
def skip_if_no_rwx_fs_storage(rwx_fs_available_storage_classes_names):
    if not rwx_fs_available_storage_classes_names:
        pytest.skip("No RWX FS storage class available on cluster!")
