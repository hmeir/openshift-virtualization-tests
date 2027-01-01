import pytest
from ocp_resources.resource import Resource
from ocp_resources.virtual_machine_cluster_instance_types import (
    VirtualMachineClusterInstancetype,
)
from ocp_resources.virtual_machine_cluster_preferences import (
    VirtualMachineClusterPreference,
)

from tests.utils import (
    VirtualMachineClusterInstanceTypeForTest,
)

COMMON_INSTANCETYPE_SELECTOR = f"{Resource.ApiGroup.INSTANCETYPE_KUBEVIRT_IO}/vendor=redhat.com"


@pytest.fixture(scope="class")
def cluster_instance_type_for_test_scope_class(common_instance_type_param_dict):
    return VirtualMachineClusterInstanceTypeForTest(**common_instance_type_param_dict)


@pytest.fixture(scope="session")
def base_vm_cluster_preferences():
    return list(
        VirtualMachineClusterPreference.get(
            label_selector=COMMON_INSTANCETYPE_SELECTOR,
        )
    )


@pytest.fixture(scope="session")
def base_vm_cluster_instancetypes():
    return list(
        VirtualMachineClusterInstancetype.get(
            label_selector=COMMON_INSTANCETYPE_SELECTOR,
        )
    )
